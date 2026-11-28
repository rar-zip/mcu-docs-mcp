"""Semantic .ioc and .uvprojx diff engine with derived clock/bitrate/Keil-regression impact warnings."""

from __future__ import annotations

import re

from .calculators import calc_uart_baud, eval_can_bittiming
from .silicon_profiles import resolve_silicon_profile


def _extract_define_map(defines: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for d in defines:
        if "=" in d:
            k, v = d.split("=", 1)
            out[k.strip()] = v.strip()
        else:
            out[d.strip()] = "1"
    return out


def _parse_int_loose(val: str | None) -> int | None:
    if not val:
        return None
    m_tq = re.search(r"(\d+)\s*TQ\b", str(val), re.IGNORECASE)
    if m_tq:
        return int(m_tq.group(1))
    nums = re.findall(r"(\d+)", str(val))
    return int(nums[-1]) if nums else None


def diff_ioc(before: dict, after: dict) -> dict:
    """Compute semantic diff between two parsed .ioc structures."""
    pin_changes: list[dict] = []
    b_pins = before.get("pins", {})
    a_pins = after.get("pins", {})
    for pin in sorted(set(b_pins) | set(a_pins)):
        bp = b_pins.get(pin, {})
        ap = a_pins.get(pin, {})
        b_sig = bp.get("signal", "(unassigned)")
        a_sig = ap.get("signal", "(unassigned)")
        b_lbl = bp.get("label", "")
        a_lbl = ap.get("label", "")
        b_mode = bp.get("mode", "")
        a_mode = ap.get("mode", "")
        if (b_sig, b_lbl, b_mode) != (a_sig, a_lbl, a_mode):
            pin_changes.append(
                {
                    "pin": pin,
                    "before_signal": b_sig,
                    "after_signal": a_sig,
                    "before_label": b_lbl,
                    "after_label": a_lbl,
                    "before_mode": b_mode,
                    "after_mode": a_mode,
                }
            )

    clock_changes: list[dict] = []
    b_clk = before.get("clocks", {})
    a_clk = after.get("clocks", {})
    for key in sorted(set(b_clk) | set(a_clk)):
        if key.endswith("_hz"):
            continue
        bv = b_clk.get(key)
        av = a_clk.get(key)
        if bv != av:
            clock_changes.append({"domain": key, "before": bv, "after": av})

    periph_changes: list[dict] = []
    b_per = before.get("peripherals", {})
    a_per = after.get("peripherals", {})
    for periph in sorted(set(b_per) | set(a_per)):
        bp = b_per.get(periph, {})
        ap = a_per.get(periph, {})
        for param in sorted(set(bp) | set(ap)):
            bv = bp.get(param)
            av = ap.get(param)
            if bv != av:
                periph_changes.append(
                    {
                        "peripheral": periph,
                        "parameter": param,
                        "before": bv,
                        "after": av,
                    }
                )

    dma_changes: list[dict] = []
    b_dma = before.get("dma", {})
    a_dma = after.get("dma", {})
    for dkey in sorted(set(b_dma) | set(a_dma)):
        if b_dma.get(dkey) != a_dma.get(dkey):
            dma_changes.append({"dma_key": dkey, "before": b_dma.get(dkey), "after": a_dma.get(dkey)})

    # Derived hardware impact warnings
    warnings: list[dict] = []

    # 1. CAN1 bitrate drift when APB1 clock or CAN1 parameters change
    b_apb1 = b_clk.get("apb1_mhz")
    a_apb1 = a_clk.get("apb1_mhz")
    b_can = b_per.get("CAN1", {})
    a_can = a_per.get("CAN1", {})
    if a_can and isinstance(a_apb1, (int, float)) and isinstance(b_apb1, (int, float)):
        b_brp = _parse_int_loose(b_can.get("Prescaler"))
        b_ts1 = _parse_int_loose(b_can.get("BS1"))
        b_ts2 = _parse_int_loose(b_can.get("BS2"))
        a_brp = _parse_int_loose(a_can.get("Prescaler"))
        a_ts1 = _parse_int_loose(a_can.get("BS1"))
        a_ts2 = _parse_int_loose(a_can.get("BS2"))
        if all(x is not None for x in (b_brp, b_ts1, b_ts2, a_brp, a_ts1, a_ts2)):
            old_can = eval_can_bittiming(float(b_apb1), int(b_brp), int(b_ts1), int(b_ts2))
            new_can = eval_can_bittiming(float(a_apb1), int(a_brp), int(a_ts1), int(a_ts2))
            if abs(old_can["bitrate_kbps"] - new_can["bitrate_kbps"]) > 0.5:
                warnings.append(
                    {
                        "severity": "CRITICAL",
                        "category": "CAN_BITRATE_DRIFT",
                        "message": (
                            f"APB1 clock shifted {b_apb1:g} MHz -> {a_apb1:g} MHz without re-tuning CAN1: "
                            f"actual CAN bitrate drifted from {old_can['bitrate_kbps']} kbps to "
                            f"{new_can['bitrate_kbps']} kbps (SP {new_can['sample_point_pct']}%)."
                        ),
                    }
                )

    # 2. USART baudrate verification under new APB1/APB2 clocks
    profile = resolve_silicon_profile(after.get("mcu", {}).get("user_name") or after.get("mcu", {}).get("name"))
    for p_name, p_cfg in a_per.items():
        if not p_name.startswith(("USART", "UART")):
            continue
        baud = _parse_int_loose(p_cfg.get("BaudRate"))
        if not baud:
            continue
        is_apb2 = p_name in profile.apb2_uarts
        pclk_key = "apb2_mhz" if is_apb2 else "apb1_mhz"
        a_pclk = a_clk.get(pclk_key)
        if isinstance(a_pclk, (int, float)) and a_pclk > 0:
            res = calc_uart_baud(float(a_pclk), baud)
            if res["status"] != "OK":
                warnings.append(
                    {
                        "severity": res["status"],
                        "category": "UART_BAUD_ERROR",
                        "message": (
                            f"{p_name} @ {baud} bps on {pclk_key.upper()}={a_pclk:g} MHz has "
                            f"{res['error_percent']:+.3f}% error (BRR={res['brr_hex']})."
                        ),
                    }
                )

    # 3. Complementary PWM dead-time = 0 check
    for tim_name in sorted(a_per):
        if not tim_name.startswith(("TIM1", "TIM8")):
            continue
        has_ch = any(
            pin_info.get("signal", "").startswith(f"{tim_name}_CH") and not pin_info.get("signal", "").endswith("N")
            for pin_info in a_pins.values()
        )
        has_chn = any(
            pin_info.get("signal", "").startswith(f"{tim_name}_CH") and pin_info.get("signal", "").endswith("N")
            for pin_info in a_pins.values()
        )
        dead_time = _parse_int_loose(a_per[tim_name].get("DeadTime"))
        if has_ch and has_chn and (dead_time is None or dead_time == 0):
            warnings.append(
                {
                    "severity": "CRITICAL",
                    "category": "COMPLEMENTARY_SHOOT_THROUGH",
                    "message": (
                        f"{tim_name} uses complementary outputs (CHx + CHxN) with DeadTime=0! "
                        f"Risk of half-bridge shoot-through; configure {tim_name}_BDTR.DTG[7:0]."
                    ),
                }
            )

    return {
        "pin_changes": pin_changes,
        "clock_changes": clock_changes,
        "peripheral_changes": periph_changes,
        "dma_changes": dma_changes,
        "warnings": warnings,
    }


def diff_uvprojx(before: dict, after: dict, after_ioc: dict | None = None) -> dict:
    """Compute semantic diff between two parsed Keil .uvprojx files."""
    b_targets = {t["target_name"]: t for t in before.get("targets", [])}
    a_targets = {t["target_name"]: t for t in after.get("targets", [])}

    target_diffs: list[dict] = []
    warnings: list[dict] = []

    for tname in sorted(set(b_targets) | set(a_targets)):
        bt = b_targets.get(tname, {})
        at = a_targets.get(tname, {})
        b_files = set(bt.get("files", []))
        a_files = set(at.get("files", []))
        removed_files = sorted(b_files - a_files)
        added_files = sorted(a_files - b_files)

        b_defs = set(bt.get("defines", []))
        a_defs = set(at.get("defines", []))
        removed_defines = sorted(b_defs - a_defs)
        added_defines = sorted(a_defs - b_defs)

        b_inc = set(bt.get("include_paths", []))
        a_inc = set(at.get("include_paths", []))
        removed_includes = sorted(b_inc - a_inc)
        added_includes = sorted(a_inc - b_inc)

        if removed_files:
            warnings.append(
                {
                    "severity": "HIGH",
                    "category": "KEIL_REMOVED_FILES",
                    "message": (
                        f"Target '{tname}' lost {len(removed_files)} source file(s) after update: "
                        + ", ".join(removed_files)
                    ),
                }
            )

        if after_ioc is not None:
            ioc_hse = after_ioc.get("clocks", {}).get("hse_hz")
            def_map = _extract_define_map(at.get("defines", []))
            keil_hse_raw = def_map.get("HSE_VALUE")
            keil_hse = _parse_int_loose(keil_hse_raw)
            if isinstance(ioc_hse, (int, float)) and keil_hse is not None and int(ioc_hse) != keil_hse:
                warnings.append(
                    {
                        "severity": "CRITICAL",
                        "category": "HSE_VALUE_MISMATCH",
                        "message": (
                            f"Clock mismatch between .ioc (HSE_VALUE={int(ioc_hse)} Hz) and Keil target "
                            f"'{tname}' preprocessor define (HSE_VALUE={keil_hse_raw})!"
                        ),
                    }
                )

        target_diffs.append(
            {
                "target": tname,
                "optimization_before": bt.get("optimization", ""),
                "optimization_after": at.get("optimization", ""),
                "added_files": added_files,
                "removed_files": removed_files,
                "added_defines": added_defines,
                "removed_defines": removed_defines,
                "added_includes": added_includes,
                "removed_includes": removed_includes,
            }
        )

    return {"target_diffs": target_diffs, "warnings": warnings}


def format_diff_markdown(ioc_diff: dict | None = None, uvprojx_diff: dict | None = None) -> str:
    """Format semantic .ioc + .uvprojx diff into PR-ready Markdown."""
    lines: list[str] = ["## MCU Configuration Semantic Diff", ""]

    all_warnings = []
    if ioc_diff:
        all_warnings.extend(ioc_diff.get("warnings", []))
    if uvprojx_diff:
        all_warnings.extend(uvprojx_diff.get("warnings", []))

    if all_warnings:
        lines.append("### Derived Hardware Impact Warnings")
        lines.append("")
        for w in all_warnings:
            lines.append(f"- **[{w['severity']}] {w['category']}**: {w['message']}")
        lines.append("")

    if ioc_diff:
        pins = ioc_diff.get("pin_changes", [])
        if pins:
            lines.append("### Pinout Changes")
            lines.append("| Pin | Before | After | Label (Before -> After) |")
            lines.append("| :--- | :--- | :--- | :--- |")
            for p in pins:
                lbl = f"{p['before_label'] or '-'} -> {p['after_label'] or '-'}"
                lines.append(f"| `{p['pin']}` | `{p['before_signal']}` | `{p['after_signal']}` | {lbl} |")
            lines.append("")

        clocks = ioc_diff.get("clock_changes", [])
        if clocks:
            lines.append("### Clock Tree Changes")
            lines.append("| Clock Domain | Before | After |")
            lines.append("| :--- | :--- | :--- |")
            for c in clocks:
                lines.append(f"| `{c['domain']}` | `{c['before']}` | `{c['after']}` |")
            lines.append("")

        periphs = ioc_diff.get("peripheral_changes", [])
        if periphs:
            lines.append("### Peripheral Parameter Changes")
            lines.append("| Peripheral | Parameter | Before | After |")
            lines.append("| :--- | :--- | :--- | :--- |")
            for pr in periphs:
                lines.append(f"| `{pr['peripheral']}` | `{pr['parameter']}` | `{pr['before']}` | `{pr['after']}` |")
            lines.append("")

    if uvprojx_diff:
        for td in uvprojx_diff.get("target_diffs", []):
            lines.append(f"### Keil Target `{td['target']}` Changes")
            if td["removed_files"]:
                lines.append("- **Removed Files**: " + ", ".join(f"`{f}`" for f in td["removed_files"]))
            if td["added_files"]:
                lines.append("- **Added Files**: " + ", ".join(f"`{f}`" for f in td["added_files"]))
            if td["removed_defines"]:
                lines.append("- **Removed Defines**: " + ", ".join(f"`{d}`" for d in td["removed_defines"]))
            if td["added_defines"]:
                lines.append("- **Added Defines**: " + ", ".join(f"`{d}`" for d in td["added_defines"]))
            if td["optimization_before"] != td["optimization_after"]:
                lines.append(
                    f"- **Optimization**: `{td['optimization_before']}` -> `{td['optimization_after']}`"
                )
            lines.append("")

    return "\n".join(lines).strip() + "\n"
