"""Keil MDK .uvprojx (uv-only & dual-source) audit rules — 9 low-false-positive UV_* rules + path security."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from .project_ir import ProjectIR, TargetIR, _parse_define_int

# STM32 part-number flash density code -> Flash size in KiB
_STM32_FLASH_KIB: dict[str, int] = {
    "4": 16,
    "6": 32,
    "8": 64,
    "B": 128,
    "C": 256,
    "D": 384,
    "E": 512,
    "F": 768,
    "G": 1024,
    "H": 1536,
    "I": 2048,
}

# Conservative maximum SRAM (KiB) by STM32 subfamily (+ density fallback)
_STM32_RAM_KIB: dict[tuple[str, str], int] = {
    ("STM32F103", "4"): 6,
    ("STM32F103", "6"): 10,
    ("STM32F103", "8"): 20,
    ("STM32F103", "B"): 20,
    ("STM32F103", "C"): 48,
    ("STM32F103", "D"): 64,
    ("STM32F103", "E"): 64,
    ("STM32F103", "F"): 96,
    ("STM32F103", "G"): 96,
    ("STM32F101", "4"): 4,
    ("STM32F101", "6"): 6,
    ("STM32F101", "8"): 10,
    ("STM32F101", "B"): 16,
    ("STM32F105", "8"): 64,
    ("STM32F105", "B"): 64,
    ("STM32F105", "C"): 64,
    ("STM32F107", "B"): 64,
    ("STM32F107", "C"): 64,
    ("STM32F407", "E"): 192,
    ("STM32F407", "G"): 192,
    ("STM32F405", "G"): 192,
    ("STM32F411", "C"): 128,
    ("STM32F411", "E"): 128,
    ("STM32F429", "G"): 256,
    ("STM32F429", "I"): 256,
    ("STM32G431", "6"): 32,
    ("STM32G431", "8"): 32,
    ("STM32G431", "B"): 32,
    ("STM32G474", "B"): 128,
    ("STM32G474", "C"): 128,
    ("STM32G474", "E"): 128,
    ("STM32H743", "G"): 1024,
    ("STM32H743", "I"): 1024,
    ("STM32H750", "B"): 1024,
}

_RE_STM32_PART = re.compile(r"(?i)^(STM32([A-Z]\d)\d{2})[A-Z]([468BCDEFGHI])")
_RE_F1_DENSITY_MACRO = re.compile(r"^STM32F10X_(LD|MD|HD|XL|CL)(?:_VL)?$")
_RE_F1_STARTUP = re.compile(r"(?i)^startup_stm32f10x_(ld|md|hd|xl|cl)(?:_vl)?\.s$")
_RE_STARTUP_FAMILY = re.compile(r"(?i)^startup_(stm32[a-z]\d)[a-z0-9_]*\.s$")
_RE_FAMILY_DEFINE = re.compile(r"^STM32([A-Z]\d\d{2})xx$")


def _infer_stm32_memory_limits(device: str) -> tuple[int | None, int | None]:
    """Return (max_flash_bytes, max_ram_bytes) for an STM32 part number, or (None, None)."""
    m = _RE_STM32_PART.match((device or "").strip())
    if not m:
        return None, None
    subfamily = m.group(1).upper()
    dens = m.group(3).upper()
    flash_kib = _STM32_FLASH_KIB.get(dens)
    ram_kib = _STM32_RAM_KIB.get((subfamily, dens))
    return (
        flash_kib * 1024 if flash_kib is not None else None,
        ram_kib * 1024 if ram_kib is not None else None,
    )


def _expected_f1_density(device: str) -> str | None:
    d = (device or "").strip().upper()
    if d.startswith(("STM32F105", "STM32F107")):
        return "CL"
    m = _RE_STM32_PART.match(d)
    if not m or not m.group(1).upper().startswith("STM32F10"):
        return None
    code = m.group(3).upper()
    if code in ("4", "6"):
        return "LD"
    if code in ("8", "B"):
        return "MD"
    if code in ("C", "D", "E"):
        return "HD"
    if code in ("F", "G"):
        return "XL"
    return None


def rule_uv_unsafe_paths(ctx: dict[str, Any]) -> list[dict]:
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    if not ir.uv or not ir.uv.get("unsafe_paths"):
        return []
    unsafe_paths = ir.uv["unsafe_paths"]
    unsafe_list = ", ".join(unsafe_paths[:5])
    return [
        {
            "severity": "HIGH",
            "code": "UV_UNSAFE_PATH_TRAVERSAL",
            "title": (
                f"Keil 工程包含疑似越界路径引用（{len(unsafe_paths)} 项）"
                if zh
                else f"Keil project references {len(unsafe_paths)} unsafe/traversal path(s)"
            ),
            "detail": (
                f"已拦截越界路径，拒绝越出工程目录读取：{unsafe_list}"
                if zh
                else f"Blocked path traversal reference(s) outside project tree: {unsafe_list}"
            ),
            "citation": None,
        }
    ]


def rule_uv_device_memory_mismatch(ctx: dict[str, Any]) -> list[dict]:
    """UV_DEVICE_MEMORY_MISMATCH: flag only when configured Flash/RAM EXCEEDS silicon capacity."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        max_flash, max_ram = _infer_stm32_memory_limits(tgt.device)
        if max_flash is None and max_ram is None:
            continue

        # Prefer linker OnChipMemories; fall back to <Cpu> IROM/IRAM
        irom_list = tgt.on_chip_memories.get("irom") or tgt.cpu.get("irom") or []
        iram_list = tgt.on_chip_memories.get("iram") or tgt.cpu.get("iram") or []

        if max_flash is not None and irom_list:
            total_flash = sum(int(r.get("size", 0)) for r in irom_list)
            flash_base = 0x08000000
            max_end = max(
                (int(r.get("start", 0)) + int(r.get("size", 0)))
                for r in irom_list
                if int(r.get("start", 0)) >= flash_base
            ) if any(int(r.get("start", 0)) >= flash_base for r in irom_list) else 0
            if total_flash > max_flash or (max_end > flash_base + max_flash):
                findings.append(
                    {
                        "severity": "CRITICAL",
                        "code": "UV_DEVICE_MEMORY_MISMATCH",
                        "title": (
                            f"[{tgt.name}] 链接器 Flash 配置 ({total_flash // 1024} KB) 超出 {tgt.device} 芯片容量 ({max_flash // 1024} KB)"
                            if zh
                            else f"[{tgt.name}] Configured Flash ({total_flash // 1024} KB) exceeds {tgt.device} capacity ({max_flash // 1024} KB)"
                        ),
                        "detail": (
                            f"Keil Target '{tgt.name}' 配置的 IROM 越过了 {tgt.device} 实际 Flash 上限，烧录或运行时访问高位地址会触发 HardFault / 校验失败。"
                            if zh
                            else f"Keil target '{tgt.name}' IROM exceeds physical Flash on {tgt.device}; flashing or executing beyond {max_flash // 1024} KB will fail or HardFault."
                        ),
                        "citation": None,
                    }
                )

        if max_ram is not None and iram_list:
            total_ram = sum(int(r.get("size", 0)) for r in iram_list)
            if total_ram > max_ram:
                findings.append(
                    {
                        "severity": "CRITICAL",
                        "code": "UV_DEVICE_MEMORY_MISMATCH",
                        "title": (
                            f"[{tgt.name}] 链接器 SRAM 配置 ({total_ram // 1024} KB) 超出 {tgt.device} 芯片容量 ({max_ram // 1024} KB)"
                            if zh
                            else f"[{tgt.name}] Configured SRAM ({total_ram // 1024} KB) exceeds {tgt.device} capacity ({max_ram // 1024} KB)"
                        ),
                        "detail": (
                            f"Keil Target '{tgt.name}' 配置的 IRAM 总容量超出 {tgt.device} 物理 SRAM 上限，栈指针初始化（_initial_sp）将指向非法内存导致上电直接 HardFault！"
                            if zh
                            else f"Keil target '{tgt.name}' IRAM exceeds physical SRAM on {tgt.device}; initial stack pointer will land in unmapped memory and HardFault immediately."
                        ),
                        "citation": None,
                    }
                )
    return findings


