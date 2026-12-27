"""Unified, hardened primitive parsers and safe path/file I/O for mcu-docs-mcp.

Hardened in v0.7.8 (T-01 / T-02 / T-05):
- `resolve_safe_path`: strict root-containment whitelist (`is_relative_to`) + symlink escape
  detection + Windows ADS / drive-relative rejection, with optional `root_dir` for CubeMX
  `MDK-ARM/` subdirectory layouts.
- `parse_mcu_int`: strict ASCII check (blocks full-width digits like '１２３'), blocks
  scientific notation ('1e5', '8e6') from being misparsed as unprefixed hex, handles
  leading-zero ST SVD hex ('00000010' -> 0x10) and 8-digit debugger snapshots.
- `parse_freq_hz`: ASCII-only regex with unit/comma normalization and non-positive rejection.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
import os
from pathlib import Path
import re
import stat
import xml.etree.ElementTree as ET

_WIN_SYMLINK_REPARSE_TAGS = frozenset({0xA000000C, 0xA0000003})  # SYMLINK, MOUNT_POINT (junction)

# Shared backup / copy name classifier (NEW-06: used by both discovery.py and source_scanner.py)
_BACKUP_STEM_OR_DIR_RE = re.compile(
    r"(?i)(?:(?<![a-z0-9])(?:copy|backup|bak|old)(?![a-z0-9])|副本|拷贝|备份|\(×\)|\(\d+\)\s*$|\s-\s*copy)"
)
_BACKUP_EXT_RE = re.compile(r"(?i)\.(?:orig|rej|bak\d*)$")


def is_backup_or_copy_name(name: str) -> bool:
    """Return True if a file or directory name looks like a backup/copy (incl. .orig/.rej/.bak)."""
    if not name:
        return False
    if _BACKUP_EXT_RE.search(name):
        return True
    stem = Path(name).stem if "." in name else name
    if _BACKUP_EXT_RE.search(stem):
        return True
    return bool(_BACKUP_STEM_OR_DIR_RE.search(stem))


def is_backup_or_copy_path(rel_path: Path) -> bool:
    """Return True if the file name or any intermediate directory component looks like a backup/copy."""
    if is_backup_or_copy_name(rel_path.name):
        return True
    for part in rel_path.parts[:-1]:
        if is_backup_or_copy_name(part):
            return True
    return False


class PathReason(str, Enum):
    """Unified, single-source-of-truth rejection codes for resolve_safe_path()."""

    EMPTY_PATH = "EMPTY_PATH"
    CONTROL_CHAR_IN_PATH = "CONTROL_CHAR_IN_PATH"
    UNC_PATH_REJECTED = "UNC_PATH_REJECTED"
    WINDOWS_DRIVE_RELATIVE_PATH_REJECTED = "WINDOWS_DRIVE_RELATIVE_PATH_REJECTED"
    WINDOWS_ADS_OR_COLON_IN_PATH = "WINDOWS_ADS_OR_COLON_IN_PATH"
    PATH_TRAVERSAL_SENSITIVE_TARGET = "PATH_TRAVERSAL_SENSITIVE_TARGET"
    PATH_TRAVERSAL_EXCESS_PARENT_HOPS = "PATH_TRAVERSAL_EXCESS_PARENT_HOPS"
    PATH_TRAVERSAL_CROSS_DRIVE = "PATH_TRAVERSAL_CROSS_DRIVE"
    SYMLINK_ESCAPE_OUTSIDE_ROOT = "SYMLINK_ESCAPE_OUTSIDE_ROOT"
    ABSOLUTE_PATH_OUTSIDE_PROJECT = "ABSOLUTE_PATH_OUTSIDE_PROJECT"
    PATH_OUTSIDE_PROJECT_ROOT = "PATH_OUTSIDE_PROJECT_ROOT"
    PATH_IS_ROOT_DIR = "PATH_IS_ROOT_DIR"
    INVALID_PATH = "INVALID_PATH"


PATH_REASON = PathReason

_RE_KEIL_PROJ_DIR = re.compile(
    r"(?i)(?:\$\(\s*(?:PROJ_DIR|ProjectDir)\s*\)\$?|\$(?:PROJ_DIR|ProjectDir)\$)"
)
_RE_KEIL_DOLLAR_P = re.compile(r"^\$P(?=[\\/]|$)")
_RE_KEIL_TARGET_NAME = re.compile(r"(?i)\$\(\s*(?:TARGET_NAME|TargetName)\s*\)|#T\b")
_RE_UNRESOLVED_VARS = re.compile(
    r"\$\([^)]+\)\$?|\$\{[^}]+\}|\$[A-Za-z][A-Za-z0-9_]{2,}\$|%[A-Za-z_][A-Za-z0-9_]*%|(?:^|[\\/])(\$[KJLDEFHSU]|@[LF]|#L)(?=[\\/]|$)"
)

_RE_HEX_BODY = re.compile(r"^[0-9a-f]+$", re.ASCII)
_RE_DEC_BODY = re.compile(r"^[0-9]+$", re.ASCII)
_RE_SCI_NOTATION = re.compile(r"^[1-9][0-9]*e[0-9]+$", re.ASCII)
_RE_FREQ_UNIT = re.compile(
    r"^\s*([+-]?(?:\d+(?:,\d{3})*|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(ghz|mhz|khz|hz)?\s*$",
    re.IGNORECASE | re.ASCII,
)
_UNIT_MULT = {
    "": 1.0,
    "hz": 1.0,
    "khz": 1_000.0,
    "mhz": 1_000_000.0,
    "ghz": 1_000_000_000.0,
}

_SENSITIVE_SEGMENTS = {
    "windows",
    "system32",
    "syswow64",
    "win.ini",
    "boot.ini",
    "sam",
    "passwd",
    "shadow",
    ".ssh",
}
_SENSITIVE_SUBSTRINGS = (
    "/etc/passwd",
    "/etc/shadow",
    "/windows/",
    "/system32/",
    "/syswow64/",
)


def parse_mcu_int(
    value: int | str | None,
    default: int | None = None,
    *,
    prefer_hex: bool = False,
    strict: bool = False,
) -> int | None:
    """Parse MCU/SVD/register integers robustly without crashing on leading-zero hex.

    Supports:
    - Python ``int`` (excluding ``bool``)
    - Prefixed literals: ``0x...``, ``0b...``, ``0o...``, CMSIS-SVD ``#10xx`` binary
    - Pure zero strings: ``"0"``, ``"00000000"`` -> ``0``
    - Unprefixed leading-zero hex (real ST SVD e.g. ``"00000010"`` -> ``0x10``,
      ``"00000020"`` -> ``0x20``, ``"00008200"`` -> ``0x8200``)
    - Unprefixed hex containing ``a-f`` (excluding scientific notation like ``"1e5"`` / ``"8e6"``)
    - When ``prefer_hex=True`` (for 32-bit debugger register snapshots such as
      ``decode_cortex_m_fault(hfsr="40000000")``): 8-digit hex strings are parsed
      in base 16 (``"40000000"`` -> ``0x40000000``) instead of decimal.
    - Rejects non-ASCII digits (e.g. full-width ``"１２３"``) and scientific notation.
    """
    if value is None:
        return default
    if isinstance(value, bool):
        if strict:
            raise ValueError(f"Boolean is not a valid MCU integer: {value!r}")
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if strict:
            raise ValueError(f"Float is not a valid MCU integer: {value!r}")
        return default

    raw = str(value).strip()
    if not raw:
        return default

    # T-05 (N-06): strictly reject non-ASCII characters (e.g. full-width digits '１２３')
    if not raw.isascii():
        if strict:
            raise ValueError(f"Non-ASCII MCU integer rejected: {value!r}")
        return default

    sign = 1
    body = raw
    if body[0] in "+-":
        if body[0] == "-":
            sign = -1
        body = body[1:].strip()
        if not body:
            if strict:
                raise ValueError(f"Invalid MCU integer: {value!r}")
            return default

    low = body.lower().replace("_", "")
    if not low:
        if strict:
            raise ValueError(f"Invalid MCU integer: {value!r}")
        return default

    try:
        if low.startswith("0x"):
            hex_part = low[2:]
            if not hex_part or not _RE_HEX_BODY.match(hex_part):
                raise ValueError("Invalid hex literal")
            return sign * int(hex_part.lstrip("0") or "0", 16)
        if low.startswith("0b"):
            bin_part = low[2:]
            if not bin_part or any(c not in "01" for c in bin_part):
                raise ValueError("Invalid binary literal")
            return sign * int(bin_part.lstrip("0") or "0", 2)
        if low.startswith("0o"):
            oct_part = low[2:]
            if not oct_part or any(c not in "01234567" for c in oct_part):
                raise ValueError("Invalid octal literal")
            return sign * int(oct_part.lstrip("0") or "0", 8)
        if low.startswith("#"):
            bits = low[1:].replace("x", "0")
            if not bits or any(c not in "01" for c in bits):
                raise ValueError("Invalid SVD binary literal")
            return sign * int(bits.lstrip("0") or "0", 2)

        # Pure zeros (e.g. "0", "00000000")
        stripped = low.lstrip("0")
        if not stripped:
            return 0

        # Leading-zero unprefixed hex (e.g. ST SVD resetValue="00000010", CFSR="00008200")
        if low.startswith("0") and _RE_HEX_BODY.match(stripped):
            return sign * int(stripped, 16)

        # Prefer base-16 for 8-digit 32-bit register dumps (e.g. HFSR="40000000")
        if prefer_hex and len(low) == 8 and _RE_HEX_BODY.match(low):
            return sign * int(low, 16)

        # Plain ASCII decimal integer
        if _RE_DEC_BODY.match(low):
            return sign * int(low, 10)

        # T-02 (N-02): do NOT misparse scientific notation ("1e5", "8e6", "3e8") as hex!
        if _RE_SCI_NOTATION.match(low) and not (prefer_hex and len(low) == 8):
            raise ValueError("Scientific notation is not a valid integer literal")

        # Unprefixed hex containing a-f (e.g. "deadbeef", "8a00")
        if _RE_HEX_BODY.match(low):
            return sign * int(low, 16)

        raise ValueError("Unrecognized MCU integer format")
    except ValueError:
        if strict:
            raise ValueError(f"Invalid MCU integer: {value!r}") from None
        return default


def parse_freq_hz(raw: str | float | int | None) -> tuple[float | None, str | None]:
    """Parse an MCU clock frequency into Hz and return ``(hz_value, diagnostic_code)``.

    Diagnostic codes:
    - ``None``: clean canonical positive numeric Hz
    - ``"NORMALIZED_FORMAT"``: parsed after normalizing commas (``8,000,000``) or
      unit suffixes (``72MHz``, ``500kHz``, ``8 MHz``)
    - ``"EMPTY_CLOCK"``: empty or ``None`` input
    - ``"NON_POSITIVE_CLOCK"``: zero or negative frequency (rejected, returns ``None``)
    - ``"INVALID_NUMERIC"``: unparseable, non-ASCII, ``NaN``, or ``Inf``
    """
    if raw is None:
        return None, "EMPTY_CLOCK"
    if isinstance(raw, bool):
        return None, "INVALID_NUMERIC"
    if isinstance(raw, (int, float)):
        val = float(raw)
        if not math.isfinite(val):
            return None, "INVALID_NUMERIC"
        if val <= 0.0:
            return None, "NON_POSITIVE_CLOCK"
        return val, None

    text = str(raw).strip()
    if not text:
        return None, "EMPTY_CLOCK"
    if not text.isascii():
        return None, "INVALID_NUMERIC"

    m = _RE_FREQ_UNIT.match(text)
    if not m:
        return None, "INVALID_NUMERIC"

    num_str, unit_raw = m.group(1), (m.group(2) or "").lower()
    had_comma = "," in num_str
    clean_num = num_str.replace(",", "")
    try:
        val = float(clean_num)
    except ValueError:
        return None, "INVALID_NUMERIC"

    if not math.isfinite(val):
        return None, "INVALID_NUMERIC"
    if val <= 0.0:
        return None, "NON_POSITIVE_CLOCK"

    hz = val * _UNIT_MULT[unit_raw]
    if not math.isfinite(hz) or hz <= 0.0:
        return None, "INVALID_NUMERIC"

    diag = "NORMALIZED_FORMAT" if (had_comma or bool(unit_raw)) else None
    return hz, diag


def _is_sensitive_path(norm: str, parts: list[str], resolved_parts: tuple[str, ...]) -> bool:
    low_norm = norm.lower()
    if any(sub in low_norm for sub in _SENSITIVE_SUBSTRINGS):
        return True
    for seg in parts:
        if seg.lower().rstrip(". ") in _SENSITIVE_SEGMENTS:
            return True
    for seg in resolved_parts:
        if seg.lower().rstrip(". ") in _SENSITIVE_SEGMENTS:
            return True
    return False


def expand_keil_path_vars(raw_path: str, *, target_name: str = "") -> tuple[str, list[str]]:
    """Expand project-local Keil uVision path variables and detect unresolved toolchain macros.

    - Safe project-local vars (``$(PROJ_DIR)$``, ``$(PROJ_DIR)``, ``$(ProjectDir)``, leading ``$P``)
      expand to ``.`` (the ``.uvprojx`` directory); ``$(TARGET_NAME)`` / ``#T`` expand to sanitized
      ``target_name`` (stripped of traversal/separator characters).
    - Any remaining unexpanded macros (e.g. ``$(TOOLS_DIR)``, ``$(SS_CC_DIR)``, ``$K``) are returned
      in ``unresolved_tokens`` so callers can degrade gracefully without false HIGH alerts.
    - Expanded paths MUST still be validated through ``resolve_safe_path()``.
    """
    if not raw_path:
        return "", []
    s = raw_path.strip()
    s = _RE_KEIL_PROJ_DIR.sub(".", s)
    s = _RE_KEIL_DOLLAR_P.sub(".", s)

    if target_name:
        safe_target = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", target_name.strip()).replace("..", "_")
        s = _RE_KEIL_TARGET_NAME.sub(safe_target, s)

    # Collapse redundant ././ prefixes without altering .. segments
    s = re.sub(r"^\.[\\/]\.[\\/]+", "./", s)

    unresolved: list[str] = []
    for m in _RE_UNRESOLVED_VARS.finditer(s):
        tok = m.group(1) if m.group(1) is not None else m.group(0)
        if tok not in unresolved:
            unresolved.append(tok)
    return s, unresolved


def check_unresolved_var_path_security(raw_path: str) -> PathReason | None:
    """Reject obvious security attacks disguised behind unresolved Keil/env path variables.

    Legitimate toolchain paths like ``$(TOOLS_DIR)\\ARM\\INC`` return ``None`` (graceful degradation),
    whereas disguised attacks like ``$(TOOLS_DIR)\\..\\..\\etc\\passwd`` or ``%USERPROFILE%\\.ssh\\id_rsa``
    are still caught as ``PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET``.
    """
    if not raw_path:
        return None
    if "\x00" in raw_path or any(ord(ch) < 32 for ch in raw_path):
        return PathReason.CONTROL_CHAR_IN_PATH
    norm = raw_path.strip().replace("\\", "/")
    if norm.startswith("//"):
        return PathReason.UNC_PATH_REJECTED
    parts = [p for p in norm.split("/") if p and p != "."]
    if _is_sensitive_path(norm, parts, ()):
        return PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET
    return None


def resolve_safe_path(
    base_dir: Path,
    rel_path: str,
    *,
    root_dir: Path | None = None,
    max_parent_hops: int = 4,
    allow_root: bool = False,
    _pre_resolved_roots: bool = False,
    _verified_dirs: set[Path] | None = None,
) -> tuple[Path | None, PathReason | None]:
    """Validate and resolve a project-referenced path using a strict root-containment whitelist.

    Invariants (v0.8.0):
    - Trust boundary is ``boundary = Path(root_dir or base_dir).resolve()``.
    - All rejection reasons come exclusively from ``PathReason``.
    - Fast path (``_verified_dirs``) is strictly mathematically equivalent to slow path
      (``_verified_dirs=None``): it never manufactures error codes and falls back to
      ``raw_cand.resolve()`` whenever safety/canonicality cannot be proven directly.
    """
    if not isinstance(rel_path, str) or not rel_path.strip():
        return None, PathReason.EMPTY_PATH
    if "\x00" in rel_path or any(ord(ch) < 32 for ch in rel_path):
        return None, PathReason.CONTROL_CHAR_IN_PATH

    norm = rel_path.strip().replace("\\", "/")

    # Reject UNC paths
    if norm.startswith("//"):
        return None, PathReason.UNC_PATH_REJECTED

    base_resolved = base_dir if _pre_resolved_roots else Path(base_dir).resolve()
    boundary = (
        (root_dir if _pre_resolved_roots else Path(root_dir).resolve())
        if root_dir is not None
        else base_resolved
    )

    # Check Windows drive letter, drive-relative, ADS, and POSIX absolute path
    is_win_abs = bool(re.match(r"^[A-Za-z]:/", norm)) or bool(re.match(r"^[A-Za-z]:$", norm))
    is_win_drive_rel = bool(re.match(r"^[A-Za-z]:[^/]", norm))
    is_posix_abs = norm.startswith("/")

    if is_win_drive_rel:
        return None, PathReason.WINDOWS_DRIVE_RELATIVE_PATH_REJECTED

    # Reject Windows Alternate Data Streams (e.g. "main.c:evil_stream") or stray colons
    colon_check = norm[2:] if is_win_abs else norm
    if ":" in colon_check:
        return None, PathReason.WINDOWS_ADS_OR_COLON_IN_PATH

    parts = [p for p in norm.split("/") if p and p != "."]

    # Build raw candidate (before symlink dereference)
    if is_win_abs or is_posix_abs:
        raw_cand = Path(norm)
    else:
        depth = 0
        max_up = 0
        for seg in parts:
            if seg == "..":
                depth -= 1
                if -depth > max_up:
                    max_up = -depth
            else:
                depth += 1
        if max_up > max_parent_hops:
            if _is_sensitive_path(norm, parts, ()):
                return None, PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET
            return None, PathReason.PATH_TRAVERSAL_EXCESS_PARENT_HOPS
        raw_cand = base_resolved / norm

    logical_norm = Path(os.path.normpath(str(raw_cand)))
    logical_in_boundary = logical_norm.is_relative_to(boundary)

    # Fast symlink-safe resolution: ONLY skips realpath() when guaranteed equivalent to raw_cand.resolve().
    # Never emits errors directly; falls back to raw_cand.resolve() if anything is ambiguous.
    resolved: Path | None = None
    if _verified_dirs is not None and logical_in_boundary and not (is_win_abs or is_posix_abs):
        if logical_norm == boundary:
            # Target IS the already-resolved trusted boundary root (e.g. ".", "./", ".\", "Start\..")
            resolved = boundary
        else:
            parent = logical_norm.parent
            parent_ok = parent == boundary or parent in _verified_dirs
            if not parent_ok and parent.is_relative_to(boundary):
                try:
                    p_res = parent.resolve()
                    if str(p_res) == str(parent) and p_res.is_relative_to(boundary):
                        _verified_dirs.add(parent)
                        parent_ok = True
                except OSError:
                    parent_ok = False
            if parent_ok:
                try:
                    st = os.lstat(logical_norm)
                    is_link = stat.S_ISLNK(st.st_mode) or (
                        getattr(st, "st_reparse_tag", 0) in _WIN_SYMLINK_REPARSE_TAGS
                    )
                    if not is_link:
                        resolved = logical_norm
                except FileNotFoundError:
                    resolved = logical_norm
                except OSError:
                    resolved = None

    if resolved is None:
        try:
            resolved = raw_cand.resolve()
        except OSError:
            return None, PathReason.INVALID_PATH

    # Cross-drive check (Windows)
    if boundary.drive and resolved.drive and resolved.drive.lower() != boundary.drive.lower():
        if _is_sensitive_path(norm, parts, resolved.parts):
            return None, PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET
        return None, PathReason.PATH_TRAVERSAL_CROSS_DRIVE

    resolved_in_boundary = resolved.is_relative_to(boundary)

    if not resolved_in_boundary:
        if _is_sensitive_path(norm, parts, resolved.parts):
            return None, PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET
        if logical_in_boundary:
            return None, PathReason.SYMLINK_ESCAPE_OUTSIDE_ROOT
        if is_win_abs or is_posix_abs:
            return None, PathReason.ABSOLUTE_PATH_OUTSIDE_PROJECT
        return None, PathReason.PATH_OUTSIDE_PROJECT_ROOT

    # Even inside boundary, block explicit sensitive targets (e.g. .ssh/id_rsa)
    if _is_sensitive_path(norm, parts, ()):
        return None, PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET

    # Reject pointing at the root directory itself (e.g. ".") unless explicitly allowed (e.g. IncludePath)
    if resolved == boundary and not allow_root:
        return None, PathReason.PATH_IS_ROOT_DIR

    return resolved, None


@dataclass(frozen=True)
class TextReadResult:
    """Result of bounded, dual-window safe text file reading (NEW-07)."""

    text: str
    encoding: str
    total_bytes: int
    read_bytes: int
    truncated: bool
    head_text: str = ""
    tail_text: str = ""


def _decode_bytes_safe(raw: bytes, *, strip_bom: bool = True, align_utf8_tail: bool = False) -> tuple[str, str]:
    data = raw
    if strip_bom and data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    if align_utf8_tail:
        # Skip up to 3 leading UTF-8 continuation bytes (10xxxxxx) after a mid-file seek
        skip = 0
        while skip < 3 and skip < len(data) and (data[skip] & 0xC0) == 0x80:
            skip += 1
        if skip:
            data = data[skip:]
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("gb18030", errors="replace"), "gb18030"


def read_text_safe_ex(
    path: str | Path,
    *,
    max_bytes: int = 4_194_304,
    head_bytes: int = 3_145_728,
    tail_bytes: int = 1_048_576,
) -> TextReadResult:
    """Safely read a text file with directory check, UTF-8/GB18030 fallback, and dual-window cap.

    Files <= ``max_bytes`` (default 4 MB) are read in full.
    Files > ``max_bytes`` are sampled with a head (3 MB) + tail (1 MB) dual window and return
    ``truncated=True`` so callers NEVER drop trailing code silently (NEW-07).
    """
    p = Path(path)
    if p.is_dir():
        raise IsADirectoryError(f"Expected a file, but got a directory: {p}")
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")

    total_bytes = p.stat().st_size
    if total_bytes <= max_bytes:
        raw = p.read_bytes()
        text, enc = _decode_bytes_safe(raw, strip_bom=True)
        return TextReadResult(
            text=text,
            encoding=enc,
            total_bytes=total_bytes,
            read_bytes=len(raw),
            truncated=False,
            head_text=text,
            tail_text="",
        )

    eff_head = min(head_bytes, max_bytes)
    eff_tail = min(tail_bytes, max(0, max_bytes - eff_head))
    with p.open("rb") as fh:
        head_raw = fh.read(eff_head)
        tail_raw = b""
        if eff_tail > 0 and total_bytes > eff_head:
            seek_pos = max(eff_head, total_bytes - eff_tail)
            fh.seek(seek_pos)
            tail_raw = fh.read(total_bytes - seek_pos)

    head_text, enc = _decode_bytes_safe(head_raw, strip_bom=True)
    tail_text, _tail_enc = _decode_bytes_safe(tail_raw, strip_bom=False, align_utf8_tail=True)
    combined = f"{head_text}\n{tail_text}" if tail_text else head_text
    return TextReadResult(
        text=combined,
        encoding=enc,
        total_bytes=total_bytes,
        read_bytes=len(head_raw) + len(tail_raw),
        truncated=True,
        head_text=head_text,
        tail_text=tail_text,
    )


def read_text_safe(path: str | Path, *, max_bytes: int = 1_048_576) -> tuple[str, str]:
    """Safely read a text file with directory check, size cap, and UTF-8 -> GB18030 fallback."""
    res = read_text_safe_ex(path, max_bytes=max_bytes, head_bytes=max_bytes, tail_bytes=0)
    return res.text, res.encoding


_RE_XML_FORBIDDEN = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def safe_parse_xml(path: str | Path, *, max_bytes: int = 32 * 1024 * 1024) -> ET.Element:
    """Safely parse an XML file with size cap and DOCTYPE/ENTITY rejection (XXE / Billion Laughs guard)."""
    p = Path(path)
    if p.is_dir():
        raise IsADirectoryError(f"Expected an XML file, got directory: {p}")
    if not p.is_file():
        raise FileNotFoundError(f"XML file not found: {p}")
    size = p.stat().st_size
    if size > max_bytes:
        raise ValueError(f"XML file '{p.name}' exceeds safety size limit ({size} > {max_bytes} bytes).")
    raw = p.read_bytes()
    if _RE_XML_FORBIDDEN.search(raw):
        raise ValueError("XML DOCTYPE/ENTITY declarations are forbidden for security.")
    return ET.fromstring(raw)
