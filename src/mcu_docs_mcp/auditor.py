"""Cross-project MCU hardware auditor combining .ioc, .uvprojx, SVD, Pin XML, and PDF Errata."""

from __future__ import annotations

from pathlib import Path
import re

from .calculators import calc_tim_deadtime, calc_uart_baud, eval_can_bittiming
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


def audit_project(
    ioc_path: str | Path,
    uvprojx_path: str | Path | None = None,
    svd_db: SvdDatabase | None = None,
    pin_db: PinDatabase | None = None,
    manual_index: ManualIndex | None = None,
) -> dict:
    """Audit an STM32 project across CubeMX .ioc, Keil .uvprojx, SVD, Pin XML, and Errata manuals."""
    ioc = parse_ioc_file(ioc_path)
    uv = parse_uvprojx_file(uvprojx_path) if uvprojx_path else None

    findings: list[dict] = []
    clocks = ioc.get("clocks", {})
    pins = ioc.get("pins", {})
    periphs = ioc.get("peripherals", {})
    dma = ioc.get("dma", {})
    mcu_name = ioc.get("mcu", {}).get("user_name") or ioc.get("mcu", {}).get("name")
    profile = resolve_silicon_profile(mcu_name)

    # 1. Clock domain limit checks (family-aware silicon limits)
    sysclk = clocks.get("sysclk_mhz")
    apb1 = clocks.get("apb1_mhz")
    apb2 = clocks.get("apb2_mhz")
    if isinstance(sysclk, (int, float)) and sysclk > profile.max_sysclk_mhz:
        findings.append(
            {
                "severity": "CRITICAL",
                "code": "SYSCLK_OVERCLOCK",
                "title": f"SYSCLK ({sysclk} MHz) exceeds {profile.max_sysclk_mhz:g} MHz {profile.series_name} max",
                "detail": f"Reduce PLLN or adjust PLLP to keep SYSCLK <= {profile.max_sysclk_mhz:g} MHz.",
                "citation": None,
            }
        )
    if isinstance(apb1, (int, float)) and apb1 > profile.max_apb1_mhz:
        findings.append(
            {
                "severity": "CRITICAL",
                "code": "APB1_OVERCLOCK",
                "title": f"APB1 ({apb1} MHz) exceeds {profile.max_apb1_mhz:g} MHz {profile.series_name} limit",
                "detail": f"Increase RCC.APB1CLKDivider so PCLK1 <= {profile.max_apb1_mhz:g} MHz.",
                "citation": None,
            }
        )
    if isinstance(apb2, (int, float)) and apb2 > profile.max_apb2_mhz:
        findings.append(
            {
                "severity": "CRITICAL",
                "code": "APB2_OVERCLOCK",
                "title": f"APB2 ({apb2} MHz) exceeds {profile.max_apb2_mhz:g} MHz {profile.series_name} limit",
                "detail": f"Increase RCC.APB2CLKDivider so PCLK2 <= {profile.max_apb2_mhz:g} MHz.",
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
                                "title": f"HSE_VALUE mismatch (.ioc={ioc_hse} Hz vs Keil '{tgt['target_name']}' {d})",
                                "detail": (
                                    "HAL UART/CAN/SysTick timing macros use Keil's HSE_VALUE define, while CubeMX "
                                    "PLL dividers assume .ioc HSE_VALUE. All peripherals will run at the wrong frequency!"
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
            ok, af = pin_db.supports_signal(pin_name, sig)
            if not ok:
                findings.append(
                    {
                        "severity": "CRITICAL",
                        "code": "INVALID_PIN_AF",
                        "title": f"Pin {pin_name} does not support signal {sig}",
                        "detail": f"Verified against {pin_db.mcu_name} pin database.",
                        "citation": None,
                    }
                )
    for sig, owner_pins in signal_owners.items():
        if len(owner_pins) > 1:
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "DUPLICATE_SIGNAL_PIN",
                    "title": f"Signal {sig} assigned to multiple pins: {', '.join(owner_pins)}",
                    "detail": "Multiple pins mapped to the same peripheral channel can cause input contention.",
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
            suggested = calc_tim_deadtime(tim_clk, 200.0)
            reg_info = ""
            if svd_db is not None:
                regs = svd_db.lookup_register(f"{tim_name}_BDTR")
                if regs:
                    reg_info = f" Register {regs[0]['full_name']} @ {regs[0]['absolute_address']}."
            citation = None
            if manual_index is not None:
                hits = manual_index.search("TIMx_BDTR DTG dead-time", limit=1)
                if hits:
                    citation = hits[0].to_dict()
            findings.append(
                {
                    "severity": "CRITICAL",
                    "code": "TIM_SHOOT_THROUGH_ZERO_DEADTIME",
                    "title": f"{tim_name} complementary PWM outputs active with DeadTime=0",
                    "detail": (
                        f"Half-bridge shoot-through risk.{reg_info} "
                        f"For 200 ns at {tim_clk:g} MHz, set DTG={suggested['dtg_hex']} "
                        f"({suggested['actual_ns']} ns)."
                    ),
                    "citation": citation,
                }
            )

    # 5. CAN1 bit timing & sample point audit
    if "CAN1" in periphs and isinstance(apb1, (int, float)):
        can_cfg = periphs["CAN1"]
        brp = _parse_int_loose(can_cfg.get("Prescaler"))
        ts1 = _parse_int_loose(can_cfg.get("BS1"))
        ts2 = _parse_int_loose(can_cfg.get("BS2"))
        if brp and ts1 and ts2:
            can_eval = eval_can_bittiming(float(apb1), brp, ts1, ts2)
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
                            f"CAN1 actual bitrate is {can_eval['bitrate_kbps']} kbps "
                            f"(expected ~{expected_kbps} kbps at APB1={apb1:g} MHz)"
                        ),
                        "detail": (
                            f"Current BRP={brp}, TS1={ts1}, TS2={ts2} gives {can_eval['bitrate_kbps']} kbps "
                            f"and sample point {can_eval['sample_point_pct']}%."
                        ),
                        "citation": citation,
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
                    findings.append(
                        {
                            "severity": u_res["status"],
                            "code": "UART_BAUD_ERROR",
                            "title": f"{p_name} baudrate error {u_res['error_percent']:+.3f}%",
                            "detail": f"Target {baud} bps -> actual {u_res['actual_baud']} bps (BRR={u_res['brr_hex']}).",
                            "citation": None,
                        }
                    )

    # 7. Silicon Errata checks against indexed PDF manuals
    if manual_index is not None:
        if "I2C1" in periphs:
            hits = manual_index.search("I2C1 BUSY analog noise filter SWRST", limit=1)
            if hits:
                findings.append(
                    {
                        "severity": "WARN",
                        "code": "ERRATA_I2C1_BUSY",
                        "title": "I2C1 active: check STM32F4 Errata §2.1.13 (BUSY flag lockup)",
                        "detail": (
                            f"Ref {hits[0].citation}: {hits[0].text} "
                            "Ensure I2C_CR1 SWRST recovery routine is present in initialization."
                        ),
                        "citation": hits[0].to_dict(),
                    }
                )
        has_spi1_dma = any(d.get("request", "").startswith("SPI1") for d in dma.values())
        if "SPI1" in periphs and (has_spi1_dma or "NSS" in str(periphs["SPI1"])):
            hits = manual_index.search("SPI TXE BSY NSS", limit=1)
            if hits:
                findings.append(
                    {
                        "severity": "WARN",
                        "code": "ERRATA_SPI1_NSS_CLOSE",
                        "title": "SPI1 DMA/NSS active: verify TXE=1 & BSY=0 closing sequence",
                        "detail": f"Ref {hits[0].citation}: {hits[0].text}",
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
        "primary_citation": primary_citation,
    }