def rule_uv_xtal_clock_inconsistent(ctx: dict[str, Any]) -> list[dict]:
    """UV_XTAL_CLOCK_INCONSISTENT: Keil <Cpu>CLOCK() debug timebase vs effective HSE_VALUE."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    ioc_hse: int | None = None
    if ir.ioc is not None and isinstance(ir.ioc.get("clocks", {}).get("hse_hz"), (int, float)):
        ioc_hse = int(ir.ioc["clocks"]["hse_hz"])

    for tgt in ir.targets:
        cpu_clk = tgt.cpu.get("clock_hz")
        if not isinstance(cpu_clk, int) or cpu_clk <= 0:
            continue

        # Determine effective runtime HSE_VALUE: Keil -DHSE_VALUE > .ioc HSE_VALUE > source #define HSE_VALUE
        eff_hse: int | None = None
        eff_src = ""
        if "HSE_VALUE" in tgt.define_map:
            v = _parse_define_int(tgt.define_map["HSE_VALUE"])
            if v:
                eff_hse = v
                eff_src = f"Keil Define HSE_VALUE={v}"
        if eff_hse is None and ioc_hse is not None:
            eff_hse = ioc_hse
            eff_src = f".ioc RCC.HSE_VALUE={ioc_hse}"
        if eff_hse is None and tgt.source_index is not None:
            hse_def = tgt.source_index.effective_hse_define()
            if hse_def is not None:
                eff_hse = hse_def.value_hz
                eff_src = f"{Path(hse_def.file).name}:{hse_def.line} (#define HSE_VALUE {hse_def.raw})"

        if eff_hse is not None and eff_hse != cpu_clk:
            findings.append(
                {
                    "severity": "WARN",
                    "code": "UV_XTAL_CLOCK_INCONSISTENT",
                    "title": (
                        f"[{tgt.name}] Keil Xtal 调试时钟 ({cpu_clk / 1e6:g} MHz) 与有效 HSE_VALUE ({eff_hse / 1e6:g} MHz) 不一致"
                        if zh
                        else f"[{tgt.name}] Keil <Cpu>CLOCK({cpu_clk}) ({cpu_clk / 1e6:g} MHz) differs from effective HSE_VALUE ({eff_hse / 1e6:g} MHz)"
                    ),
                    "detail": (
                        f"Keil Target 选项中的 <Cpu>CLOCK({cpu_clk}) 仅影响仿真器/SWO 跟踪与 Logic Analyzer 调试时基，"
                        f"当前与代码运行态有效晶振定义（{eff_src}）不一致，建议在 Options for Target -> Target -> Xtal(MHz) 中统一为 {eff_hse / 1e6:g} MHz。"
                        if zh
                        else f"Keil Target <Cpu>CLOCK({cpu_clk}) controls simulator/SWO/Logic Analyzer debug timebase and disagrees with effective runtime HSE ({eff_src}). Align Xtal(MHz) to {eff_hse / 1e6:g} MHz."
                    ),
                    "citation": None,
                }
            )
    return findings


def rule_uv_startup_mismatch(ctx: dict[str, Any]) -> list[dict]:
    """UV_STARTUP_MISMATCH: 3-way check across Device, density macro, and startup_*.s."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        dev = tgt.device.strip().upper()
        if not dev:
            continue
        dev_fam_m = re.match(r"^(STM32[A-Z]\d)", dev)
        dev_fam = dev_fam_m.group(1) if dev_fam_m else None

        # 1. Cross-family startup mismatch (e.g. STM32F407 with startup_stm32f10x_md.s)
        for sf in tgt.startup_files:
            sf_name = Path(sf).name
            m_sf_fam = _RE_STARTUP_FAMILY.match(sf_name)
            if dev_fam and m_sf_fam and m_sf_fam.group(1).upper() != dev_fam:
                findings.append(
                    {
                        "severity": "CRITICAL",
                        "code": "UV_STARTUP_MISMATCH",
                        "title": (
                            f"[{tgt.name}] 启动文件 {sf_name} 与芯片系列 {tgt.device} 跨系列不匹配"
                            if zh
                            else f"[{tgt.name}] Startup file {sf_name} does not match MCU family {tgt.device}"
                        ),
                        "detail": (
                            f"中断向量表与内核初始化完全不兼容（设备为 {tgt.device}，却链接了 {sf_name}）。"
                            if zh
                            else f"Interrupt vector table is incompatible (device is {tgt.device}, startup is {sf_name})."
                        ),
                        "citation": None,
                    }
                )

        # 2. STM32F1 density 3-way consistency: Device vs STM32F10X_{LD,MD,HD,XL,CL} vs startup_stm32f10x_*.s
        exp_dens = _expected_f1_density(dev)
        if exp_dens is not None:
            macro_dens = sorted(
                {m.group(1) for d in tgt.defines if (m := _RE_F1_DENSITY_MACRO.match(d))}
            )
            startup_dens = sorted(
                {m.group(1).upper() for sf in tgt.startup_files if (m := _RE_F1_STARTUP.match(Path(sf).name))}
            )
            mismatches: list[str] = []
            if macro_dens and exp_dens not in macro_dens:
                mismatches.append(f"宏={','.join(macro_dens)} (应为 {exp_dens})" if zh else f"define={','.join(macro_dens)} (expected {exp_dens})")
            if startup_dens and exp_dens not in startup_dens:
                mismatches.append(f"启动文件={','.join(startup_dens)} (应为 {exp_dens})" if zh else f"startup={','.join(startup_dens)} (expected {exp_dens})")
            if mismatches:
                findings.append(
                    {
                        "severity": "CRITICAL",
                        "code": "UV_STARTUP_MISMATCH",
                        "title": (
                            f"[{tgt.name}] STM32F1 密度等级与启动文件/宏不一致（Device={tgt.device} -> {exp_dens}）"
                            if zh
                            else f"[{tgt.name}] STM32F1 density mismatch for {tgt.device} (expected {exp_dens})"
                        ),
                        "detail": (
                            f"检测到不匹配项：{'；'.join(mismatches)}。错误密度启动文件会缺失 TIM/UART/DMA 中断向量或导致外设寄存器定义错位。"
                            if zh
                            else f"Mismatches: {'; '.join(mismatches)}. Wrong density startup/define causes missing IRQ handlers or wrong peripheral definitions."
                        ),
                        "citation": None,
                    }
                )
    return findings


