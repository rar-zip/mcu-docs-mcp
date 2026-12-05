"""Semantic .ioc and .uvprojx diff engine with derived clock/bitrate/Keil-regression impact warnings."""

from __future__ import annotations

import re

from .calculators import calc_uart_baud, eval_can_bittiming
from .i18n import resolve_lang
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


def _safe_dict(container: dict, key: str) -> dict:
    val = container.get(key)
    return val if isinstance(val, dict) else {}


def diff_ioc(before: dict, after: dict, lang: str | None = None) -> dict:
    """Compute semantic diff between two parsed .ioc structures."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError("diff_ioc requires both 'before' and 'after' to be parsed .ioc dicts.")
    eff_lang = resolve_lang(lang)
    pin_changes: list[dict] = []
    b_pins = _safe_dict(before, "pins")
    a_pins = _safe_dict(after, "pins")
    for pin in sorted(set(b_pins) | set(a_pins)):
        bp = b_pins.get(pin) if isinstance(b_pins.get(pin), dict) else {}
        ap = a_pins.get(pin) if isinstance(a_pins.get(pin), dict) else {}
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
    b_clk = _safe_dict(before, "clocks")
    a_clk = _safe_dict(after, "clocks")
    for key in sorted(set(b_clk) | set(a_clk)):
        if key.endswith("_hz"):
            continue
        bv = b_clk.get(key)
        av = a_clk.get(key)
        if bv != av:
            clock_changes.append({"domain": key, "before": bv, "after": av})

    periph_changes: list[dict] = []
    b_per = _safe_dict(before, "peripherals")
    a_per = _safe_dict(after, "peripherals")
    for periph in sorted(set(b_per) | set(a_per)):
        bp = b_per.get(periph) if isinstance(b_per.get(periph), dict) else {}
        ap = a_per.get(periph) if isinstance(a_per.get(periph), dict) else {}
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
    b_dma = _safe_dict(before, "dma")
    a_dma = _safe_dict(after, "dma")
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
                msg = (
                    f"APB1 时钟从 {b_apb1:g} MHz 变为 {a_apb1:g} MHz 但未重调 CAN1 参数："
                    f"实际波特率已从 {old_can['bitrate_kbps']} kbps 漂移至 {new_can['bitrate_kbps']} kbps"
                    f"（采样点 {new_can['sample_point_pct']}%）。"
                    if eff_lang == "zh"
                    else f"APB1 clock shifted {b_apb1:g} MHz -> {a_apb1:g} MHz without re-tuning CAN1: "
                    f"actual CAN bitrate drifted from {old_can['bitrate_kbps']} kbps to "
                    f"{new_can['bitrate_kbps']} kbps (SP {new_can['sample_point_pct']}%)."
                )
                warnings.append(
                    {
                        "severity": "CRITICAL",
                        "category": "CAN_BITRATE_DRIFT",
                        "message": msg,
                    }
                )

    # 1b. FDCAN nominal bitrate drift check (STM32G4 / H7 / U5)
    for fd_name in ("FDCAN1", "FDCAN2"):
        b_fd = b_per.get(fd_name, {})
        a_fd = a_per.get(fd_name, {})
        b_fd_clk = b_clk.get("fdcan_mhz") or b_apb1
        a_fd_clk = a_clk.get("fdcan_mhz") or a_apb1
        if a_fd and isinstance(a_fd_clk, (int, float)) and isinstance(b_fd_clk, (int, float)):
            b_brp = _parse_int_loose(b_fd.get("NominalPrescaler"))
            b_ts1 = _parse_int_loose(b_fd.get("NominalTimeSeg1"))
            b_ts2 = _parse_int_loose(b_fd.get("NominalTimeSeg2"))
            a_brp = _parse_int_loose(a_fd.get("NominalPrescaler"))
            a_ts1 = _parse_int_loose(a_fd.get("NominalTimeSeg1"))
            a_ts2 = _parse_int_loose(a_fd.get("NominalTimeSeg2"))
            if all(x is not None for x in (b_brp, b_ts1, b_ts2, a_brp, a_ts1, a_ts2)):
                old_fd = eval_can_bittiming(float(b_fd_clk), int(b_brp), int(b_ts1), int(b_ts2), is_fdcan=True)
                new_fd = eval_can_bittiming(float(a_fd_clk), int(a_brp), int(a_ts1), int(a_ts2), is_fdcan=True)
                if abs(old_fd["bitrate_kbps"] - new_fd["bitrate_kbps"]) > 0.5:
                    msg = (
                        f"{fd_name} 时钟从 {b_fd_clk:g} MHz 变为 {a_fd_clk:g} MHz，仲裁段波特率已从 "
                        f"{old_fd['bitrate_kbps']} kbps 漂移至 {new_fd['bitrate_kbps']} kbps。"
                        if eff_lang == "zh"
                        else f"{fd_name} clock shifted {b_fd_clk:g} MHz -> {a_fd_clk:g} MHz: nominal bitrate drifted "
                        f"from {old_fd['bitrate_kbps']} kbps to {new_fd['bitrate_kbps']} kbps."
                    )
                    warnings.append({"severity": "CRITICAL", "category": "FDCAN_BITRATE_DRIFT", "message": msg})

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
                msg = (
                    f"{p_name} 目标波特率 {baud} bps 在 {pclk_key.upper()}={a_pclk:g} MHz 下误差达 "
                    f"{res['error_percent']:+.3f}%（BRR={res['brr_hex']}）。"
                    if eff_lang == "zh"
                    else f"{p_name} @ {baud} bps on {pclk_key.upper()}={a_pclk:g} MHz has "
                    f"{res['error_percent']:+.3f}% error (BRR={res['brr_hex']})."
                )
                warnings.append(
                    {
                        "severity": res["status"],
                        "category": "UART_BAUD_ERROR",
                        "message": msg,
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
            msg = (
                f"{tim_name} 启用了互补输出（CHx + CHxN）但 DeadTime=0！"
                f"存在半桥直通炸管风险，请立即配置 {tim_name}_BDTR.DTG[7:0]。"
                if eff_lang == "zh"
                else f"{tim_name} uses complementary outputs (CHx + CHxN) with DeadTime=0! "
                f"Risk of half-bridge shoot-through; configure {tim_name}_BDTR.DTG[7:0]."
            )
            warnings.append(
                {
                    "severity": "CRITICAL",
                    "category": "COMPLEMENTARY_SHOOT_THROUGH",
                    "message": msg,
                }
            )

    return {
        "pin_changes": pin_changes,
        "clock_changes": clock_changes,
        "peripheral_changes": periph_changes,
        "dma_changes": dma_changes,
        "warnings": warnings,
    }


def diff_uvprojx(before: dict, after: dict, after_ioc: dict | None = None, lang: str | None = None) -> dict:
    """Compute semantic diff between two parsed Keil .uvprojx files."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError("diff_uvprojx requires both 'before' and 'after' to be parsed .uvprojx dicts.")
    if after_ioc is not None and not isinstance(after_ioc, dict):
        raise ValueError("diff_uvprojx 'after_ioc' must be a parsed .ioc dict or None.")
    eff_lang = resolve_lang(lang)
    raw_bt = before.get("targets")
    raw_at = after.get("targets")
    b_targets = {str(t.get("target_name", "")): t for t in (raw_bt if isinstance(raw_bt, list) else []) if isinstance(t, dict)}
    a_targets = {str(t.get("target_name", "")): t for t in (raw_at if isinstance(raw_at, list) else []) if isinstance(t, dict)}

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
            msg = (
                f"Keil 目标 '{tname}' 在更新后丢失了 {len(removed_files)} 个源文件：" + ", ".join(removed_files)
                if eff_lang == "zh"
                else f"Target '{tname}' lost {len(removed_files)} source file(s) after update: " + ", ".join(removed_files)
            )
            warnings.append(
                {
                    "severity": "HIGH",
                    "category": "KEIL_REMOVED_FILES",
                    "message": msg,
                }
            )

        if after_ioc is not None:
            ioc_hse = after_ioc.get("clocks", {}).get("hse_hz")
            def_map = _extract_define_map(at.get("defines", []))
            keil_hse_raw = def_map.get("HSE_VALUE")
            keil_hse = _parse_int_loose(keil_hse_raw)
            if isinstance(ioc_hse, (int, float)) and keil_hse is not None and int(ioc_hse) != keil_hse:
                msg = (
                    f"外部晶振宏定义冲突：.ioc 中为 HSE_VALUE={int(ioc_hse)} Hz，但 Keil 目标 '{tname}' "
                    f"预处理宏仍为 HSE_VALUE={keil_hse_raw}！"
                    if eff_lang == "zh"
                    else f"Clock mismatch between .ioc (HSE_VALUE={int(ioc_hse)} Hz) and Keil target "
                    f"'{tname}' preprocessor define (HSE_VALUE={keil_hse_raw})!"
                )
                warnings.append(
                    {
                        "severity": "CRITICAL",
                        "category": "HSE_VALUE_MISMATCH",
                        "message": msg,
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


def format_diff_markdown(ioc_diff: dict | None = None, uvprojx_diff: dict | None = None, lang: str | None = None) -> str:
    """Format semantic .ioc + .uvprojx diff into PR-ready Markdown."""
    zh = resolve_lang(lang) == "zh"
    lines: list[str] = ["## MCU 硬件配置语义对比报告" if zh else "## MCU Configuration Semantic Diff", ""]

    all_warnings = []
    if ioc_diff:
        all_warnings.extend(ioc_diff.get("warnings", []))
    if uvprojx_diff:
        all_warnings.extend(uvprojx_diff.get("warnings", []))

    if all_warnings:
        lines.append("### 衍生硬件影响预警" if zh else "### Derived Hardware Impact Warnings")
        lines.append("")
        for w in all_warnings:
            lines.append(f"- **[{w['severity']}] {w['category']}**: {w['message']}")
        lines.append("")

    if ioc_diff:
        pins = ioc_diff.get("pin_changes", [])
        if pins:
            lines.append("### 引脚分配变更" if zh else "### Pinout Changes")
            lines.append("| 引脚 | 变更前 | 变更后 | 标签 (前 -> 后) |" if zh else "| Pin | Before | After | Label (Before -> After) |")
            lines.append("| :--- | :--- | :--- | :--- |")
            for p in pins:
                lbl = f"{p['before_label'] or '-'} -> {p['after_label'] or '-'}"
                lines.append(f"| `{p['pin']}` | `{p['before_signal']}` | `{p['after_signal']}` | {lbl} |")
            lines.append("")

        clocks = ioc_diff.get("clock_changes", [])
        if clocks:
            lines.append("### 时钟树变更" if zh else "### Clock Tree Changes")
            lines.append("| 时钟域 | 变更前 | 变更后 |" if zh else "| Clock Domain | Before | After |")
            lines.append("| :--- | :--- | :--- |")
            for c in clocks:
                lines.append(f"| `{c['domain']}` | `{c['before']}` | `{c['after']}` |")
            lines.append("")

        periphs = ioc_diff.get("peripheral_changes", [])
        if periphs:
            lines.append("### 外设参数变更" if zh else "### Peripheral Parameter Changes")
            lines.append("| 外设 | 参数 | 变更前 | 变更后 |" if zh else "| Peripheral | Parameter | Before | After |")
            lines.append("| :--- | :--- | :--- | :--- |")
            for pr in periphs:
                lines.append(f"| `{pr['peripheral']}` | `{pr['parameter']}` | `{pr['before']}` | `{pr['after']}` |")
            lines.append("")

    if uvprojx_diff:
        for td in uvprojx_diff.get("target_diffs", []):
            lines.append(f"### Keil 目标工程 `{td['target']}` 变更" if zh else f"### Keil Target `{td['target']}` Changes")
            if td["removed_files"]:
                lbl = "丢失的源文件" if zh else "Removed Files"
                lines.append(f"- **{lbl}**: " + ", ".join(f"`{f}`" for f in td["removed_files"]))
            if td["added_files"]:
                lbl = "新增的源文件" if zh else "Added Files"
                lines.append(f"- **{lbl}**: " + ", ".join(f"`{f}`" for f in td["added_files"]))
            if td["removed_defines"]:
                lbl = "移除的预处理宏" if zh else "Removed Defines"
                lines.append(f"- **{lbl}**: " + ", ".join(f"`{d}`" for d in td["removed_defines"]))
            if td["added_defines"]:
                lbl = "新增的预处理宏" if zh else "Added Defines"
                lines.append(f"- **{lbl}**: " + ", ".join(f"`{d}`" for d in td["added_defines"]))
            if td["optimization_before"] != td["optimization_after"]:
                lbl = "编译优化等级" if zh else "Optimization"
                lines.append(
                    f"- **{lbl}**: `{td['optimization_before']}` -> `{td['optimization_after']}`"
                )
            lines.append("")

    return "\n".join(lines).strip() + "\n"
