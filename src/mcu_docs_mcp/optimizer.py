"""Deterministic MCU project optimization engine (8 evidence-backed rules + safe .map parser)."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any

from .parsing import expand_keil_path_vars, resolve_safe_path
from .pin_af import PinDatabase
from .project_ir import ProjectIR, TargetIR
from .rules_uv import _infer_stm32_memory_limits
from .silicon_profiles import SiliconProfile

_MAX_MAP_TAIL_BYTES = 16_384
_MAX_MAP_FILE_BYTES = 16 * 1024 * 1024

_RE_ARMLINK_RO = re.compile(r"Total\s+RO\s+Size\s*\([^)]*\)\s+(\d+)")
_RE_ARMLINK_RW = re.compile(r"Total\s+RW\s+Size\s*\([^)]*\)\s+(\d+)")
_RE_ARMLINK_ROM = re.compile(r"Total\s+ROM\s+Size\s*\([^)]*\)\s+(\d+)")
_RE_ARMLINK_PROG = re.compile(r"Code=(\d+)\s+RO-data=(\d+)\s+RW-data=(\d+)\s+ZI-data=(\d+)")

# Cortex-M4F / M7 / M33 STM32 families that include hardware single/double precision FPU
_FPU_STM32_PREFIXES = ("STM32F3", "STM32F4", "STM32F7", "STM32G4", "STM32H7", "STM32L4", "STM32L5", "STM32U5", "STM32WB")


def parse_keil_map_file(
    project_root: Path,
    target: TargetIR | None,
    *,
    uvprojx_file: str | Path | None = None,
) -> dict:
    """Safely locate and parse a Keil ArmLink .map file strictly inside ``project_root``.

    Discovery priority (NEW-09):
      P1: ``target.listing_path`` and ``target.output_directory`` (exact ``{output_name}.map`` first,
          then freshest ``*.map`` by mtime).
      P2: ``uvprojx_dir/Listings``, ``uvprojx_dir/Objects``, and ``uvprojx_dir``.
      P3: ``project_root/Listings``, ``project_root/Objects``, ``project_root/MDK-ARM``, and ``project_root``.

    Reads only the final 16 KB of the .map file (fast even on multi-megabyte maps) and validates
    all candidate paths through ``resolve_safe_path()``. Always returns ``searched_paths``.
    """
    out_default: dict[str, Any] = {
        "map_available": False,
        "map_file": None,
        "flash_used_bytes": None,
        "ram_used_bytes": None,
        "flash_max_bytes": None,
        "ram_max_bytes": None,
        "flash_pct": None,
        "ram_pct": None,
        "searched_paths": [],
    }
    if target is None:
        return out_default

    root_res = project_root.resolve()
    max_flash, max_ram = _infer_stm32_memory_limits(target.device)
    out_default["flash_max_bytes"] = max_flash
    out_default["ram_max_bytes"] = max_ram

    uv_dir: Path | None = None
    if uvprojx_file:
        try:
            cand_uv_dir = Path(uvprojx_file).resolve().parent
            cand_uv_dir.relative_to(root_res)
            uv_dir = cand_uv_dir
        except (OSError, ValueError):
            uv_dir = None

    # Build deduplicated ordered list of safe search directories (P1 -> P2 -> P3)
    search_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    searched_rel: list[str] = []

    def _add_search_dir(dir_path: Path | None) -> None:
        if dir_path is None:
            return
        try:
            rel = dir_path.relative_to(root_res).as_posix()
        except ValueError:
            return
        res_dir, reason = resolve_safe_path(root_res, rel or ".", root_dir=root_res, allow_root=True)
        if reason is not None or res_dir is None:
            return
        if res_dir in seen_dirs:
            return
        seen_dirs.add(res_dir)
        search_dirs.append(res_dir)
        searched_rel.append(rel if rel else ".")

    def _add_raw_keil_dir(raw_dir: str, resolved_hint: str) -> None:
        if resolved_hint:
            try:
                _add_search_dir(Path(resolved_hint).resolve())
                return
            except OSError:
                pass
        if not raw_dir:
            return
        exp_dir, unres = expand_keil_path_vars(raw_dir, target_name=target.name)
        if unres:
            return
        base = uv_dir or root_res
        res_dir, reason = resolve_safe_path(base, exp_dir, root_dir=root_res, allow_root=True)
        if reason is None and res_dir is not None:
            _add_search_dir(res_dir)

    # P1: Keil TargetCommonOption <ListingPath> and <OutputDirectory>
    _add_raw_keil_dir(target.listing_path, target.resolved_listing_path)
    _add_raw_keil_dir(target.output_directory, target.resolved_output_directory)

    # P2: .uvprojx sibling Listings/, Objects/, and uv_dir itself
    if uv_dir is not None:
        _add_search_dir(uv_dir / "Listings")
        _add_search_dir(uv_dir / "Objects")
        _add_search_dir(uv_dir)

    # P3: project_root Listings/, Objects/, MDK-ARM/, and project_root itself
    _add_search_dir(root_res / "Listings")
    _add_search_dir(root_res / "Objects")
    _add_search_dir(root_res / "MDK-ARM")
    _add_search_dir(root_res)

    out_default["searched_paths"] = searched_rel

    out_name = (target.output_name or "").strip()
    chosen: Path | None = None

    for sdir in search_dirs:
        if not sdir.is_dir():
            continue
        # Exact {OutputName}.map inside this priority directory wins first
        if out_name:
            try:
                rel_exact = (sdir / f"{out_name}.map").relative_to(root_res).as_posix()
                resolved, reason = resolve_safe_path(root_res, rel_exact, root_dir=root_res, allow_root=False)
                if reason is None and resolved is not None and resolved.is_file():
                    if 0 < resolved.stat().st_size <= _MAX_MAP_FILE_BYTES:
                        chosen = resolved
                        break
            except (OSError, ValueError):
                pass
        # Otherwise pick the freshest (newest mtime) *.map inside this directory
        map_entries: list[tuple[float, str, Path]] = []
        try:
            with os.scandir(sdir) as it:
                for entry in it:
                    if not entry.name.lower().endswith(".map") or not entry.is_file():
                        continue
                    try:
                        st = entry.stat()
                    except OSError:
                        continue
                    if not (0 < st.st_size <= _MAX_MAP_FILE_BYTES):
                        continue
                    map_entries.append((st.st_mtime, entry.name.lower(), Path(entry.path)))
        except OSError:
            continue
        map_entries.sort(key=lambda item: (-item[0], item[1]))
        for _mtime, _lname, cand_path in map_entries:
            try:
                rel_cand = cand_path.relative_to(root_res).as_posix()
            except ValueError:
                continue
            resolved, reason = resolve_safe_path(root_res, rel_cand, root_dir=root_res, allow_root=False)
            if reason is None and resolved is not None and resolved.is_file():
                chosen = resolved
                break
        if chosen is not None:
            break

    if chosen is None:
        return out_default

    try:
        st_size = chosen.stat().st_size
        with chosen.open("rb") as fh:
            if st_size > _MAX_MAP_TAIL_BYTES:
                fh.seek(st_size - _MAX_MAP_TAIL_BYTES)
            tail_raw = fh.read(_MAX_MAP_TAIL_BYTES)
        tail_text = tail_raw.decode("utf-8", errors="replace")
    except OSError:
        return out_default

    flash_used: int | None = None
    ram_used: int | None = None

    m_rom = _RE_ARMLINK_ROM.search(tail_text)
    m_ro = _RE_ARMLINK_RO.search(tail_text)
    m_rw = _RE_ARMLINK_RW.search(tail_text)
    if m_rom and m_rw:
        flash_used = int(m_rom.group(1))
        ram_used = int(m_rw.group(1))
    elif m_ro and m_rw:
        flash_used = int(m_ro.group(1))
        ram_used = int(m_rw.group(1))
    else:
        m_prog = _RE_ARMLINK_PROG.search(tail_text)
        if m_prog:
            code_b, ro_b, rw_b, zi_b = (int(m_prog.group(i)) for i in range(1, 5))
            flash_used = code_b + ro_b + rw_b
            ram_used = rw_b + zi_b

    if flash_used is None and ram_used is None:
        return out_default

    try:
        rel_map = chosen.relative_to(root_res).as_posix()
    except ValueError:
        rel_map = chosen.name

    flash_pct = round(flash_used * 100.0 / max_flash, 1) if (flash_used is not None and max_flash) else None
    ram_pct = round(ram_used * 100.0 / max_ram, 1) if (ram_used is not None and max_ram) else None

    return {
        "map_available": True,
        "map_file": rel_map,
        "flash_used_bytes": flash_used,
        "ram_used_bytes": ram_used,
        "flash_max_bytes": max_flash,
        "ram_max_bytes": max_ram,
        "flash_pct": flash_pct,
        "ram_pct": ram_pct,
        "searched_paths": searched_rel,
    }


def _find_pin_alternatives(pin_db: PinDatabase, conflict_pin: str, signal: str, used_pins: set[str]) -> list[str]:
    """Query official PinDatabase for alternative pins supporting ``signal`` (excluding currently used pins)."""
    if not signal or signal.startswith("GPIO_"):
        return []
    sig_up = signal.upper()
    alts: list[str] = []
    for p_name, p_info in sorted(pin_db.pins.items()):
        base_pin = p_name.split()[0].split("-")[0].upper()
        if base_pin == conflict_pin.upper() or base_pin in used_pins:
            continue
        if any(s.signal.upper() == sig_up for s in p_info.signals):
            alts.append(base_pin)
    return alts[:6]


def run_optimization_diagnostics(
    *,
    ir: ProjectIR,
    audit_report: dict,
    profile: SiliconProfile,
    pin_db: PinDatabase | None = None,
    include_map: bool = True,
    zh: bool = True,
) -> tuple[list[dict], dict]:
    """Run all 8 evidence-backed optimization rules and return ``(optimizations, memory_usage)``."""
    opts: list[dict] = []
    primary_target = ir.targets[0] if ir.targets else None

    # Optional read-only .map parsing
    memory_usage = (
        parse_keil_map_file(ir.project_root, primary_target, uvprojx_file=ir.uvprojx_file)
        if include_map
        else {
            "map_available": False,
            "map_file": None,
            "flash_used_bytes": None,
            "ram_used_bytes": None,
            "flash_max_bytes": _infer_stm32_memory_limits(primary_target.device)[0] if primary_target else None,
            "ram_max_bytes": _infer_stm32_memory_limits(primary_target.device)[1] if primary_target else None,
            "flash_pct": None,
            "ram_pct": None,
            "searched_paths": [],
        }
    )
    if include_map and primary_target is not None and not memory_usage.get("map_available"):
        searched = memory_usage.get("searched_paths", [])
        ir.diagnostics.append(
            {
                "code": "MAP_NOT_FOUND",
                "severity": "INFO",
                "target": primary_target.name,
                "searched": searched,
                "message": (
                    f"未在已查目录找到 Keil .map 文件（{', '.join(searched) or '.'}）；请先在 Keil 中编译一次以解锁精确 Flash/RAM 占用评估。"
                    if zh
                    else f"No Keil .map file found in searched directories ({', '.join(searched) or '.'}); build once in Keil to unlock exact Flash/RAM usage analysis."
                ),
            }
        )

    # 1. OPT_COMPILER_LEVEL_O0
    for tgt in ir.targets:
        # In Keil uVision5 XML: <Optim>0</Optim> = default/-O0, <Optim>1</Optim> = Level 0 (-O0)
        if tgt.optimization in ("0", "1"):
            opt_desc = "-O0 (Level 0)" if tgt.optimization == "1" else "Default / -O0"
            opts.append(
                {
                    "id": "OPT_COMPILER_LEVEL_O0",
                    "category": "compile",
                    "impact": "MEDIUM",
                    "title": (
                        f"[{tgt.name}] 编译器当前处于未优化等级（<Optim>={tgt.optimization}，{opt_desc}）"
                        if zh
                        else f"[{tgt.name}] Compiler optimization is set to {opt_desc} (<Optim>={tgt.optimization})"
                    ),
                    "evidence": f"Keil Target '{tgt.name}' Cads/Optim={tgt.optimization} ({opt_desc})",
                    "suggestion": (
                        "功能验证稳定后建议切换到 -O1 或 -O2（AC6 可选 -Oz），可显著减小 Flash 体积并加快循环/中断响应；切换前请确认软件延时与硬件寄存器变量已标注 `volatile`。"
                        if zh
                        else "Switch to -O1/-O2 (or -Oz on AC6) after functional bring-up to reduce Flash footprint and speed up ISR/control loops; verify busy-wait delays and MMIO variables use `volatile`."
                    ),
                    "estimated_gain": "Flash -15%~35%, CPU +20%~40%",
                }
            )
            break

    # 2. OPT_FPU_UNUSED
    mcu_up = (ir.mcu_name or "").upper()
    if any(mcu_up.startswith(pref) for pref in _FPU_STM32_PREFIXES):
        for tgt in ir.targets:
            sidx = tgt.source_index
            if sidx is None or not sidx.float_math_hits:
                continue
            mc_low = tgt.misc_controls.lower()
            has_fpu_flag = (
                tgt.fpu_mode in ("1", "2")
                or "-mfpu=" in mc_low
                or "--fpu=" in mc_low
                or "__FPU_USED" in tgt.define_map
            )
            if not has_fpu_flag:
                h0 = sidx.float_math_hits[0]
                loc = f"{Path(h0.file).name}:{h0.line}"
                opts.append(
                    {
                        "id": "OPT_FPU_UNUSED",
                        "category": "compute",
                        "impact": "HIGH",
                        "title": (
                            f"[{tgt.name}] {ir.mcu_name} 支持硬件 FPU 但未在 Keil 中启用，而源码存在浮点运算"
                            if zh
                            else f"[{tgt.name}] Hardware FPU disabled on {ir.mcu_name} despite floating-point math in source"
                        ),
                        "evidence": f"{loc} (`{h0.token}`), Keil nArmFpu={tgt.fpu_mode or '0'}",
                        "suggestion": (
                            "在 Keil Options for Target -> Target -> Floating Point Hardware 选择 Single Precision，并优先使用 `sinf`/`sqrtf`/`float` 单精度后缀。"
                            if zh
                            else "Enable Single Precision FPU in Keil Target options and prefer single-precision `float`/`sinf`/`sqrtf` math."
                        ),
                        "estimated_gain": "Float / PID compute 5x-10x faster",
                    }
                )
                break

    # 3. OPT_ISR_BLOCKING_CALL
    for tgt in ir.targets:
        sidx = tgt.source_index
        if sidx is None or not sidx.isr_blocking_calls:
            continue
        samples = [f"{h.token} @ {Path(h.file).name}:{h.line}" for h in sidx.isr_blocking_calls[:4]]
        opts.append(
            {
                "id": "OPT_ISR_BLOCKING_CALL",
                "category": "realtime",
                "impact": "HIGH",
                "title": (
                    f"[{tgt.name}] 中断服务函数（IRQHandler）中检测到阻塞调用（{len(sidx.isr_blocking_calls)} 处）"
                    if zh
                    else f"[{tgt.name}] Blocking call(s) detected inside IRQHandler ({len(sidx.isr_blocking_calls)} site(s))"
                ),
                "evidence": "; ".join(samples),
                "suggestion": (
                    "严禁在中断内调用 `HAL_Delay` / `Delay_ms` / `printf` 或阻塞收发（易导致 SysTick 抢占死锁或丢失高频中断）；请改为在 ISR 中仅置标志位/写环形队列，由主循环或 DMA 异步处理。"
                    if zh
                    else "Avoid `HAL_Delay`/`Delay_ms`/`printf`/blocking I/O inside ISRs (risks SysTick priority deadlock and dropped interrupts). Set a volatile flag or push to a ring buffer and process in main loop/DMA."
                ),
                "estimated_gain": "Eliminates ISR deadlock & jitter",
            }
        )

    # 4. OPT_PERIPH_NO_DMA
    no_dma_evidence: list[str] = []
    if ir.ioc is not None:
        periphs = ir.ioc.get("peripherals", {})
        dma_reqs = " ".join(str(d.get("request", "")) for d in ir.ioc.get("dma", {}).values()).upper()
        for p_name, p_cfg in sorted(periphs.items()):
            p_up = p_name.upper()
            if p_up.startswith(("USART", "UART")):
                baud_raw = str(p_cfg.get("BaudRate", ""))
                m_b = re.search(r"\d+", baud_raw)
                if m_b and int(m_b.group(0)) >= 115200 and p_up not in dma_reqs:
                    no_dma_evidence.append(f".ioc {p_name} ({m_b.group(0)} bps) without DMA")
            elif p_up.startswith(("SPI", "ADC")) and p_up not in dma_reqs:
                no_dma_evidence.append(f".ioc {p_name} without DMA")
    for tgt in ir.targets:
        sidx = tgt.source_index
        if sidx is not None and sidx.periph_polling_hits and not sidx.has_dma_calls:
            h0 = sidx.periph_polling_hits[0]
            no_dma_evidence.append(f"{h0.token}() @ {Path(h0.file).name}:{h0.line} (no DMA init found)")
    if no_dma_evidence:
        opts.append(
            {
                "id": "OPT_PERIPH_NO_DMA",
                "category": "throughput",
                "impact": "MEDIUM",
                "title": (
                    "高吞吐外设当前以 CPU 阻塞轮询方式传输，未启用 DMA"
                    if zh
                    else "High-throughput peripheral(s) using CPU polling without DMA"
                ),
                "evidence": "; ".join(no_dma_evidence[:4]),
                "suggestion": (
                    "建议为串口收发、SPI/I2C 刷屏或 ADC 多通道采样启用 DMA + 环形缓冲区（RingBuffer），释放 CPU 算力给控制回路。"
                    if zh
                    else "Enable DMA + ring buffers for UART/SPI/I2C/ADC transfers to offload CPU cycles for control tasks."
                ),
                "estimated_gain": "CPU I/O overhead -50%~80%",
            }
        )

    # 5. OPT_CLOCK_UNDERUTILIZED
    if ir.ioc is not None:
        sysclk = ir.ioc.get("clocks", {}).get("sysclk_mhz")
        periphs = ir.ioc.get("peripherals", {})
        if (
            isinstance(sysclk, (int, float))
            and sysclk > 0
            and profile.max_sysclk_mhz > 0
            and sysclk <= profile.max_sysclk_mhz * 0.5
            and len(periphs) >= 1
        ):
            headroom = profile.max_sysclk_mhz / sysclk
            opts.append(
                {
                    "id": "OPT_CLOCK_UNDERUTILIZED",
                    "category": "clock",
                    "impact": "LOW",
                    "title": (
                        f"系统主频仅运行在 {sysclk:g} MHz（{profile.series_name} 上限 {profile.max_sysclk_mhz:g} MHz，利用率 {sysclk * 100 / profile.max_sysclk_mhz:.0f}%）"
                        if zh
                        else f"SYSCLK running at {sysclk:g} MHz ({sysclk * 100 / profile.max_sysclk_mhz:.0f}% of {profile.max_sysclk_mhz:g} MHz {profile.series_name} max)"
                    ),
                    "evidence": f".ioc SYSCLK={sysclk:g} MHz vs max {profile.max_sysclk_mhz:g} MHz with {len(periphs)} active peripheral(s)",
                    "suggestion": (
                        f"若非低功耗场景，可通过 PLL 提频（最高有 {headroom:.1f}x 主频余量），提频后请用 `calc_peripheral_timing` 重算 PWM/UART/CAN 分频寄存器。"
                        if zh
                        else f"Unless targeting low-power operation, PLL boost offers up to {headroom:.1f}x headroom; re-verify PWM/UART/CAN dividers via `calc_peripheral_timing`."
                    ),
                    "estimated_gain": f"Up to {headroom:.1f}x compute & PWM resolution",
                }
            )

    # 6. OPT_MAP_MEMORY_PRESSURE
    if memory_usage.get("map_available"):
        f_pct = memory_usage.get("flash_pct")
        r_pct = memory_usage.get("ram_pct")
        if (f_pct is not None and f_pct >= 80.0) or (r_pct is not None and r_pct >= 75.0):
            opts.append(
                {
                    "id": "OPT_MAP_MEMORY_PRESSURE",
                    "category": "memory",
                    "impact": "HIGH",
                    "title": (
                        f"链接器 .map 内存余量紧张（Flash {f_pct or 0}% / RAM {r_pct or 0}%）"
                        if zh
                        else f"High memory utilization in .map (Flash {f_pct or 0}% / RAM {r_pct or 0}%)"
                    ),
                    "evidence": (
                        f"{memory_usage['map_file']}: Flash={memory_usage['flash_used_bytes']} B "
                        f"({f_pct}%), RAM={memory_usage['ram_used_bytes']} B ({r_pct}%)"
                    ),
                    "suggestion": (
                        "建议将只读字库/查表数组加 `const` 放入 Flash、启用 MicroLIB 或开启 `-O2`/`-Oz` 优化，并核查启动文件 `Stack_Size`/`Heap_Size` 是否过量分配。"
                        if zh
                        else "Move read-only tables/fonts to Flash with `const`, enable MicroLIB or `-O2`/`-Oz`, and trim startup `Stack_Size`/`Heap_Size`."
                    ),
                    "estimated_gain": "Flash/RAM -10%~30%",
                }
            )

    # 7. OPT_PIN_CONFLICT_ALTERNATIVE
    pin_conflicts = [f for f in audit_report.get("findings", []) if f.get("code") == "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO"]
    if pin_conflicts and pin_db is not None and ir.ioc is not None:
        used_pins = {p.split()[0].split("-")[0].upper() for p in ir.ioc.get("pins", {})}
        alt_notes: list[str] = []
        for pf in pin_conflicts[:4]:
            m_pin = re.search(r"\b(P[A-K]\d{1,2})\b", pf.get("title", ""))
            if not m_pin:
                continue
            cpin = m_pin.group(1)
            sig = ""
            for raw_p, p_info in ir.ioc.get("pins", {}).items():
                if raw_p.upper().startswith(cpin):
                    sig = str(p_info.get("signal", ""))
                    break
            alts = _find_pin_alternatives(pin_db, cpin, sig, used_pins)
            if alts:
                alt_notes.append(f"{cpin} ({sig}) -> {', '.join(alts)}")
        if alt_notes:
            opts.append(
                {
                    "id": "OPT_PIN_CONFLICT_ALTERNATIVE",
                    "category": "pin",
                    "impact": "HIGH",
                    "title": (
                        "基于官方 PinDatabase 为冲突引脚推荐了可用替代引脚"
                        if zh
                        else "Alternative pin candidates found via official PinDatabase for conflicting pins"
                    ),
                    "evidence": "; ".join(alt_notes),
                    "suggestion": (
                        "可将软件 GPIO 或冲突外设信号迁移至上述同芯片合法空闲引脚，彻底消除双驱动冲突。"
                        if zh
                        else "Relocate the software GPIO or conflicting peripheral signal to one of the free pins above."
                    ),
                    "estimated_gain": "Resolves hardware pin contention",
                }
            )

    # 8. OPT_DEAD_OR_UNTRACKED_CODE
    hygiene_items: list[str] = []
    for tgt in ir.targets:
        if tgt.source_index and tgt.source_index.untracked_user_c_files:
            hygiene_items.extend(x["rel_path"] for x in tgt.source_index.untracked_user_c_files[:4])
        if tgt.missing_files:
            hygiene_items.extend(f"missing:{m}" for m in tgt.missing_files[:3])
    if ir.ignored_copies:
        hygiene_items.append(f"{len(ir.ignored_copies)} backup/copy project file(s)")
    if hygiene_items:
        opts.append(
            {
                "id": "OPT_DEAD_OR_UNTRACKED_CODE",
                "category": "hygiene",
                "impact": "LOW",
                "title": (
                    f"工程存在未入组源码或冗余/断链项（{len(hygiene_items)} 项）"
                    if zh
                    else f"Project has {len(hygiene_items)} untracked source, missing ref, or backup item(s)"
                ),
                "evidence": ", ".join(hygiene_items[:6]),
                "suggestion": (
                    "将实际需要的驱动文件（如 OLED.c）补入 Keil `<Files>` 分组，删除无用副本目录或废弃引用，保持构建与团队协作整洁。"
                    if zh
                    else "Add needed driver files to Keil build groups and clean up unused backups or broken references."
                ),
                "estimated_gain": "Cleaner builds & fewer integration bugs",
            }
        )

    impact_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    opts.sort(key=lambda item: impact_rank.get(item["impact"], 9))
    return opts, memory_usage