def rule_uv_c99_required(ctx: dict[str, Any]) -> list[dict]:
    """UV_C99_REQUIRED: ARMCC5 without uC99/--c99/--gnu when source uses C99 for-loop decls."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        if tgt.ac6 or tgt.c99 or tgt.source_index is None:
            continue
        mc = tgt.misc_controls.lower()
        if "--c99" in mc or "--gnu" in mc or "-std=c99" in mc or "-std=c11" in mc or "-std=gnu99" in mc:
            continue
        hits = tgt.source_index.c99_for_decls
        if hits:
            sample = ", ".join(f"{Path(h.file).name}:{h.line}" for h in hits[:3])
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "UV_C99_REQUIRED",
                    "title": (
                        f"[{tgt.name}] ARMCC5 未开启 C99 模式，但源码使用了 C99 循环变量声明"
                        if zh
                        else f"[{tgt.name}] ARMCC5 C99 mode disabled, but source uses C99 for-loop declarations"
                    ),
                    "detail": (
                        f"在 {sample} 等处检测到 `for (int i = ...)` 语法，而 Keil Target 未勾选 C99 Mode (uC99=0) 且 MiscControls 无 --c99，编译会直接报错。"
                        if zh
                        else f"Found C99 `for (type var = ...)` at {sample}, while uC99=0 and MiscControls has no --c99/--gnu."
                    ),
                    "citation": None,
                }
            )
    return findings


def rule_uv_ac6_migration_risk(ctx: dict[str, Any]) -> list[dict]:
    """UV_AC6_MIGRATION_RISK: ARM Compiler 6 enabled with AC5-only legacy syntax in source."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        if not tgt.ac6 or tgt.source_index is None:
            continue
        hits = tgt.source_index.ac5_legacy_tokens
        if hits:
            sample = ", ".join(f"{h.token} ({Path(h.file).name}:{h.line})" for h in hits[:4])
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "UV_AC6_MIGRATION_RISK",
                    "title": (
                        f"[{tgt.name}] 已启用 ARM Compiler 6 (AC6)，但源码含 AC5 遗留语法"
                        if zh
                        else f"[{tgt.name}] ARM Compiler 6 (AC6) enabled with AC5-only legacy syntax"
                    ),
                    "detail": (
                        f"检测到 AC5 专属语法：{sample}。在 AC6 (armclang) 下会导致编译失败，请迁移至 `__attribute__((section(...)))` / 内联汇编 / `__asm(\".global __use_no_semihosting\")`。"
                        if zh
                        else f"Found AC5-only syntax: {sample}. Migrate to armclang equivalents (__attribute__, GNU inline asm)."
                    ),
                    "citation": None,
                }
            )
    return findings


