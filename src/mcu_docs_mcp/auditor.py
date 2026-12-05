"""Cross-project MCU hardware auditor combining .ioc, .uvprojx, SVD, Pin XML, and PDF Errata."""

from __future__ import annotations

from pathlib import Path
import re

from .calculators import calc_tim_deadtime, calc_uart_baud, eval_can_bittiming
from .i18n import resolve_lang
from .ioc_parser import parse_ioc_file
from .pdf_index import ManualIndex
from .pin_af import PinDatabase
from .silicon_profiles import resolve_silicon_profile
from .svd_index import SvdDatabase
from .uvprojx_parser import parse_uvprojx_file


def _parse_int_loose(val: str | None) -> int | None:
    if not val:
        return None
    m_tq = re.search(r"(\d+)\s*TQ\b", str(val), re.IGNORECASE)
    if m_tq:
        return int(m_tq.group(1))
    nums = re.findall(r"(\d+)", str(val))
    return int(nums[-1]) if nums else None


def _parse_ckd_div(val: str | None) -> int:
    if not val:
        return 1
    s = str(val).upper()
    if "DIV4" in s:
        return 4
    if "DIV2" in s:
        return 2
    return 1


def _search_preferred_manual(manual_index: ManualIndex, query_en: str, query_zh: str, zh: bool) -> list:
    """Search manuals preferring Chinese-titled manuals when zh=True without hardcoding a demo doc_id."""
    if zh:
        for d in manual_index.list_document_summaries():
            if "ZH" in d["doc_id"].upper() or re.search(r"[\u4e00-\u9fff]", d["title"]):
                hits = manual_index.search(query_zh, doc_id=d["doc_id"], limit=1)
                if hits:
                    return hits
        hits = manual_index.search(query_zh, limit=1)
        if hits:
            return hits
    return manual_index.search(query_en, limit=1)


