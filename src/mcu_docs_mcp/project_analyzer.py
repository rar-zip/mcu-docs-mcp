"""Panoramic dual-source MCU project analyzer unifying architecture, readiness, optimization & GitHub search kit."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Callable

from .auditor import _run_audit_pipeline
from .github_reference import build_github_search_kit, extract_sanitized_fingerprint
from .i18n import resolve_lang
from .optimizer import run_optimization_diagnostics
from .pdf_index import ManualIndex
from .pin_af import PinDatabase
from .project_ir import ProjectIR, TargetIR
from .rules_uv import _infer_stm32_memory_limits
from .silicon_profiles import SiliconProfile
from .svd_index import SvdDatabase

_BUILD_BLOCKER_CODES = frozenset(
    {
        "UVPROJX_PARSE_ERROR",
        "UV_C99_REQUIRED",
        "UV_AC6_MIGRATION_RISK",
        "UV_BROKEN_FILE_REF",
        "UV_DEFINE_CONFLICT",
        "UV_STARTUP_MISMATCH",
        "UV_DEVICE_MEMORY_MISMATCH",
    }
)

_HW_RISK_CODES = frozenset(
    {
        "TIM_SHOOT_THROUGH_ZERO_DEADTIME",
        "SYSCLK_OVERCLOCK",
        "APB1_OVERCLOCK",
        "APB2_OVERCLOCK",
        "UV_MICROLIB_PRINTF",
        "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO",
        "HSE_VALUE_MISMATCH",
        "INVALID_PIN_AF",
        "CAN_SJW_EXCEEDS_TS2",
        "FDCAN_SJW_EXCEEDS_TS2",
        "FDCAN_DATA_SJW_EXCEEDS_TS2",
    }
)


def _detect_libraries(ir: ProjectIR) -> list[str]:
    libs: list[str] = []
    all_names_low: set[str] = set()
    all_defines: set[str] = set()
    for tgt in ir.targets:
        all_defines.update(tgt.define_map.keys())
        for fp in tgt.files:
            all_names_low.add(fp.lower())
        if tgt.source_index is not None:
            all_names_low.update(tgt.source_index.included_headers)

    if "USE_HAL_DRIVER" in all_defines or any("_hal_" in n for n in all_names_low):
        libs.append("HAL")
    if "USE_FULL_LL_DRIVER" in all_defines or any("_ll_" in n for n in all_names_low):
        libs.append("LL")
    if "USE_STDPERIPH_DRIVER" in all_defines or any("stm32f10x_" in n or "stdperiph" in n for n in all_names_low):
        libs.append("SPL")
    if any("freertos" in n or "cmsis_os" in n for n in all_names_low):
        libs.append("FreeRTOS")
    if any("fatfs" in n or "ff.h" in n for n in all_names_low):
        libs.append("FatFS")
    if any("lwip" in n for n in all_names_low):
        libs.append("LwIP")
    if any("lvgl" in n or "lv_conf" in n for n in all_names_low):
        libs.append("LVGL")
    if any("core_cm" in n or "cmsis" in n for n in all_names_low):
        libs.append("CMSIS")
    return libs


def _classify_layer(group_name: str, rel_file: str) -> str:
    g = (group_name or "").lower()
    p = rel_file.lower()
    name = Path(rel_file).name.lower()
    if name.startswith("startup_") or name.startswith("system_stm32") or g in ("start", "startup", "cmsis"):
        return "Startup"
    if any(k in g or k in p for k in ("hal_driver", "stdperiph", "library", "libraries", "fwlib", "drivers/stm32")):
        return "Vendor_HAL_SPL"
    if any(k in g or k in p for k in ("middleware", "freertos", "fatfs", "lwip", "lvgl", "usb", "rtos")):
        return "Middleware"
    if any(k in g or k in p for k in ("hardware", "bsp", "driver", "sensor", "module", "device", "board", "system")):
        return "Board_Drivers"
    return "Application"


def _safe_mermaid_id(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    if not cleaned or cleaned[0].isdigit():
        cleaned = "N_" + cleaned
    return cleaned


def _build_software_architecture(ir: ProjectIR) -> dict:
    layers: dict[str, list[str]] = {
        "Application": [],
        "Board_Drivers": [],
        "Middleware": [],
        "Vendor_HAL_SPL": [],
        "Startup": [],
    }
    untracked: list[str] = []
    missing: list[str] = []
    nodes: list[dict] = []
    edges: list[dict] = []

    tgt = ir.targets[0] if ir.targets else None
    if tgt is None:
        return {
            "layers": layers,
            "nodes": nodes,
            "edges": edges,
            "untracked_files": untracked,
            "missing_files": missing,
            "mermaid": "flowchart LR\n  IOC[\"CubeMX .ioc (no Keil .uvprojx)\"]",
        }

    # Map stem -> rel_path for compiled user files to build clean module dependency edges
    stem_to_rel: dict[str, str] = {}
    seen_files: set[str] = set()
    for g_name, g_files in tgt.groups.items():
        for fp in g_files:
            norm_fp = fp.lstrip("./")
            if norm_fp in seen_files:
                continue
            seen_files.add(norm_fp)
            layer = _classify_layer(g_name, norm_fp)
            layers[layer].append(norm_fp)
            if layer in ("Application", "Board_Drivers", "Middleware"):
                stem_to_rel[Path(norm_fp).stem.lower()] = norm_fp
                nodes.append({"id": norm_fp, "layer": layer, "status": "compiled", "group": g_name})

    missing = list(tgt.missing_files)
    for m_fp in missing:
        nodes.append({"id": m_fp.lstrip("./"), "layer": "Missing", "status": "missing", "group": ""})

    if tgt.source_index is not None:
        for u_item in tgt.source_index.untracked_user_c_files:
            rel_u = u_item["rel_path"]
            untracked.append(rel_u)
            stem_to_rel.setdefault(Path(rel_u).stem.lower(), rel_u)
            nodes.append({"id": rel_u, "layer": "Untracked", "status": "untracked", "group": ""})

        # Build edges from compiled user .c -> included user modules
        seen_edges: set[tuple[str, str]] = set()
        for src_rel, inc_headers in sorted(tgt.source_index.file_includes.items()):
            for hdr in inc_headers:
                hdr_stem = Path(hdr).stem.lower()
                dst_rel = stem_to_rel.get(hdr_stem)
                if dst_rel and dst_rel != src_rel and (src_rel, dst_rel) not in seen_edges:
                    seen_edges.add((src_rel, dst_rel))
                    edges.append({"from": src_rel, "to": dst_rel, "kind": "include"})

    # Render Mermaid flowchart LR (strictly quoting labels with special chars)
    m_lines = ["flowchart LR"]
    for n in nodes[:24]:
        nid = _safe_mermaid_id(n["id"])
        tag = ""
        if n["status"] == "untracked":
            tag = " [NOT COMPILED]"
        elif n["status"] == "missing":
            tag = " [MISSING]"
        label = f"{Path(n['id']).name}{tag}".replace('"', "'")
        m_lines.append(f'  {nid}["{label}"]')
    for e in edges[:30]:
        m_lines.append(f"  {_safe_mermaid_id(e['from'])} --> {_safe_mermaid_id(e['to'])}")
    if not nodes:
        m_lines.append('  TARGET["Keil Target (no user files)"]')

    return {
        "layers": layers,
        "nodes": nodes,
        "edges": edges,
        "untracked_files": untracked,
        "missing_files": missing,
        "mermaid": "\n".join(m_lines),
    }


def _build_topology(ir: ProjectIR, audit_report: dict, profile: SiliconProfile) -> dict:
    clocks = audit_report.get("clocks", {})
    clock_util: dict[str, Any] = {}
    for key, max_val in (
        ("sysclk_mhz", profile.max_sysclk_mhz),
        ("apb1_mhz", profile.max_apb1_mhz),
        ("apb2_mhz", profile.max_apb2_mhz),
    ):
        cur = clocks.get(key)
        if isinstance(cur, (int, float)) and max_val > 0:
            clock_util[key] = {
                "current_mhz": cur,
                "max_mhz": max_val,
                "utilization_pct": round(cur * 100.0 / max_val, 1),
            }
        else:
            clock_util[key] = {"current_mhz": None, "max_mhz": max_val, "utilization_pct": None}

    # Pin groups & conflict annotations
    conflict_pins: dict[str, list[str]] = {}
    for f in audit_report.get("findings", []):
        if f.get("code") in ("X_PIN_DRIVEN_BY_PERIPH_AND_GPIO", "INVALID_PIN_AF", "DUPLICATE_SIGNAL_PIN"):
            for m in re.findall(r"\bP[A-K]\d{1,2}\b", f.get("title", "")):
                conflict_pins.setdefault(m, []).append(f["code"])

    pin_groups: dict[str, list[dict]] = {}
    if ir.ioc is not None:
        for pin_name, p_info in sorted(ir.ioc.get("pins", {}).items()):
            sig = str(p_info.get("signal", "") or "")
            if not sig:
                continue
            grp = sig.split("_", 1)[0] if "_" in sig else sig
            base_pin = pin_name.split()[0].split("-")[0]
            pin_groups.setdefault(grp, []).append(
                {
                    "pin": base_pin,
                    "signal": sig,
                    "label": p_info.get("label", ""),
                    "conflicts": sorted(set(conflict_pins.get(base_pin, []))),
                }
            )
    else:
        # In uv_only mode, summarize pins observed in compiled C source (AF inits & GPIO writes)
        for tgt in ir.targets:
            sidx = tgt.source_index
            if sidx is None:
                continue
            af_pins = sorted({u.pin for u in sidx.gpio_af_inits})
            wr_pins = sorted({u.pin for u in sidx.gpio_pin_writes})
            if af_pins:
                pin_groups["Source_AF_Inits"] = [
                    {"pin": p, "signal": "AF", "conflicts": sorted(set(conflict_pins.get(p, [])))} for p in af_pins
                ]
            if wr_pins:
                pin_groups["Source_GPIO_Writes"] = [
                    {"pin": p, "signal": "GPIO_Write", "conflicts": sorted(set(conflict_pins.get(p, [])))} for p in wr_pins
                ]

    peripherals_active = sorted(
        set(ir.ioc.get("peripherals", {}).keys() if ir.ioc else ())
        | {p for t in ir.targets if t.source_index for p in t.source_index.detected_peripherals}
    )

    return {
        "clock_utilization": clock_util,
        "pin_groups": pin_groups,
        "peripherals": peripherals_active,
        "dma_requests": sorted(ir.ioc.get("dma", {}).keys()) if ir.ioc else [],
        "nvic_enabled": sorted(k for k, v in (ir.ioc.get("nvic", {}) if ir.ioc else {}).items() if v.get("enabled")),
    }


def _evaluate_test_readiness(audit_report: dict, zh: bool) -> tuple[str, str]:
    findings = audit_report.get("findings", [])
    codes = {f["code"] for f in findings}
    sevs = {f["severity"] for f in findings}

    if codes & _BUILD_BLOCKER_CODES:
        hit = sorted(codes & _BUILD_BLOCKER_CODES)
        return (
            "BLOCKED_BUILD",
            (f"存在阻断编译/链接的问题：{', '.join(hit)}" if zh else f"Build/link blockers detected: {', '.join(hit)}"),
        )
    if (codes & _HW_RISK_CODES) or "CRITICAL" in sevs:
        hit = sorted((codes & _HW_RISK_CODES) | {f["code"] for f in findings if f["severity"] == "CRITICAL"})
        return (
            "HIGH_HW_RISK",
            (f"存在高危硬件/运行时风险：{', '.join(hit)}" if zh else f"High hardware/runtime risks detected: {', '.join(hit)}"),
        )
    if "HIGH" in sevs or "WARN" in sevs:
        return (
            "NEEDS_ATTENTION",
            (
                f"可编译运行但存在 {len(findings)} 项需关注的告警，建议先核查再上板测试。"
                if zh
                else f"Buildable, but {len(findings)} warning(s) require attention before hardware testing."
            ),
        )
    skipped = audit_report.get("skipped", [])
    if skipped:
        skip_note = ", ".join(f"{s['reason']}({s['count']})" for s in skipped)
        return (
            "READY_FOR_TEST",
            (
                f"当前已覆盖规则全部通过（注意部分规则因缺源跳过：{skip_note}）。"
                if zh
                else f"All active rules passed (note skipped groups due to missing sources: {skip_note})."
            ),
        )
    return (
        "READY_FOR_TEST",
        "全部已覆盖硬件与构建规则均通过，可进入上板测试。" if zh else "All hardware and build checks passed; ready for bench testing.",
    )


def _extract_goal_focus(goal: str | None, audit_report: dict, sw_arch: dict, optimizations: list[dict]) -> dict | None:
    if not goal or not goal.strip():
        return None
    # Extract alphanumeric + Chinese 2+ char tokens for lightweight deterministic relevance matching
    raw_tokens = re.findall(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", goal)
    tokens = [t.lower() for t in raw_tokens if len(t) >= 2]
    if not tokens:
        return {"goal": goal.strip(), "matched_findings": [], "matched_modules": [], "matched_optimizations": []}

    def _matches(text: str) -> bool:
        low = text.lower()
        return any(tok in low for tok in tokens)

    m_findings = [
        f
        for f in audit_report.get("findings", [])
        if _matches(f"{f.get('code', '')} {f.get('title', '')} {f.get('detail', '')}")
    ]
    m_modules = [
        n["id"]
        for n in sw_arch.get("nodes", [])
        if _matches(f"{n.get('id', '')} {n.get('group', '')} {n.get('layer', '')}")
    ]
    m_opts = [
        o
        for o in optimizations
        if _matches(f"{o.get('id', '')} {o.get('title', '')} {o.get('evidence', '')} {o.get('suggestion', '')}")
    ]
    return {
        "goal": goal.strip(),
        "tokens": tokens[:10],
        "matched_findings": m_findings,
        "matched_modules": m_modules[:10],
        "matched_optimizations": m_opts,
    }


def analyze_project(
    ioc_path: str | Path | None = None,
    uvprojx_path: str | Path | None = None,
    *,
    path: str | Path | None = None,
    target_name: str | None = None,
    goal: str | None = None,
    include_backups: bool = False,
    include_map: bool = True,
    svd_db: SvdDatabase | None = None,
    pin_db: PinDatabase | None = None,
    svd_resolver: Callable[[str | None], SvdDatabase | None] | None = None,
    pin_db_resolver: Callable[[str | None], PinDatabase | None] | None = None,
    manual_index: ManualIndex | None = None,
    lang: str | None = None,
) -> dict:
    """Run single-pass panoramic MCU project analysis (architecture + readiness + optimizations + GitHub search kit).

    100% offline & deterministic (< 120 ms typical); reuses the v0.8.5 dual-source audit pipeline
    with zero redundant parsing.
    """
    zh = resolve_lang(lang) == "zh"
    audit_report, ir, profile, eff_svd, eff_pin = _run_audit_pipeline(
        ioc_path=ioc_path,
        uvprojx_path=uvprojx_path,
        svd_db=svd_db,
        pin_db=pin_db,
        manual_index=manual_index,
        lang=lang,
        path=path,
        target_name=target_name,
        svd_resolver=svd_resolver,
        pin_db_resolver=pin_db_resolver,
        include_backups=include_backups,
    )

    primary_t: TargetIR | None = ir.targets[0] if ir.targets else None
    max_flash, max_ram = _infer_stm32_memory_limits(ir.mcu_name)
    detected_libs = _detect_libraries(ir)

    optimizations, memory_usage = run_optimization_diagnostics(
        ir=ir,
        audit_report=audit_report,
        profile=profile,
        pin_db=eff_pin,
        include_map=include_map,
        zh=zh,
    )

    sw_arch = _build_software_architecture(ir)
    topology = _build_topology(ir, audit_report, profile)
    readiness, readiness_reason = _evaluate_test_readiness(audit_report, zh)
    goal_focus = _extract_goal_focus(goal, audit_report, sw_arch, optimizations)

    fingerprint = extract_sanitized_fingerprint(ir, audit_report, detected_libraries=detected_libs)
    github_search_kit = build_github_search_kit(fingerprint, zh=zh)

    # Hardware profile (never guesses missing values; marks absent sources cleanly)
    hardware_profile = {
        "mcu": ir.mcu_name or "UNKNOWN",
        "series": profile.series_name,
        "core": (primary_t.cpu.get("cpu_type") if primary_t else "") or "UNKNOWN",
        "max_flash_kb": (max_flash // 1024) if max_flash else None,
        "max_ram_kb": (max_ram // 1024) if max_ram else None,
        "max_sysclk_mhz": profile.max_sysclk_mhz,
        "max_apb1_mhz": profile.max_apb1_mhz,
        "max_apb2_mhz": profile.max_apb2_mhz,
        "toolchain": {
            "ide": "Keil MDK" if ir.has_uvprojx else (ir.mcu.get("toolchain") or "UNKNOWN"),
            "compiler": (primary_t.compiler if primary_t else "") or ("AC6" if (primary_t and primary_t.ac6) else "UNKNOWN"),
            "ac6": primary_t.ac6 if primary_t else None,
            "c99": primary_t.c99 if primary_t else None,
            "microlib": primary_t.microlib if primary_t else None,
            "optimization": primary_t.optimization if primary_t else None,
            "fpu_mode": primary_t.fpu_mode if primary_t else None,
        },
        "libraries": detected_libs,
        "memory_usage": memory_usage,
    }

    sev_summary = {
        "CRITICAL": sum(1 for f in audit_report["findings"] if f["severity"] == "CRITICAL"),
        "HIGH": sum(1 for f in audit_report["findings"] if f["severity"] == "HIGH"),
        "WARN": sum(1 for f in audit_report["findings"] if f["severity"] == "WARN"),
        "INFO": sum(1 for f in audit_report["findings"] if f["severity"] == "INFO"),
    }

    coverage = {
        "mode": ir.mode,
        "ioc": ir.has_ioc,
        "uvprojx": ir.has_uvprojx,
        "source": ir.has_source_index,
        "map_file": bool(memory_usage.get("map_available")),
        "svd": eff_svd is not None,
        "pin_db": eff_pin is not None,
        "details": audit_report["sources"],
    }

    return {
        "mode": ir.mode,
        "mcu": ir.mcu,
        "sources": coverage,
        "architecture": {
            "hardware_profile": hardware_profile,
            "topology": topology,
            "software_architecture": sw_arch,
        },
        "errors_and_readiness": {
            "test_readiness": readiness,
            "readiness_reason": readiness_reason,
            "finding_count": audit_report["finding_count"],
            "critical_count": audit_report["critical_count"],
            "summary_by_severity": sev_summary,
            "findings": audit_report["findings"],
            "conflicts": audit_report["conflicts"],
            "skipped": audit_report["skipped"],
            "diagnostics": audit_report["diagnostics"],
            "goal_focus": goal_focus,
        },
        "optimizations": optimizations,
        "github_search_kit": github_search_kit,
        "primary_citation": audit_report.get("primary_citation"),
    }


__all__ = ["analyze_project"]