def rule_uv_microlib_printf(ctx: dict[str, Any]) -> list[dict]:
    """UV_MICROLIB_PRINTF: stdio calls with MicroLIB disabled and no __use_no_semihosting retarget."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        if tgt.microlib or tgt.source_index is None:
            continue
        if tgt.source_index.stdio_calls and not tgt.source_index.no_semihosting_defined:
            sample = ", ".join(f"{h.token}() @ {Path(h.file).name}:{h.line}" for h in tgt.source_index.stdio_calls[:3])
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "UV_MICROLIB_PRINTF",
                    "title": (
                        f"[{tgt.name}] 调用了 stdio 输出但未启用 MicroLIB 且未关闭半主机模式（脱机卡死风险）"
                        if zh
                        else f"[{tgt.name}] stdio called with MicroLIB disabled and no __use_no_semihosting (semihosting hang risk)"
                    ),
                    "detail": (
                        f"在 {sample} 检测到标准库输入/输出调用，而 Keil 未勾选 Use MicroLIB (useUlib=0) 且源码未定义 `__use_no_semihosting` / `_sys_exit`。脱离仿真器独立上电时 MCU 会卡死在 BKPT 0xAB！"
                        if zh
                        else f"Detected stdio usage at {sample} with useUlib=0 and no __use_no_semihosting/_sys_exit retargeting. MCU will hang on BKPT 0xAB when detached from debugger!"
                    ),
                    "citation": None,
                }
            )
    return findings


def rule_uv_broken_file_ref(ctx: dict[str, Any]) -> list[dict]:
    """UV_BROKEN_FILE_REF: Keil <Files> or <IncludePath> entries missing on disk."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        if tgt.missing_files or tgt.missing_include_paths:
            parts: list[str] = []
            if tgt.missing_files:
                parts.append(
                    (f"缺失源文件 {len(tgt.missing_files)} 个: " if zh else f"{len(tgt.missing_files)} missing file(s): ")
                    + ", ".join(tgt.missing_files[:4])
                )
            if tgt.missing_include_paths:
                parts.append(
                    (
                        f"缺失头文件目录 {len(tgt.missing_include_paths)} 个: "
                        if zh
                        else f"{len(tgt.missing_include_paths)} missing include dir(s): "
                    )
                    + ", ".join(tgt.missing_include_paths[:4])
                )
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "UV_BROKEN_FILE_REF",
                    "title": (
                        f"[{tgt.name}] Keil 工程引用了磁盘上不存在的文件或头文件目录"
                        if zh
                        else f"[{tgt.name}] Keil project references missing file(s) or include path(s)"
                    ),
                    "detail": "；".join(parts) if zh else "; ".join(parts),
                    "citation": None,
                }
            )
    return findings


