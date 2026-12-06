"""Single-pass, boundary-safe C source scanner for Keil/CubeMX MCU project auditing."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re

from .parsing import is_backup_or_copy_name, parse_mcu_int, read_text_safe_ex
from .project_ir import TargetIR

_MAX_CACHE_ENTRIES = 512
_MAX_SOURCE_BYTES = 4_194_304  # 4 MB dual-window threshold (NEW-07)

# Directories belonging to vendor HAL / StdPeriph / CMSIS / middleware drivers
_VENDOR_DIR_TOKENS = (
    "hal_driver",
    "stdperiph_driver",
    "cmsis",
    "middlewares",
    "middleware",
    "freertos",
    "lwip",
    "fatfs",
    "usb_device",
    "usb_host",
    "fwlib",
    "libraries",
    "library",
    "drivers",
)

_VENDOR_FILE_RE = re.compile(
    r"(?i)^(?:stm32[a-z0-9]+_hal(?:_[a-z0-9]+)?|stm32[a-z0-9]+_ll_[a-z0-9]+|"
    r"stm32f10x_[a-z0-9]+|stm32f4xx_[a-z0-9]+|core_cm\d+|misc|system_stm32[a-z0-9]+)\.[ch]$"
)

_KEY_HEADER_RE = re.compile(
    r"(?i)^(?:stm32[a-z0-9]+x{1,2}(?:_hal_conf|_conf)?|main|board[a-z0-9_]*|sys|clock[a-z0-9_]*)\.h$"
)

# Single-pass O(N) comment & string stripper (unrolled block comment for C-speed scanning + ReDoS immunity)
_RE_STRIP_C = re.compile(
    r'//[^\n]*|/\*[^*]*(?:\*(?!/)[^*]*)*(?:\*/|$)|"(?:\\[\s\S]|[^"\\\n])*(?:"|(?=\n)|$)|\'(?:\\[\s\S]|[^\'\\\n])*(?:\'|(?=\n)|$)'
)

_RE_INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^">]+)[">]', re.MULTILINE)
_RE_DEFINE_KV = re.compile(r"^\s*#\s*define\s+([A-Za-z_]\w*)\s+(.+?)\s*$", re.MULTILINE)

_RE_C99_FOR = re.compile(
    r"\bfor\s*\(\s*(?:(?:const|volatile|unsigned|signed|register)\s+)*"
    r"(?:int|char|short|long|float|double|size_t|u?int(?:8|16|32|64)_t|u8|u16|u32|s8|s16|s32)\s+"
    r"[A-Za-z_]\w*\s*=",
    re.ASCII,
)

_RE_AC5_TOKENS = [
    ("__asm void", re.compile(r"\b__asm\s+void\b")),
    ("__at()", re.compile(r"\b__at\s*\(")),
    ("__irq", re.compile(r"\b__irq\b")),
    ("#pragma arm section", re.compile(r"#\s*pragma\s+arm\s+section\b")),
    ("#pragma import(__use_no_semihosting)", re.compile(r"#\s*pragma\s+import\s*\(\s*__use_no_semihosting\s*\)")),
]

_RE_STDIO_CALL = re.compile(r"\b(printf|vprintf|puts|putchar|scanf|getchar)\s*\(")
_RE_STDIO_DECL_PREFIX = re.compile(r"(?:int|void|extern)\s+$")
_RE_NO_SEMIHOSTING = re.compile(
    r"(?:__use_no_semihosting|\bvoid\s+_sys_exit\s*\(|\bint\s+_sys_exit\s*\()"
)

# GPIO write patterns
_RE_GPIO_WRITE_CALL = re.compile(
    r"\b(GPIO_WriteBit|GPIO_SetBits|GPIO_ResetBits|HAL_GPIO_WritePin|HAL_GPIO_TogglePin|"
    r"LL_GPIO_SetOutputPin|LL_GPIO_ResetOutputPin|LL_GPIO_TogglePin)\s*\(\s*"
    r"([A-Za-z_]\w*)\s*,\s*([^,\)]+)"
)
_RE_GPIO_REG_WRITE = re.compile(
    r"\b(GPIO[A-K])\s*->\s*(BSRR|BRR|ODR)\s*(?:[|&^]?=)\s*([^;]+);"
)

# GPIO AF init detection (SPL & HAL)
_RE_GPIO_INIT_CALL = re.compile(
    r"\b(GPIO_Init|HAL_GPIO_Init)\s*\(\s*([A-Za-z_]\w*)\s*,\s*&\s*([A-Za-z_]\w*)\s*\)"
)
_RE_ANY_MODE_ASSIGN = re.compile(
    r"([A-Za-z_]\w*)\s*\.\s*(?:GPIO_Mode|Mode)\s*=\s*([A-Za-z_]\w*)\b"
)
_AF_MODE_TOKENS = frozenset({"GPIO_Mode_AF_PP", "GPIO_Mode_AF_OD", "GPIO_MODE_AF_PP", "GPIO_MODE_AF_OD"})
_RE_PIN_ASSIGN = re.compile(
    r"([A-Za-z_]\w*)\s*\.\s*(?:GPIO_Pin|Pin)\s*=\s*([^;]+);"
)

# Timer OC init detection
_RE_TIM_OC_INIT = re.compile(
    r"\b(TIM_OC([1-4])Init)\s*\(\s*(TIM\d+)\b|\b(HAL_TIM_PWM_Start)\s*\(\s*&\s*htim(\d+)\s*,\s*TIM_CHANNEL_([1-4])\b"
)

# v0.9.0 analyzer & optimizer single-pass detectors
_RE_IRQ_HANDLER_START = re.compile(r"\bvoid\s+([A-Za-z_]\w*_IRQHandler)\s*\([^)]*\)\s*\{")
_RE_ISR_BLOCKING = re.compile(
    r"\b(HAL_Delay|Delay_ms|Delay_us|delay_ms|delay_us|printf|vprintf|HAL_UART_Transmit|HAL_I2C_Master_Transmit|HAL_SPI_Transmit)\s*\("
)
_RE_FLOAT_MATH = re.compile(
    r"\b(sinf|cosf|tanf|sqrtf|atan2f|powf|arm_pid_f32|arm_sin_f32|arm_cos_f32)\s*\(|\bfloat\s+[A-Za-z_]\w*\s*[=;,)]"
)
_RE_PERIPH_POLLING = re.compile(
    r"\b(USART_SendData|HAL_UART_Transmit|HAL_SPI_Transmit|HAL_I2C_Master_Transmit|HAL_ADC_PollForConversion|I2C_SendData)\s*\("
)
_RE_DMA_CALL = re.compile(
    r"\b(DMA_Init|HAL_DMA_Init|HAL_UART_Transmit_DMA|HAL_UART_Receive_DMA|HAL_SPI_Transmit_DMA|HAL_ADC_Start_DMA|HAL_I2C_Mem_Write_DMA)\s*\("
)
_RE_PERIPH_TOKEN = re.compile(
    r"\b((?:USART|UART|TIM|I2C|SPI|FDCAN|CAN|ADC|DAC|DMA)\d{1,2})\b"
)

# Non-static exported C function definition (for untracked .c heuristic)
_RE_EXPORTED_FUNC = re.compile(
    r"(?m)^(?!(?:static|typedef|return|if|else|for|while|switch|#)\b)"
    r"(?:void|int|u?int(?:8|16|32|64)_t|float|double|char|short|long|u8|u16|u32|HAL_StatusTypeDef|ErrorStatus|FlagStatus)\s+"
    r"\*?\s*([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"
)

_RE_PORT_TOKEN = re.compile(r"^GPIO([A-K])$")
_RE_PIN_TOKEN = re.compile(r"^GPIO_(?:Pin|PIN)_(\d{1,2})$")
_RE_LL_PIN_TOKEN = re.compile(r"^LL_GPIO_PIN_(\d{1,2})$")
_RE_SHIFT_EXPR = re.compile(r"^\(?\s*1[uUlL]*\s*<<\s*(\d{1,2})\s*\)?$")

_RE_PP_NOT_DEF = re.compile(r"^!\s*defined\s*\(?\s*([A-Za-z_]\w*)\s*\)?$")
_RE_PP_DEF = re.compile(r"^defined\s*\(?\s*([A-Za-z_]\w*)\s*\)?$")
_RE_PP_DEF_ANY = re.compile(r"defined\s*\(?\s*([A-Za-z_]\w*)\s*\)?")
_RE_PP_IFDEF = re.compile(r"^#\s*ifdef\s+([A-Za-z_]\w*)")
_RE_PP_IFNDEF = re.compile(r"^#\s*ifndef\s+([A-Za-z_]\w*)")
_RE_PP_IF = re.compile(r"^#\s*if\s+(.+)$")
_RE_PP_ELIF = re.compile(r"^#\s*elif\s+(.+)$")
_RE_PP_ELSE = re.compile(r"^#\s*else\b")
_RE_PP_ENDIF = re.compile(r"^#\s*endif\b")
_RE_PP_DEFINE_HSE = re.compile(r"^#\s*define\s+HSE_VALUE\s+(.+)$")


@dataclass(frozen=True)
class HseDefine:
    value_hz: int
    file: str
    line: int
    is_conditional_default: bool
    raw: str


@dataclass(frozen=True)
class SourceHit:
    file: str
    line: int
    token: str
    snippet: str = ""


@dataclass(frozen=True)
class GpioPinUsage:
    pin: str  # e.g. "PB8"
    port: str  # e.g. "GPIOB"
    pin_num: int  # 0..15
    api: str
    file: str
    line: int


@dataclass
class SourceIndex:
    scanned_files: list[str] = field(default_factory=list)
    hse_defines: list[HseDefine] = field(default_factory=list)
    c99_for_decls: list[SourceHit] = field(default_factory=list)
    ac5_legacy_tokens: list[SourceHit] = field(default_factory=list)
    stdio_calls: list[SourceHit] = field(default_factory=list)
    no_semihosting_defined: bool = False
    gpio_pin_writes: list[GpioPinUsage] = field(default_factory=list)
    gpio_af_inits: list[GpioPinUsage] = field(default_factory=list)
    tim_oc_inits: list[SourceHit] = field(default_factory=list)
    included_headers: set[str] = field(default_factory=set)
    file_includes: dict[str, list[str]] = field(default_factory=dict)
    untracked_user_c_files: list[dict] = field(default_factory=list)
    truncated_files: list[dict] = field(default_factory=list)
    isr_blocking_calls: list[SourceHit] = field(default_factory=list)
    float_math_hits: list[SourceHit] = field(default_factory=list)
    periph_polling_hits: list[SourceHit] = field(default_factory=list)
    has_dma_calls: bool = False
    detected_peripherals: set[str] = field(default_factory=set)

    @property
    def scanned_file_count(self) -> int:
        return len(self.scanned_files)

    def effective_hse_define(self) -> HseDefine | None:
        """Return highest-precedence HSE_VALUE from source (unconditional > #ifndef default)."""
        if not self.hse_defines:
            return None
        uncond = [h for h in self.hse_defines if not h.is_conditional_default]
        if uncond:
            return uncond[0]
        return self.hse_defines[0]


@dataclass
class _CachedText:
    raw: str
    stripped: str
    includes: list[str]
    defines: dict[str, str]
    truncated: bool = False
    total_bytes: int = 0
    read_bytes: int = 0


_FILE_CACHE: dict[tuple[str, int, int], _CachedText] = {}


def strip_c_comments_and_strings(text: str) -> str:
    """Remove C/C++ comments and string literals while keeping exact 1-based line numbers."""
    def _repl(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok.startswith("/*"):
            return "\n" * tok.count("\n")
        if tok.startswith("//"):
            return ""
        if tok.startswith('"'):
            return '""' + ("\n" * tok.count("\n"))
        return "''" + ("\n" * tok.count("\n"))

    return _RE_STRIP_C.sub(_repl, text)


def _load_cached_c_file(path: Path, *, extract_defines: bool = True) -> _CachedText | None:
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    cached = _FILE_CACHE.get(key)
    if cached is not None and (not extract_defines or cached.defines or "#define" not in cached.stripped):
        return cached
    try:
        res = read_text_safe_ex(path, max_bytes=_MAX_SOURCE_BYTES)
    except (OSError, ValueError):
        return None

    if not extract_defines:
        # Vendor key header fast path: we only need HSE_VALUE preprocessor blocks
        raw = res.text
        last_hse = raw.rfind("HSE_VALUE")
        if last_hse == -1:
            stripped = ""
        else:
            eol = raw.find("\n", last_hse)
            prefix = raw[: (eol + 1) if eol != -1 else len(raw)]
            stripped = strip_c_comments_and_strings(prefix)
        includes: list[str] = []
        defines: dict[str, str] = {}
    else:
        if res.truncated:
            # Strip head (3 MB) and tail (1 MB) independently so unclosed comments in head never hide tail code!
            head_stripped = strip_c_comments_and_strings(res.head_text)
            tail_stripped = strip_c_comments_and_strings(res.tail_text) if res.tail_text else ""
            stripped = f"{head_stripped}\n{tail_stripped}" if tail_stripped else head_stripped
        else:
            stripped = strip_c_comments_and_strings(res.text)
        includes = (
            [Path(inc.replace("\\", "/")).name.lower() for inc in _RE_INCLUDE.findall(res.text)]
            if "include" in res.text
            else []
        )
        defines = {}
        if "define" in stripped:
            for m in _RE_DEFINE_KV.finditer(stripped):
                k, v = m.group(1), m.group(2).strip()
                if len(v) <= 120:
                    defines[k] = v

    entry = _CachedText(
        raw=res.text if (extract_defines and not res.truncated) else "",
        stripped=stripped,
        includes=includes,
        defines=defines,
        truncated=res.truncated,
        total_bytes=res.total_bytes,
        read_bytes=res.read_bytes,
    )
    if len(_FILE_CACHE) >= _MAX_CACHE_ENTRIES:
        for old_k in list(_FILE_CACHE.keys())[: _MAX_CACHE_ENTRIES // 4]:
            _FILE_CACHE.pop(old_k, None)
    _FILE_CACHE[key] = entry
    return entry


def _is_vendor_file(path: Path, root_resolved: Path) -> bool:
    if _VENDOR_FILE_RE.match(path.name):
        return True
    try:
        rel_parts = [p.lower() for p in path.relative_to(root_resolved).parts[:-1]]
    except ValueError:
        rel_parts = [p.lower() for p in path.parts[:-1]]
    for part in rel_parts:
        if any(tok in part for tok in _VENDOR_DIR_TOKENS):
            return True
    return False


def _line_no_at(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _parse_c_hse_expr(raw: str) -> int | None:
    """Parse C numeric expressions like 8000000U, ((uint32_t)8000000), 8e6, 25000000UL."""
    s = raw.strip()
    # Strip trailing comments or tokens
    s = re.sub(r"\(\s*(?:unsigned\s+long|uint32_t|u32|int|long)\s*\)", "", s).strip()
    s = s.strip("() ").rstrip("uUlL")
    if not s:
        return None
    parsed = parse_mcu_int(s, default=None)
    if parsed is not None and parsed > 0:
        return parsed
    # Allow C floating-point / scientific literal like 8e6 or 8.0e6
    if re.match(r"^\d+(?:\.\d+)?[eE][+-]?\d+$", s):
        try:
            v = float(s)
            if v > 0 and v == int(v):
                return int(v)
        except ValueError:
            pass
    return None


def _extract_hse_defines_with_pp(
    stripped: str,
    file_path: str,
    active_defines: set[str],
) -> list[HseDefine]:
    """Evaluate simple #ifdef/#ifndef/#if defined/#else/#endif blocks to extract active HSE_VALUE."""
    if "HSE_VALUE" not in stripped:
        return []
    results: list[HseDefine] = []
    # Stack items: (cond_matched_so_far, is_currently_active, is_hse_guard)
    stack: list[tuple[bool, bool, bool]] = []

    def _parent_active() -> bool:
        return all(item[1] for item in stack)

    def _in_hse_guard() -> bool:
        return any(item[2] for item in stack)

    def _eval_cond(expr: str) -> tuple[bool, bool]:
        """Return (is_true, is_hse_ifndef_guard)."""
        e = expr.strip()
        m_not_def = _RE_PP_NOT_DEF.match(e)
        if m_not_def:
            sym = m_not_def.group(1)
            return (sym not in active_defines, sym == "HSE_VALUE")
        m_def = _RE_PP_DEF.match(e)
        if m_def:
            sym = m_def.group(1)
            return (sym in active_defines, False)
        if "defined" in e:
            def _sub_def(mm: re.Match[str]) -> str:
                return "1" if mm.group(1) in active_defines else "0"
            eval_s = _RE_PP_DEF_ANY.sub(_sub_def, e)
            if "||" in eval_s:
                return (any(p.strip() in ("1", "!0") for p in eval_s.split("||")), False)
            if "&&" in eval_s:
                return (all(p.strip() in ("1", "!0") for p in eval_s.split("&&")), False)
        return (True, False)

    for lineno, line in enumerate(stripped.splitlines(), start=1):
        s = line.lstrip()
        if not s.startswith("#"):
            continue
        if s.startswith("#define") or s.startswith("# define"):
            if "HSE_VALUE" in s and _parent_active():
                m_hse = _RE_PP_DEFINE_HSE.match(s)
                if m_hse:
                    raw_val = m_hse.group(1).strip()
                    hz = _parse_c_hse_expr(raw_val)
                    if hz is not None and 100_000 <= hz <= 500_000_000:
                        results.append(
                            HseDefine(
                                value_hz=hz,
                                file=file_path,
                                line=lineno,
                                is_conditional_default=_in_hse_guard(),
                                raw=raw_val,
                            )
                        )
            continue
        m_ifdef = _RE_PP_IFDEF.match(s)
        if m_ifdef:
            sym = m_ifdef.group(1)
            cond = sym in active_defines
            stack.append((cond, _parent_active() and cond, False))
            continue
        m_ifndef = _RE_PP_IFNDEF.match(s)
        if m_ifndef:
            sym = m_ifndef.group(1)
            cond = sym not in active_defines
            stack.append((cond, _parent_active() and cond, sym == "HSE_VALUE"))
            continue
        m_if = _RE_PP_IF.match(s)
        if m_if:
            cond, is_hse_guard = _eval_cond(m_if.group(1))
            stack.append((cond, _parent_active() and cond, is_hse_guard))
            continue
        m_elif = _RE_PP_ELIF.match(s)
        if m_elif and stack:
            matched_before, _cur, is_guard = stack.pop()
            cond, _ = _eval_cond(m_elif.group(1))
            now_active = (not matched_before) and _parent_active() and cond
            stack.append((matched_before or cond, now_active, is_guard))
            continue
        if _RE_PP_ELSE.match(s) and stack:
            matched_before, _cur, is_guard = stack.pop()
            now_active = (not matched_before) and _parent_active()
            stack.append((True, now_active, is_guard))
            continue
        if _RE_PP_ENDIF.match(s) and stack:
            stack.pop()
            continue
    return results


def _resolve_port_name(token: str, macros: dict[str, str]) -> str | None:
    cur = token.strip()
    if _RE_PORT_TOKEN.match(cur):
        return cur
    expanded = macros.get(cur)
    if expanded:
        expanded_clean = expanded.strip().strip("()")
        if _RE_PORT_TOKEN.match(expanded_clean):
            return expanded_clean
    return None


def _resolve_pin_numbers(expr: str, macros: dict[str, str]) -> list[int]:
    """Resolve pin number(s) from expressions like GPIO_Pin_8 | GPIO_Pin_9 or 1-layer macro aliases."""
    # Expand 1-layer macro tokens
    parts = [p.strip() for p in expr.split("|") if p.strip()]
    expanded_parts: list[str] = []
    for p in parts:
        cleaned = p.strip("() ")
        if cleaned in macros:
            for sub in macros[cleaned].split("|"):
                if sub.strip():
                    expanded_parts.append(sub.strip("() "))
        else:
            expanded_parts.append(cleaned)

    pins: list[int] = []
    for tok in expanded_parts:
        m = _RE_PIN_TOKEN.match(tok) or _RE_LL_PIN_TOKEN.match(tok)
        if m:
            num = int(m.group(1))
            if 0 <= num <= 15:
                pins.append(num)
            continue
        m_sh = _RE_SHIFT_EXPR.match(tok)
        if m_sh:
            num = int(m_sh.group(1))
            if 0 <= num <= 15:
                pins.append(num)
            continue
        # Numeric bitmask (e.g. 0x0100 -> pin 8, or BSRR reset upper 16 bits 0x01000000 -> pin 8)
        val = parse_mcu_int(tok.rstrip("uUlL"), default=None)
        if val is not None and 0 < val <= 0xFFFFFFFF:
            low16 = val & 0xFFFF
            high16 = (val >> 16) & 0xFFFF
            mask = low16 | high16
            # Avoid noisy full-port masks (e.g. 0xFFFF)
            if mask and bin(mask).count("1") <= 4:
                for bit in range(16):
                    if mask & (1 << bit):
                        pins.append(bit)
    return sorted(set(pins))


def _pin_name(port: str, pin_num: int) -> str:
    return f"P{port[-1]}{pin_num}"


def scan_target_sources(target: TargetIR, project_root: Path) -> SourceIndex:
    """Single-pass scan of compiled user sources & key headers for a Keil target."""
    idx = SourceIndex()
    root_resolved = project_root.resolve()
    active_defines = set(target.define_map.keys())

    # 1. Partition compiled files into user C files vs vendor files
    # Note: target.resolved_files are already boundary-validated & normalized by uvprojx_parser
    user_c_files: list[Path] = []
    compiled_c_set: set[Path] = set()
    user_c_dirs: set[Path] = set()

    for fp_str in target.resolved_files:
        p = Path(fp_str)
        if p.suffix.lower() not in (".c", ".cpp", ".cc"):
            continue
        if not p.is_relative_to(root_resolved):
            continue
        compiled_c_set.add(p)
        if not _is_vendor_file(p, root_resolved):
            if p.is_file():
                user_c_files.append(p)
                user_c_dirs.add(p.parent)

    # 2. Collect key headers from resolved_include_paths (HSE_VALUE & macro aliases)
    key_headers: list[Path] = []
    user_headers_by_name: dict[str, Path] = {}
    seen_inc_dirs: set[Path] = set()
    for inc_str in target.resolved_include_paths:
        d = Path(inc_str)
        if d in seen_inc_dirs or not d.is_relative_to(root_resolved):
            continue
        seen_inc_dirs.add(d)
        try:
            with os.scandir(d) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            continue
        for entry in entries:
            if not entry.name.lower().endswith(".h") or not entry.is_file():
                continue
            child = Path(entry.path)
            if _KEY_HEADER_RE.match(entry.name):
                key_headers.append(child)
            if not _is_vendor_file(child, root_resolved):
                user_headers_by_name.setdefault(entry.name.lower(), child)

    # 3. Scan key headers for HSE_VALUE & global macros
    global_macros: dict[str, str] = {}
    seen_files: set[Path] = set()

    for hdr in key_headers:
        if hdr in seen_files:
            continue
        seen_files.add(hdr)
        is_vendor_hdr = _is_vendor_file(hdr, root_resolved)
        cached = _load_cached_c_file(hdr, extract_defines=not is_vendor_hdr)
        if cached is None:
            continue
        idx.scanned_files.append(str(hdr))
        idx.hse_defines.extend(_extract_hse_defines_with_pp(cached.stripped, str(hdr), active_defines))
        if not is_vendor_hdr:
            global_macros.update(cached.defines)

    # 4. Pre-collect user .c includes so we load their included user headers for 1-layer macro expansion
    loaded_user_c: list[tuple[Path, _CachedText]] = []
    for cf in user_c_files:
        cached = _load_cached_c_file(cf)
        if cached is None:
            continue
        loaded_user_c.append((cf, cached))
        idx.included_headers.update(cached.includes)

    for inc_name in sorted(idx.included_headers):
        hdr_path = user_headers_by_name.get(inc_name)
        if hdr_path is None or hdr_path in seen_files:
            continue
        seen_files.add(hdr_path)
        h_cached = _load_cached_c_file(hdr_path)
        if h_cached is None:
            continue
        idx.scanned_files.append(str(hdr_path))
        global_macros.update(h_cached.defines)
        idx.hse_defines.extend(_extract_hse_defines_with_pp(h_cached.stripped, str(hdr_path), active_defines))

    # 5. Single-pass scan of each compiled user .c file
    seen_gpio_writes: set[tuple[str, str, int]] = set()
    seen_gpio_afs: set[tuple[str, str, int]] = set()

    for cf, cached in loaded_user_c:
        idx.scanned_files.append(str(cf))
        try:
            rel_cf = cf.relative_to(root_resolved).as_posix()
        except ValueError:
            rel_cf = cf.name
        idx.file_includes[rel_cf] = list(cached.includes)
        if cached.truncated:
            idx.truncated_files.append(
                {
                    "file": str(cf),
                    "rel_path": rel_cf,
                    "total_bytes": cached.total_bytes,
                    "read_bytes": cached.read_bytes,
                    "limit_bytes": _MAX_SOURCE_BYTES,
                }
            )
        stripped = cached.stripped
        local_macros = dict(global_macros)
        local_macros.update(cached.defines)

        # HSE_VALUE in user .c (rare but possible)
        if "HSE_VALUE" in stripped:
            idx.hse_defines.extend(_extract_hse_defines_with_pp(stripped, str(cf), active_defines))

        # C99 for-loop declarations (only needed when AC5 + uC99=0)
        if not target.ac6 and not target.c99 and "for" in stripped:
            for m in _RE_C99_FOR.finditer(stripped):
                idx.c99_for_decls.append(
                    SourceHit(file=str(cf), line=_line_no_at(stripped, m.start()), token=m.group(0).strip())
                )
                break  # 1 hit per file is sufficient

        # AC5 legacy syntax (only needed when AC6 is enabled)
        if target.ac6 and ("__" in stripped or "pragma" in stripped):
            for tok_name, rx in _RE_AC5_TOKENS:
                m = rx.search(stripped)
                if m:
                    idx.ac5_legacy_tokens.append(
                        SourceHit(file=str(cf), line=_line_no_at(stripped, m.start()), token=tok_name)
                    )

        # Semihosting / stdio usage (only needed when MicroLIB is disabled)
        if not target.microlib:
            if ("semihosting" in stripped or "_sys_exit" in stripped) and _RE_NO_SEMIHOSTING.search(stripped):
                idx.no_semihosting_defined = True
            if any(k in stripped for k in ("printf", "puts", "putchar", "scanf", "getchar")):
                for m in _RE_STDIO_CALL.finditer(stripped):
                    prefix = stripped[max(0, m.start() - 16) : m.start()]
                    if _RE_STDIO_DECL_PREFIX.search(prefix):
                        continue
                    idx.stdio_calls.append(
                        SourceHit(file=str(cf), line=_line_no_at(stripped, m.start()), token=m.group(1))
                    )
                    break  # 1 hit per file is sufficient

        # GPIO writes & AF mode inits (fast C substring gate)
        has_gpio = "GPIO" in stripped or bool(local_macros)
        if has_gpio and "GPIO" in stripped:
            for m in _RE_GPIO_WRITE_CALL.finditer(stripped):
                api, port_tok, pin_expr = m.group(1), m.group(2), m.group(3)
                port = _resolve_port_name(port_tok, local_macros)
                if not port:
                    continue
                lineno = _line_no_at(stripped, m.start())
                for pnum in _resolve_pin_numbers(pin_expr, local_macros):
                    pname = _pin_name(port, pnum)
                    key = (pname, str(cf), lineno)
                    if key not in seen_gpio_writes:
                        seen_gpio_writes.add(key)
                        idx.gpio_pin_writes.append(
                            GpioPinUsage(pin=pname, port=port, pin_num=pnum, api=api, file=str(cf), line=lineno)
                        )

            # Direct register writes: GPIOx->BSRR / BRR / ODR
            if "->" in stripped:
                for m in _RE_GPIO_REG_WRITE.finditer(stripped):
                    port, reg_name, rhs = m.group(1), m.group(2), m.group(3)
                    lineno = _line_no_at(stripped, m.start())
                    for pnum in _resolve_pin_numbers(rhs, local_macros):
                        pname = _pin_name(port, pnum)
                        key = (pname, str(cf), lineno)
                        if key not in seen_gpio_writes:
                            seen_gpio_writes.add(key)
                            idx.gpio_pin_writes.append(
                                GpioPinUsage(
                                    pin=pname, port=port, pin_num=pnum, api=f"{port}->{reg_name}", file=str(cf), line=lineno
                                )
                            )

            # GPIO AF mode initializations
            if "GPIO_Init" in stripped:
                lines = stripped.splitlines()
                for m in _RE_GPIO_INIT_CALL.finditer(stripped):
                    api, port_tok, struct_var = m.group(1), m.group(2), m.group(3)
                    port = _resolve_port_name(port_tok, local_macros)
                    if not port:
                        continue
                    lineno = _line_no_at(stripped, m.start())
                    window = "\n".join(lines[max(0, lineno - 26) : lineno])
                    last_mode: str | None = None
                    for am in _RE_ANY_MODE_ASSIGN.finditer(window):
                        if am.group(1) == struct_var:
                            last_mode = am.group(2)
                    if last_mode not in _AF_MODE_TOKENS:
                        continue
                    pin_expr = None
                    for pm in _RE_PIN_ASSIGN.finditer(window):
                        if pm.group(1) == struct_var:
                            pin_expr = pm.group(2)
                    if not pin_expr:
                        continue
                    for pnum in _resolve_pin_numbers(pin_expr, local_macros):
                        pname = _pin_name(port, pnum)
                        key = (pname, str(cf), lineno)
                        if key not in seen_gpio_afs:
                            seen_gpio_afs.add(key)
                            idx.gpio_af_inits.append(
                                GpioPinUsage(
                                    pin=pname,
                                    port=port,
                                    pin_num=pnum,
                                    api=f"{api}({last_mode})",
                                    file=str(cf),
                                    line=lineno,
                                )
                            )

        # Timer OC initializations
        if "TIM_" in stripped or "HAL_TIM_PWM_Start" in stripped:
            for m in _RE_TIM_OC_INIT.finditer(stripped):
                lineno = _line_no_at(stripped, m.start())
                if m.group(1):
                    tok = f"{m.group(3)}_CH{m.group(2)}"
                else:
                    tok = f"TIM{m.group(5)}_CH{m.group(6)}"
                idx.tim_oc_inits.append(SourceHit(file=str(cf), line=lineno, token=tok))

        # v0.9.0 lightweight single-pass analyzer/optimizer signals (gated by fast substring checks)
        if "_IRQHandler" in stripped:
            for m_isr in _RE_IRQ_HANDLER_START.finditer(stripped):
                isr_name = m_isr.group(1)
                body_start = m_isr.end()
                depth = 1
                pos = body_start
                limit_pos = min(len(stripped), body_start + 8192)
                while pos < limit_pos and depth > 0:
                    ch = stripped[pos]
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                    pos += 1
                body = stripped[body_start : pos]
                for m_blk in _RE_ISR_BLOCKING.finditer(body):
                    idx.isr_blocking_calls.append(
                        SourceHit(
                            file=str(cf),
                            line=_line_no_at(stripped, body_start + m_blk.start()),
                            token=f"{isr_name} -> {m_blk.group(1)}()",
                        )
                    )
                    break

        if not idx.float_math_hits and ("float" in stripped or "f(" in stripped or "arm_pid" in stripped):
            m_fl = _RE_FLOAT_MATH.search(stripped)
            if m_fl:
                idx.float_math_hits.append(
                    SourceHit(file=str(cf), line=_line_no_at(stripped, m_fl.start()), token=m_fl.group(0).strip())
                )

        if "DMA" in stripped and _RE_DMA_CALL.search(stripped):
            idx.has_dma_calls = True

        if len(idx.periph_polling_hits) < 6 and any(
            k in stripped for k in ("SendData", "HAL_UART_Transmit", "HAL_SPI_Transmit", "HAL_I2C_Master_Transmit", "PollForConversion")
        ):
            m_pol = _RE_PERIPH_POLLING.search(stripped)
            if m_pol:
                idx.periph_polling_hits.append(
                    SourceHit(file=str(cf), line=_line_no_at(stripped, m_pol.start()), token=m_pol.group(1))
                )

        for p_tok in _RE_PERIPH_TOKEN.findall(stripped):
            idx.detected_peripherals.add(p_tok)

    # 6. Detect untracked user .c files in user source directories (0 false positives on vendor libs)
    excluded_resolved: set[Path] = set()
    for ex_rel in target.excluded_files:
        # Excluded files are explicitly disabled in Keil UI, not accidentally forgotten
        ex_name = Path(ex_rel).name.lower()
        for udir in user_c_dirs:
            cand = udir / ex_name
            if cand.exists():
                excluded_resolved.add(cand.resolve())

    for udir in sorted(user_c_dirs):
        try:
            with os.scandir(udir) as it:
                dir_entries = sorted(it, key=lambda e: e.name)
        except OSError:
            continue
        dir_names_lower = {e.name.lower() for e in dir_entries if e.is_file()}
        for entry in dir_entries:
            if not entry.name.lower().endswith(".c") or not entry.is_file():
                continue
            sib = Path(entry.path)
            if sib in compiled_c_set or sib in excluded_resolved:
                continue
            if _is_vendor_file(sib, root_resolved) or is_backup_or_copy_name(sib.name):
                continue
            hdr_name = f"{sib.stem.lower()}.h"
            header_included = hdr_name in idx.included_headers
            sibling_header_exists = hdr_name in dir_names_lower or hdr_name in user_headers_by_name
            sib_cached = _load_cached_c_file(sib)
            exported_funcs = (
                _RE_EXPORTED_FUNC.findall(sib_cached.stripped) if sib_cached is not None else []
            )
            if header_included or (sibling_header_exists and len(exported_funcs) > 0):
                try:
                    rel_display = str(sib.relative_to(root_resolved)).replace("\\", "/")
                except ValueError:
                    rel_display = sib.name
                idx.untracked_user_c_files.append(
                    {
                        "file": str(sib),
                        "rel_path": rel_display,
                        "name": sib.name,
                        "header_included": header_included,
                        "sibling_header": sibling_header_exists,
                        "exported_functions": exported_funcs[:5],
                    }
                )

    return idx