def audit_project(
    ioc_path: str | Path,
    uvprojx_path: str | Path | None = None,
    svd_db: SvdDatabase | None = None,
    pin_db: PinDatabase | None = None,
    manual_index: ManualIndex | None = None,
    lang: str | None = None,
) -> dict:
    """Audit an STM32 project across CubeMX .ioc, Keil .uvprojx, SVD, Pin XML, and Errata manuals."""
    zh = resolve_lang(lang) == "zh"
    ioc = parse_ioc_file(ioc_path)
    findings: list[dict] = []

    uv = None
    if uvprojx_path:
        try:
            uv = parse_uvprojx_file(uvprojx_path)
        except Exception as err:
            findings.append(
                {
                    "severity": "CRITICAL",
                    "code": "UVPROJX_PARSE_ERROR",
                    "title": (
                        f"Keil 工程文件解析失败: {Path(uvprojx_path).name}"
                        if zh
                        else f"Failed to parse Keil project: {Path(uvprojx_path).name}"
                    ),
                    "detail": (
                        f"无法解析 .uvprojx XML（请核查文件是否损坏或存在 Git 合并冲突标记）: {err}"
                        if zh
                        else f"Could not parse .uvprojx XML (check file integrity or Git merge conflict markers): {err}"
                    ),
                    "citation": None,
                }
            )

    clocks = ioc.get("clocks", {})
    pins = ioc.get("pins", {})
    periphs = ioc.get("peripherals", {})
    dma = ioc.get("dma", {})
    ioc_diagnostics = ioc.get("diagnostics", [])
    mcu_name = ioc.get("mcu", {}).get("user_name") or ioc.get("mcu", {}).get("name")
    profile = resolve_silicon_profile(mcu_name)

    # 0. Surface structured parser diagnostics & path-traversal alerts (BUG-05 / BUG-12 / BUG-13)
    for diag in ioc_diagnostics:
        d_code = str(diag.get("code", "IOC_DIAGNOSTIC"))
        d_sev = str(diag.get("severity", "INFO"))
        if d_sev not in {"CRITICAL", "HIGH", "WARN", "INFO"}:
            d_sev = "WARN"
        if d_code == "IOC_INVALID_CLOCK_VALUE":
            key_name = diag.get("key", "RCC")
            raw_v = diag.get("raw", "")
            findings.append(
                {
                    "severity": "WARN",
                    "code": d_code,
                    "title": (
                        f"无效时钟配置已拒绝: {key_name}={raw_v!r}"
                        if zh
                        else f"Invalid clock value rejected: {key_name}={raw_v!r}"
                    ),
                    "detail": (
                        f"无法将该时钟值作为正频率参与超频校验（原因：{diag.get('reason')}），请核对 CubeMX .ioc 中的 {key_name}。"
                        if zh
                        else diag.get("detail", f"Clock value {key_name}={raw_v!r} is invalid ({diag.get('reason')}).")
                    ),
                    "citation": None,
                }
            )
        elif d_code == "IOC_INCOMPLETE_CONFIG":
            findings.append(
                {
                    "severity": "WARN",
                    "code": d_code,
                    "title": (
                        "输入不足：.ioc 缺少有效时钟与外设配置，无法完成完整硬件核查"
                        if zh
                        else "Incomplete .ioc input: no valid RCC clocks or peripherals found"
                    ),
                    "detail": (
                        "当前 .ioc 未包含可校验的 RCC 时钟树或外设参数（切勿将 0 条硬件告警误解为审计通过），请提供完整的 CubeMX .ioc 文件。"
                        if zh
                        else diag.get("detail", "No RCC clocks or peripherals present in .ioc; hardware safety could not be verified.")
                    ),
                    "citation": None,
                }
            )
        elif d_code == "IOC_CLOCK_NORMALIZED":
            findings.append(
                {
                    "severity": "INFO",
                    "code": d_code,
                    "title": (
                        f"非标准时钟格式已自动归一化: {diag.get('key')}={diag.get('raw')!r} -> {diag.get('normalized_hz'):g} Hz"
                        if zh
                        else f"Normalized non-canonical clock format: {diag.get('key')}={diag.get('raw')!r} -> {diag.get('normalized_hz'):g} Hz"
                    ),
                    "detail": (
                        "已按标准频率单位/千分位换算后继续执行超频审计，建议在 .ioc 中保持纯数字 Hz 格式。"
                        if zh
                        else diag.get("detail", "Clock frequency normalized to Hz for silicon limit auditing.")
                    ),
                    "citation": None,
                }
            )

    if uv and uv.get("unsafe_paths"):
        unsafe_list = ", ".join(uv["unsafe_paths"][:5])
        findings.append(
            {
                "severity": "HIGH",
                "code": "UV_UNSAFE_PATH_TRAVERSAL",
                "title": (
                    f"Keil 工程包含疑似越界路径引用（{len(uv['unsafe_paths'])} 项）"
                    if zh
                    else f"Keil project references {len(uv['unsafe_paths'])} unsafe/traversal path(s)"
                ),
                "detail": (
                    f"已拦截越界路径，拒绝越出工程目录读取：{unsafe_list}"
                    if zh
                    else f"Blocked path traversal reference(s) outside project tree: {unsafe_list}"
                ),
                "citation": None,
            }
        )

    # 1. Clock domain limit checks (family-aware silicon limits)
    sysclk = clocks.get("sysclk_mhz")
    apb1 = clocks.get("apb1_mhz")
    apb2 = clocks.get("apb2_mhz")
    if isinstance(sysclk, (int, float)) and sysclk > profile.max_sysclk_mhz:
        findings.append(
            {
                "severity": "CRITICAL",
                "code": "SYSCLK_OVERCLOCK",
                "title": (
                    f"系统主频 SYSCLK ({sysclk} MHz) 超过 {profile.series_name} 上限 {profile.max_sysclk_mhz:g} MHz"
                    if zh
                    else f"SYSCLK ({sysclk} MHz) exceeds {profile.max_sysclk_mhz:g} MHz {profile.series_name} max"
                ),
                "detail": (
                    f"请调低 PLLN 或调整 PLLP 分频，使 SYSCLK <= {profile.max_sysclk_mhz:g} MHz。"
                    if zh
                    else f"Reduce PLLN or adjust PLLP to keep SYSCLK <= {profile.max_sysclk_mhz:g} MHz."
                ),
                "citation": None,
            }
        )
    if isinstance(apb1, (int, float)) and apb1 > profile.max_apb1_mhz:
        findings.append(
            {
                "severity": "CRITICAL",
                "code": "APB1_OVERCLOCK",
                "title": (
                    f"APB1 总线频率 ({apb1} MHz) 超过 {profile.series_name} 上限 {profile.max_apb1_mhz:g} MHz"
                    if zh
                    else f"APB1 ({apb1} MHz) exceeds {profile.max_apb1_mhz:g} MHz {profile.series_name} limit"
                ),
                "detail": (
                    f"请增大 RCC.APB1CLKDivider 分频系数，确保 PCLK1 <= {profile.max_apb1_mhz:g} MHz。"
                    if zh
                    else f"Increase RCC.APB1CLKDivider so PCLK1 <= {profile.max_apb1_mhz:g} MHz."
                ),
                "citation": None,
            }
        )
    if isinstance(apb2, (int, float)) and apb2 > profile.max_apb2_mhz:
        findings.append(
            {
                "severity": "CRITICAL",
                "code": "APB2_OVERCLOCK",
                "title": (
                    f"APB2 总线频率 ({apb2} MHz) 超过 {profile.series_name} 上限 {profile.max_apb2_mhz:g} MHz"
                    if zh
                    else f"APB2 ({apb2} MHz) exceeds {profile.max_apb2_mhz:g} MHz {profile.series_name} limit"
                ),
                "detail": (
                    f"请增大 RCC.APB2CLKDivider 分频系数，确保 PCLK2 <= {profile.max_apb2_mhz:g} MHz。"
                    if zh
                    else f"Increase RCC.APB2CLKDivider so PCLK2 <= {profile.max_apb2_mhz:g} MHz."
                ),
                "citation": None,
            }
        )

    # 2. .ioc HSE_VALUE vs Keil .uvprojx preprocessor define HSE_VALUE check
    if uv is not None and isinstance(clocks.get("hse_hz"), (int, float)):
        ioc_hse = int(clocks["hse_hz"])
        for tgt in uv.get("targets", []):
            for d in tgt.get("defines", []):
                if d.startswith("HSE_VALUE="):
                    keil_hse = _parse_int_loose(d.split("=", 1)[1])
                    if keil_hse is not None and keil_hse != ioc_hse:
                        findings.append(
                            {
                                "severity": "CRITICAL",
                                "code": "HSE_VALUE_MISMATCH",
                                "title": (
                                    f"晶振宏定义 HSE_VALUE 不一致（.ioc={ioc_hse} Hz vs Keil '{tgt['target_name']}' {d}）"
                                    if zh
                                    else f"HSE_VALUE mismatch (.ioc={ioc_hse} Hz vs Keil '{tgt['target_name']}' {d})"
                                ),
                                "detail": (
                                    "HAL 库的串口/CAN/SysTick 时基宏依赖 Keil 中的 HSE_VALUE 宏，但 CubeMX PLL 分频按 .ioc 的晶振频率生成，会导致所有外设时序整体错频！"
                                    if zh
                                    else "HAL UART/CAN/SysTick timing macros use Keil's HSE_VALUE define, while CubeMX PLL dividers assume .ioc HSE_VALUE. All peripherals will run at the wrong frequency!"
                                ),
                                "citation": None,
                            }
                        )

    # 3. Pin alternate-function & duplicate signal checks
    signal_owners: dict[str, list[str]] = {}
    for pin_name, p_info in pins.items():
        sig = p_info.get("signal", "")
        if not sig:
            continue
        if not sig.startswith(("GPIO_", "RCC_", "SYS_")):
            signal_owners.setdefault(sig, []).append(pin_name)
        if pin_db is not None:
            ok, _ = pin_db.supports_signal(pin_name, sig)
            if not ok:
                findings.append(
                    {
                        "severity": "CRITICAL",
                        "code": "INVALID_PIN_AF",
                        "title": (
                            f"引脚 {pin_name} 不支持外设信号 {sig}"
                            if zh
                            else f"Pin {pin_name} does not support signal {sig}"
                        ),
                        "detail": (
                            f"已对照 {pin_db.mcu_name} 官方引脚数据库校验。"
                            if zh
                            else f"Verified against {pin_db.mcu_name} pin database."
                        ),
                        "citation": None,
                    }
                )
    for sig, owner_pins in signal_owners.items():
        if len(owner_pins) > 1:
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "DUPLICATE_SIGNAL_PIN",
                    "title": (
                        f"信号 {sig} 被重复分配到多个引脚: {', '.join(owner_pins)}"
                        if zh
                        else f"Signal {sig} assigned to multiple pins: {', '.join(owner_pins)}"
                    ),
                    "detail": (
                        "同一外设通道映射到多个物理引脚可能引发输入竞争冲突。"
                        if zh
                        else "Multiple pins mapped to the same peripheral channel can cause input contention."
                    ),
                    "citation": None,
                }
            )

    # 4. TIM1/TIM8 complementary output DeadTime=0 shoot-through check + SVD + Manual citation
    for tim_name in ("TIM1", "TIM8"):
        if tim_name not in periphs:
            continue
        has_ch = any(p.get("signal", "").startswith(f"{tim_name}_CH") and not p.get("signal", "").endswith("N") for p in pins.values())
        has_chn = any(p.get("signal", "").startswith(f"{tim_name}_CH") and p.get("signal", "").endswith("N") for p in pins.values())
        dead_time = _parse_int_loose(periphs[tim_name].get("DeadTime"))
        if has_ch and has_chn and (dead_time is None or dead_time == 0):
            tim_clk = float(clocks.get("apb2_tim_mhz") or clocks.get("sysclk_mhz") or 168.0)
            ckd_div = _parse_ckd_div(periphs[tim_name].get("ClockDivision"))
            suggested = calc_tim_deadtime(tim_clk, 200.0, ckd_div=ckd_div)
            reg_info = ""
            if svd_db is not None:
                regs = svd_db.lookup_register(f"{tim_name}_BDTR")
                if regs:
                    reg_info = (
                        f" 寄存器 {regs[0]['full_name']} @ {regs[0]['absolute_address']}。"
                        if zh
                        else f" Register {regs[0]['full_name']} @ {regs[0]['absolute_address']}."
                    )
            citation = None
            if manual_index is not None:
                hits = _search_preferred_manual(manual_index, "TIMx_BDTR DTG dead-time", "TIMx_BDTR DTG 死区", zh)
                if hits:
                    citation = hits[0].to_dict()
            findings.append(
                {
                    "severity": "CRITICAL",
                    "code": "TIM_SHOOT_THROUGH_ZERO_DEADTIME",
                    "title": (
                        f"{tim_name} 启用了互补 PWM 输出但 DeadTime=0（炸管风险）"
                        if zh
                        else f"{tim_name} complementary PWM outputs active with DeadTime=0"
                    ),
                    "detail": (
                        f"存在半桥上下管直通炸管风险。{reg_info}"
                        f"在 {tim_clk:g} MHz (CKD=/{ckd_div}) 下若需 200 ns 死区，应配置 DTG={suggested['dtg_hex']}（实际 {suggested['actual_ns']} ns）。"
                        if zh
                        else f"Half-bridge shoot-through risk.{reg_info} "
                        f"For 200 ns at {tim_clk:g} MHz (CKD=/{ckd_div}), set DTG={suggested['dtg_hex']} ({suggested['actual_ns']} ns)."
                    ),
                    "citation": citation,
                }
            )

    # 5. bxCAN (CAN1/CAN2/CAN3) bit timing, SJW<=TS2 & sample point audit
    for can_name in ("CAN1", "CAN2", "CAN3"):
        if can_name in periphs and isinstance(apb1, (int, float)):
            can_cfg = periphs[can_name]
            brp = _parse_int_loose(can_cfg.get("Prescaler"))
            ts1 = _parse_int_loose(can_cfg.get("BS1"))
            ts2 = _parse_int_loose(can_cfg.get("BS2"))
            sjw = _parse_int_loose(can_cfg.get("SJW") or can_cfg.get("SyncJumpWidth")) or 1
            if brp and ts1 and ts2:
                if sjw > ts2:
                    findings.append(
                        {
                            "severity": "CRITICAL",
                            "code": "CAN_SJW_EXCEEDS_TS2",
                            "title": (
                                f"{can_name} 同步跳转宽度 SJW ({sjw}) 大于时间段 TS2 ({ts2})，违反 ISO 11898 规范"
                                if zh
                                else f"{can_name} SJW ({sjw}) exceeds TS2 ({ts2}), violating ISO 11898"
                            ),
                            "detail": (
                                f"请保证 {can_name} 的 SJW <= TS2，否则高速总线重同步阶段易出现位错误与 Bus-Off。"
                                if zh
                                else f"Ensure {can_name} SJW <= TS2 to prevent resynchronization bit errors and Bus-Off."
                            ),
                            "citation": None,
                        }
                    )
                can_eval = eval_can_bittiming(float(apb1), brp, ts1, ts2, sjw=min(sjw, ts2))
                expected_kbps = _parse_int_loose(can_cfg.get("TargetBitrateKbps")) or 500
                if abs(can_eval["bitrate_kbps"] - expected_kbps) > 2.0:
                    citation = None
                    if manual_index is not None:
                        hits = manual_index.search("CAN1 bxCAN APB1 prescaler", limit=1)
                        if hits:
                            citation = hits[0].to_dict()
                    findings.append(
                        {
                            "severity": "HIGH",
                            "code": "CAN_BITRATE_DRIFT",
                            "title": (
                                f"{can_name} 实际波特率为 {can_eval['bitrate_kbps']} kbps（在 APB1={apb1:g} MHz 下偏离目标 ~{expected_kbps} kbps）"
                                if zh
                                else f"{can_name} actual bitrate is {can_eval['bitrate_kbps']} kbps (expected ~{expected_kbps} kbps at APB1={apb1:g} MHz)"
                            ),
                            "detail": (
                                f"当前 BRP={brp}, TS1={ts1}, TS2={ts2} 对应波特率 {can_eval['bitrate_kbps']} kbps，采样点 {can_eval['sample_point_pct']}%。"
                                if zh
                                else f"Current BRP={brp}, TS1={ts1}, TS2={ts2} gives {can_eval['bitrate_kbps']} kbps and sample point {can_eval['sample_point_pct']}%."
                            ),
                            "citation": citation,
                        }
                    )

    # 5b. FDCAN1/FDCAN2/FDCAN3 nominal bit timing & SJW audit (STM32G4 / H7 / U5)
    for fd_name in ("FDCAN1", "FDCAN2", "FDCAN3"):
        if fd_name in periphs:
            fd_cfg = periphs[fd_name]
            fd_clk = clocks.get("fdcan_mhz") or clocks.get("apb1_mhz")
            brp = _parse_int_loose(fd_cfg.get("NominalPrescaler"))
            ts1 = _parse_int_loose(fd_cfg.get("NominalTimeSeg1"))
            ts2 = _parse_int_loose(fd_cfg.get("NominalTimeSeg2"))
            sjw = _parse_int_loose(fd_cfg.get("NominalSyncJumpWidth")) or 1
            if isinstance(fd_clk, (int, float)) and fd_clk > 0 and brp and ts1 and ts2:
                if sjw > ts2:
                    findings.append(
                        {
                            "severity": "CRITICAL",
                            "code": "FDCAN_SJW_EXCEEDS_TS2",
                            "title": (
                                f"{fd_name} NominalSyncJumpWidth ({sjw}) > NominalTimeSeg2 ({ts2})"
                                if zh
                                else f"{fd_name} NominalSyncJumpWidth ({sjw}) exceeds NominalTimeSeg2 ({ts2})"
                            ),
                            "detail": (
                                "ISO 11898 要求仲裁段 SJW 必须 <= TimeSeg2。"
                                if zh
                                else "ISO 11898 requires nominal SJW <= TimeSeg2."
                            ),
                            "citation": None,
                        }
                    )
                fd_eval = eval_can_bittiming(float(fd_clk), brp, ts1, ts2, sjw=min(sjw, ts2), is_fdcan=True)
                expected_kbps = _parse_int_loose(fd_cfg.get("TargetBitrateKbps")) or 500
                if abs(fd_eval["bitrate_kbps"] - expected_kbps) > 2.0:
                    findings.append(
                        {
                            "severity": "HIGH",
                            "code": "FDCAN_BITRATE_DRIFT",
                            "title": (
                                f"{fd_name} 仲裁段实际波特率为 {fd_eval['bitrate_kbps']} kbps（时钟 {fd_clk:g} MHz，偏离目标 ~{expected_kbps} kbps）"
                                if zh
                                else f"{fd_name} nominal bitrate is {fd_eval['bitrate_kbps']} kbps (expected ~{expected_kbps} kbps at {fd_clk:g} MHz)"
                            ),
                            "detail": (
                                f"当前 NominalPrescaler={brp}, TimeSeg1={ts1}, TimeSeg2={ts2} -> {fd_eval['bitrate_kbps']} kbps（采样点 {fd_eval['sample_point_pct']}%）。"
                                if zh
                                else f"Current NominalPrescaler={brp}, TimeSeg1={ts1}, TimeSeg2={ts2} gives {fd_eval['bitrate_kbps']} kbps (SP {fd_eval['sample_point_pct']}%)."
                            ),
                            "citation": None,
                        }
                    )

            # Audit FDCAN Data Phase (high-speed bitrate, SJW <= TS2, sample point & TDC)
            d_brp = _parse_int_loose(fd_cfg.get("DataPrescaler"))
            d_ts1 = _parse_int_loose(fd_cfg.get("DataTimeSeg1"))
            d_ts2 = _parse_int_loose(fd_cfg.get("DataTimeSeg2"))
            d_sjw = _parse_int_loose(fd_cfg.get("DataSyncJumpWidth")) or 1
            if isinstance(fd_clk, (int, float)) and fd_clk > 0 and d_brp and d_ts1 and d_ts2:
                if d_sjw > d_ts2:
                    findings.append(
                        {
                            "severity": "CRITICAL",
                            "code": "FDCAN_DATA_SJW_EXCEEDS_TS2",
                            "title": (
                                f"{fd_name} 数据段 DataSyncJumpWidth ({d_sjw}) > DataTimeSeg2 ({d_ts2})"
                                if zh
                                else f"{fd_name} DataSyncJumpWidth ({d_sjw}) exceeds DataTimeSeg2 ({d_ts2})"
                            ),
                            "detail": (
                                "ISO 11898-1 / CAN FD 要求数据段 SJW 必须 <= DataTimeSeg2。"
                                if zh
                                else "ISO 11898-1 CAN FD requires DataSyncJumpWidth <= DataTimeSeg2."
                            ),
                            "citation": None,
                        }
                    )
                d_eval = eval_can_bittiming(float(fd_clk), d_brp, d_ts1, d_ts2, sjw=min(d_sjw, d_ts2), is_fdcan=True)
                expected_data_kbps = (
                    _parse_int_loose(fd_cfg.get("TargetDataBitrateKbps"))
                    or _parse_int_loose(fd_cfg.get("DataBitrateKbps"))
                    or 2000
                )
                if abs(d_eval["bitrate_kbps"] - expected_data_kbps) > 2.0:
                    findings.append(
                        {
                            "severity": "HIGH",
                            "code": "FDCAN_DATA_BITRATE_DRIFT",
                            "title": (
                                f"{fd_name} 数据段实际波特率为 {d_eval['bitrate_kbps']} kbps（时钟 {fd_clk:g} MHz，偏离目标 ~{expected_data_kbps} kbps）"
                                if zh
                                else f"{fd_name} data bitrate is {d_eval['bitrate_kbps']} kbps (expected ~{expected_data_kbps} kbps at {fd_clk:g} MHz)"
                            ),
                            "detail": (
                                f"当前 DataPrescaler={d_brp}, DataTimeSeg1={d_ts1}, DataTimeSeg2={d_ts2} -> {d_eval['bitrate_kbps']} kbps（采样点 {d_eval['sample_point_pct']}%）。"
                                if zh
                                else f"Current DataPrescaler={d_brp}, DataTimeSeg1={d_ts1}, DataTimeSeg2={d_ts2} gives {d_eval['bitrate_kbps']} kbps (SP {d_eval['sample_point_pct']}%)."
                            ),
                            "citation": None,
                        }
                    )
                if d_eval["sample_point_pct"] < 60.0 or d_eval["sample_point_pct"] > 85.0:
                    findings.append(
                        {
                            "severity": "WARN",
                            "code": "FDCAN_DATA_SAMPLE_POINT_SUBOPTIMAL",
                            "title": (
                                f"{fd_name} 数据段采样点为 {d_eval['sample_point_pct']}%（建议在 70%~80% 之间）"
                                if zh
                                else f"{fd_name} data sample point is {d_eval['sample_point_pct']}% (recommended 70%-80%)"
                            ),
                            "detail": (
                                "高速 CAN FD 数据段极易受总线反射与收发器延时影响，非典型采样点极易诱发 CRC 校验与位错误。"
                                if zh
                                else "High-speed CAN FD data phase is sensitive to loop delays; non-typical sample points cause CRC/bit errors."
                            ),
                            "citation": None,
                        }
                    )
                if d_eval["bitrate_kbps"] >= 2000.0:
                    tdc_raw = str(fd_cfg.get("TxDelayCompensation", "") or fd_cfg.get("TdcOffset", "")).lower()
                    if not tdc_raw or tdc_raw in ("0", "disable", "disabled", "false"):
                        findings.append(
                            {
                                "severity": "WARN",
                                "code": "FDCAN_TDC_RECOMMENDED",
                                "title": (
                                    f"{fd_name} 数据段波特率达 {d_eval['bitrate_kbps']} kbps（>= 2 Mbps）但未配置发送延时补偿 (TDC)"
                                    if zh
                                    else f"{fd_name} data rate {d_eval['bitrate_kbps']} kbps (>= 2 Mbps) without Transceiver Delay Compensation (TDC)"
                                ),
                                "detail": (
                                    "在 2 Mbps 及以上的高速数据段，收发器环路延时往往超过一个位时间（Bit Time），强烈建议配置 FDCAN_DBTP.TDC 发送延时补偿。"
                                    if zh
                                    else "Transceiver loop delay exceeds one bit time at >= 2 Mbps; configure DBTP.TDC and TDCO offset."
                                ),
                                "citation": None,
                            }
                        )

    # 6. USART baudrate audit
    for p_name, p_cfg in periphs.items():
        if p_name.startswith(("USART", "UART")):
            baud = _parse_int_loose(p_cfg.get("BaudRate"))
            pclk = clocks.get("apb2_mhz" if p_name in profile.apb2_uarts else "apb1_mhz")
            if baud and isinstance(pclk, (int, float)) and pclk > 0:
                u_res = calc_uart_baud(float(pclk), baud)
                if u_res["status"] != "OK":
                    if not u_res.get("is_valid_range", True):
                        title = (
                            f"{p_name} 波特率寄存器严重溢出或非法（{u_res.get('range_warning')}）"
                            if zh
                            else f"{p_name} BRR register overflow/invalid ({u_res.get('range_warning')})"
                        )
                    else:
                        title = (
                            f"{p_name} 波特率误差过高 ({u_res['error_percent']:+.3f}%)"
                            if zh
                            else f"{p_name} baudrate error {u_res['error_percent']:+.3f}%"
                        )
                    findings.append(
                        {
                            "severity": u_res["status"],
                            "code": "UART_BAUD_ERROR",
                            "title": title,
                            "detail": (
                                f"目标 {baud} bps -> 实际 {u_res['actual_baud']} bps（BRR={u_res['brr_hex']}）。"
                                if zh
                                else f"Target {baud} bps -> actual {u_res['actual_baud']} bps (BRR={u_res['brr_hex']})."
                            ),
                            "citation": None,
                        }
                    )

    # 7. Silicon Errata checks against indexed PDF manuals (family-gated to avoid false cross-family warnings!)
    if manual_index is not None:
        is_i2c_v1_family = profile.family_prefix.startswith(("STM32F1", "STM32F2", "STM32F4")) or profile.family_prefix == "STM32"
        if "I2C1" in periphs and is_i2c_v1_family:
            hits = manual_index.search("I2C1 BUSY analog noise filter SWRST", limit=1)
            if hits:
                findings.append(
                    {
                        "severity": "WARN",
                        "code": "ERRATA_I2C1_BUSY",
                        "title": (
                            "启用了 I2C1：请核查 STM32F4 勘误表 §2.1.13（BUSY 标志锁死缺陷）"
                            if zh
                            else "I2C1 active: check STM32F4 Errata §2.1.13 (BUSY flag lockup)"
                        ),
                        "detail": (
                            f"参考 {hits[0].citation}: {hits[0].text} — 建议在初始化前加入 I2C_CR1.SWRST 复位及 9 个 SCL 时钟释放流程。"
                            if zh
                            else f"Ref {hits[0].citation}: {hits[0].text} Ensure I2C_CR1 SWRST recovery routine is present in initialization."
                        ),
                        "citation": hits[0].to_dict(),
                    }
                )
        has_spi1_dma = any(d.get("request", "").startswith("SPI1") for d in dma.values())
        if "SPI1" in periphs and (has_spi1_dma or "NSS" in str(periphs["SPI1"])):
            hits = _search_preferred_manual(manual_index, "SPI TXE BSY NSS", "SPI DMA TXE BSY NSS 片选", zh)
            if hits:
                findings.append(
                    {
                        "severity": "WARN",
                        "code": "ERRATA_SPI1_NSS_CLOSE",
                        "title": (
                            "启用了 SPI1 DMA/NSS：务必在 TXE=1 且 BSY=0 后再拉高片选 NSS"
                            if zh
                            else "SPI1 DMA/NSS active: verify TXE=1 & BSY=0 closing sequence"
                        ),
                        "detail": (
                            f"参考 {hits[0].citation}: {hits[0].text}"
                            if zh
                            else f"Ref {hits[0].citation}: {hits[0].text}"
                        ),
                        "citation": hits[0].to_dict(),
                    }
                )

    severity_rank = {"CRITICAL": 0, "HIGH": 1, "WARN": 2, "INFO": 3}
    findings.sort(key=lambda f: severity_rank.get(f["severity"], 9))

    primary_citation = next((f["citation"] for f in findings if f.get("citation") is not None), None)
    return {
        "ioc_file": str(ioc_path),
        "uvprojx_file": str(uvprojx_path) if uvprojx_path else None,
        "mcu": ioc.get("mcu", {}),
        "silicon_profile": profile.to_dict(),
        "clocks": clocks,
        "finding_count": len(findings),
        "critical_count": sum(1 for f in findings if f["severity"] == "CRITICAL"),
        "findings": findings,
        "diagnostics": ioc_diagnostics,
        "primary_citation": primary_citation,
    }