def rule_uv_source_not_compiled(ctx: dict[str, Any]) -> list[dict]:
    """UV_SOURCE_NOT_COMPILED: user .c file sitting beside compiled user sources but missing from Keil <Files>."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        if tgt.source_index is None or not tgt.source_index.untracked_user_c_files:
            continue
        for item in tgt.source_index.untracked_user_c_files:
            rel_p = item["rel_path"]
            reason_zh = (
                "同名头文件已被工程代码 #include"
                if item.get("header_included")
                else f"同级存在同名头文件且定义了导出函数 ({', '.join(item.get('exported_functions', [])[:3])})"
            )
            reason_en = (
                "matching .h header is #included by compiled code"
                if item.get("header_included")
                else f"matching .h exists and defines exported functions ({', '.join(item.get('exported_functions', [])[:3])})"
            )
            findings.append(
                {
                    "severity": "WARN",
                    "code": "UV_SOURCE_NOT_COMPILED",
                    "title": (
                        f"[{tgt.name}] 用户源码 {rel_p} 未加入 Keil 编译组"
                        if zh
                        else f"[{tgt.name}] User source file {rel_p} is not included in Keil build groups"
                    ),
                    "detail": (
                        f"{rel_p} 位于已参与编译的用户源码目录中且{reason_zh}，但未列入 .uvprojx 的 <Files> 编译列表，容易导致未定义符号链接错误或修改不生效。"
                        if zh
                        else f"{rel_p} resides in a compiled user source directory and {reason_en}, yet is missing from .uvprojx <Files>."
                    ),
                    "citation": None,
                }
            )
    return findings


def rule_source_file_truncated(ctx: dict[str, Any]) -> list[dict]:
    """SOURCE_FILE_TRUNCATED (NEW-07): warn whenever a compiled C source exceeds the dual-window scan cap."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []
    for tgt in ir.targets:
        if tgt.source_index is None or not tgt.source_index.truncated_files:
            continue
        for item in tgt.source_index.truncated_files:
            rel_p = item["rel_path"]
            total_mb = item["total_bytes"] / (1024.0 * 1024.0)
            read_mb = item["read_bytes"] / (1024.0 * 1024.0)
            findings.append(
                {
                    "severity": "WARN",
                    "code": "SOURCE_FILE_TRUNCATED",
                    "title": (
                        f"[{tgt.name}] 源码文件 {rel_p} 体积过大（{total_mb:.2f} MB），已采用头尾双窗口采样扫描（已扫 {read_mb:.2f} MB）"
                        if zh
                        else f"[{tgt.name}] Source file {rel_p} ({total_mb:.2f} MB) exceeded scan cap; sampled head+tail ({read_mb:.2f} MB)"
                    ),
                    "detail": (
                        f"文件 {rel_p} 共 {item['total_bytes']:,} 字节（上限 {item['limit_bytes']:,} 字节），扫描器已覆盖前 3 MB 与后 1 MB，但中间省略区间可能存在未检出风险，建议拆分大数组/字库至独立文件。"
                        if zh
                        else f"{rel_p} is {item['total_bytes']:,} bytes (limit {item['limit_bytes']:,} bytes). Head (3 MB) and tail (1 MB) were scanned; middle gap was skipped. Split large lookup tables/fonts into separate files."
                    ),
                    "citation": None,
                }
            )
    return findings


def rule_uv_define_conflict(ctx: dict[str, Any]) -> list[dict]:
    """UV_DEFINE_CONFLICT: mutually exclusive SPL/HAL or density/device preprocessor defines."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    findings: list[dict] = []

    for tgt in ir.targets:
        defs = set(tgt.define_map.keys())
        conflicts: list[str] = []
        if "USE_STDPERIPH_DRIVER" in defs and "USE_HAL_DRIVER" in defs:
            conflicts.append("USE_STDPERIPH_DRIVER + USE_HAL_DRIVER")
        f1_dens = sorted(d for d in defs if _RE_F1_DENSITY_MACRO.match(d))
        if len(f1_dens) > 1:
            conflicts.append(" / ".join(f1_dens))
        fam_defs = sorted(d for d in defs if _RE_FAMILY_DEFINE.match(d))
        if len(fam_defs) > 1:
            conflicts.append(" / ".join(fam_defs))

        if conflicts:
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "UV_DEFINE_CONFLICT",
                    "title": (
                        f"[{tgt.name}] Keil 预编译宏存在互斥冲突（{', '.join(conflicts)}）"
                        if zh
                        else f"[{tgt.name}] Conflicting Keil preprocessor defines ({', '.join(conflicts)})"
                    ),
                    "detail": (
                        "同时定义互斥的固件库或芯片密度宏会导致条件编译分支紊乱、寄存器偏移错误或重定义编译失败，请仅保留当前目标芯片对应的唯一宏。"
                        if zh
                        else "Mutually exclusive firmware library or density macros cause broken #ifdef branches and register mismatches. Keep only the active target define."
                    ),
                    "citation": None,
                }
            )
    return findings
