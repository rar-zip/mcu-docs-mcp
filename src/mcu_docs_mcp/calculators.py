"""Deterministic silicon timing and register-value calculators for STM32 peripherals."""

from __future__ import annotations

import math


def _dtg_value_in_dts(dtg: int) -> tuple[int, int, str]:
    """Return (ticks_of_tdts, range_index, formula_str) for STM32 TIMx_BDTR.DTG[7:0]."""
    if not (0 <= dtg <= 0xFF):
        raise ValueError(f"DTG must be 0..255, got {dtg}")
    if (dtg & 0x80) == 0:
        ticks = dtg & 0x7F
        return ticks, 0, f"DTG[6:0] * t_DTS = {ticks} * t_DTS"
    if (dtg & 0xC0) == 0x80:
        val = dtg & 0x3F
        ticks = (64 + val) * 2
        return ticks, 1, f"(64 + DTG[5:0]) * 2 * t_DTS = (64 + {val}) * 2 * t_DTS"
    if (dtg & 0xE0) == 0xC0:
        val = dtg & 0x1F
        ticks = (32 + val) * 8
        return ticks, 2, f"(32 + DTG[4:0]) * 8 * t_DTS = (32 + {val}) * 8 * t_DTS"
    val = dtg & 0x1F
    ticks = (32 + val) * 16
    return ticks, 3, f"(32 + DTG[4:0]) * 16 * t_DTS = (32 + {val}) * 16 * t_DTS"


def calc_tim_deadtime(tim_clk_mhz: float, target_ns: float, ckd_div: int = 1) -> dict:
    """Calculate exact STM32 TIMx_BDTR.DTG[7:0] encoding across all 4 nonlinear ranges."""
    if tim_clk_mhz <= 0:
        raise ValueError("tim_clk_mhz must be positive")
    if target_ns < 0:
        raise ValueError("target_ns must be non-negative")
    if ckd_div not in (1, 2, 4):
        raise ValueError("ckd_div (TIMx_CR1.CKD) must be 1, 2, or 4")

    t_dts_ns = (ckd_div * 1000.0) / tim_clk_mhz
    candidates = []
    for dtg in range(256):
        ticks, rng, formula = _dtg_value_in_dts(dtg)
        actual_ns = ticks * t_dts_ns
        candidates.append((dtg, ticks, rng, formula, actual_ns, actual_ns - target_ns))

    nearest = min(candidates, key=lambda c: (abs(c[5]), -c[5], c[0]))
    ceiling_list = [c for c in candidates if c[4] + 1e-9 >= target_ns]
    safe_ceil = min(ceiling_list, key=lambda c: (c[4], c[0])) if ceiling_list else candidates[-1]

    dtg, ticks, rng, formula, actual_ns, err_ns = nearest
    max_ns = candidates[-1][4]
    saturated = target_ns > max_ns

    return {
        "calculator": "tim_deadtime",
        "tim_clk_mhz": tim_clk_mhz,
        "ckd_div": ckd_div,
        "t_dts_ns": round(t_dts_ns, 4),
        "target_ns": target_ns,
        "dtg_int": dtg,
        "dtg_hex": f"0x{dtg:02X}",
        "dtg_bin": f"0b{dtg:08b}",
        "range_index": rng,
        "formula": formula,
        "actual_ns": round(actual_ns, 3),
        "error_ns": round(err_ns, 3),
        "safe_ceiling": {
            "dtg_int": safe_ceil[0],
            "dtg_hex": f"0x{safe_ceil[0]:02X}",
            "actual_ns": round(safe_ceil[4], 3),
            "range_index": safe_ceil[2],
        },
        "max_possible_ns": round(max_ns, 3),
        "saturated": saturated,
        "c_snippet": (
            f"/* TIM_CLK={tim_clk_mhz:g}MHz, CKD=/{ckd_div}, t_DTS={t_dts_ns:.3f}ns -> {actual_ns:.2f}ns */\n"
            f"TIM1->BDTR = (TIM1->BDTR & ~TIM_BDTR_DTG_Msk) | 0x{dtg:02X}U;\n"
            f"htim1.Init.DeadTime = 0x{dtg:02X}; /* CubeMX HAL BDTR Init */"
        ),
    }


def calc_tim_pwm(
    tim_clk_mhz: float,
    target_freq_hz: float,
    duty_percent: float = 50.0,
    counter_bits: int = 16,
) -> dict:
    """Compute optimal PSC, ARR, and CCR for a target PWM frequency and duty cycle."""
    if tim_clk_mhz <= 0 or target_freq_hz <= 0:
        raise ValueError("tim_clk_mhz and target_freq_hz must be positive")
    if not (0.0 <= duty_percent <= 100.0):
        raise ValueError("duty_percent must be between 0 and 100")

    tim_clk_hz = tim_clk_mhz * 1_000_000.0
    max_arr = (1 << counter_bits) - 1
    ideal_total = tim_clk_hz / target_freq_hz

    best = None
    min_psc = max(0, int(math.ceil(ideal_total / (max_arr + 1))) - 1)
    max_psc = min(65535, max(min_psc + 4096, int(ideal_total // 2)))

    if min_psc > 65535:
        psc = 65535
        arr = max_arr
        actual_freq = tim_clk_hz / ((psc + 1) * (arr + 1))
        best = (abs(actual_freq - target_freq_hz), -arr, psc, arr, actual_freq)
    else:
        for psc in range(min_psc, max_psc + 1):
            period_ticks = round(ideal_total / (psc + 1))
            if period_ticks < 2:
                break
            arr = min(max_arr, period_ticks - 1)
            actual_freq = tim_clk_hz / ((psc + 1) * (arr + 1))
            err = abs(actual_freq - target_freq_hz) / target_freq_hz
            cand = (round(err, 9), -arr, psc, arr, actual_freq)
            if best is None or cand < best:
                best = cand
            if err == 0.0 and arr >= 1000:
                break

    assert best is not None
    _, _, psc, arr, actual_freq = best
    ccr = round((duty_percent / 100.0) * (arr + 1))
    err_pct = ((actual_freq - target_freq_hz) / target_freq_hz) * 100.0
    res_bits = math.log2(arr + 1)

    return {
        "calculator": "tim_pwm",
        "tim_clk_mhz": tim_clk_mhz,
        "target_freq_hz": target_freq_hz,
        "duty_percent": duty_percent,
        "psc": psc,
        "arr": arr,
        "ccr": ccr,
        "actual_freq_hz": round(actual_freq, 4),
        "error_percent": round(err_pct, 5),
        "actual_duty_percent": round((ccr / (arr + 1)) * 100.0, 3),
        "duty_resolution_bits": round(res_bits, 2),
        "c_snippet": (
            f"TIMx->PSC = {psc}U;\n"
            f"TIMx->ARR = {arr}U;\n"
            f"TIMx->CCR1 = {ccr}U; /* {round((ccr / (arr + 1)) * 100.0, 2)}% duty */"
        ),
    }


def calc_uart_baud(pclk_mhz: float, baudrate: int, oversampling: int = 16) -> dict:
    """Compute STM32 USART_BRR register value and actual baudrate error."""
    if pclk_mhz <= 0 or baudrate <= 0:
        raise ValueError("pclk_mhz and baudrate must be positive")
    if oversampling not in (8, 16):
        raise ValueError("oversampling must be 8 or 16")

    pclk_hz = pclk_mhz * 1_000_000.0
    usartdiv = pclk_hz / (oversampling * baudrate)
    mantissa = int(usartdiv)
    frac_steps = oversampling
    fraction = round((usartdiv - mantissa) * frac_steps)
    if fraction >= frac_steps:
        mantissa += 1
        fraction = 0

    if oversampling == 16:
        brr = (mantissa << 4) | (fraction & 0xF)
        actual_baud = pclk_hz / (16.0 * (mantissa + fraction / 16.0))
    else:
        brr = (mantissa << 4) | (fraction & 0x7)
        actual_baud = pclk_hz / (8.0 * (mantissa + fraction / 8.0))

    err_pct = ((actual_baud - baudrate) / baudrate) * 100.0
    abs_err = abs(err_pct)
    status = "OK" if abs_err <= 1.5 else ("WARN" if abs_err <= 2.5 else "CRITICAL")

    return {
        "calculator": "uart_baud",
        "pclk_mhz": pclk_mhz,
        "target_baud": baudrate,
        "oversampling": oversampling,
        "usartdiv": round(usartdiv, 4),
        "mantissa": mantissa,
        "fraction": fraction,
        "brr_hex": f"0x{brr:04X}",
        "actual_baud": round(actual_baud, 2),
        "error_percent": round(err_pct, 4),
        "status": status,
        "c_snippet": f"USARTx->BRR = 0x{brr:04X}U; /* Actual={actual_baud:.1f} bps ({err_pct:+.3f}%) */",
    }


def eval_can_bittiming(pclk_mhz: float, brp: int, ts1: int, ts2: int, sjw: int = 1) -> dict:
    """Evaluate exact CAN bitrate and sample point from concrete BRP/TS1/TS2 values."""
    if pclk_mhz <= 0 or brp < 1 or ts1 < 1 or ts2 < 1:
        raise ValueError("Invalid CAN timing parameters")
    total_tq = 1 + ts1 + ts2
    bitrate_kbps = (pclk_mhz * 1000.0) / (brp * total_tq)
    sample_point_pct = ((1 + ts1) / total_tq) * 100.0
    can_btr = ((sjw - 1) << 24) | ((ts2 - 1) << 20) | ((ts1 - 1) << 16) | (brp - 1)
    return {
        "pclk_mhz": pclk_mhz,
        "brp": brp,
        "ts1": ts1,
        "ts2": ts2,
        "sjw": sjw,
        "total_tq": total_tq,
        "bitrate_kbps": round(bitrate_kbps, 3),
        "sample_point_pct": round(sample_point_pct, 2),
        "can_btr_hex": f"0x{can_btr:08X}",
    }


def calc_can_bittiming(
    pclk_mhz: float,
    bitrate_kbps: float,
    sample_point_pct: float = 87.5,
    sjw: int = 1,
) -> dict:
    """Find optimal bxCAN BRP, TS1 (1..16), TS2 (1..8) for target bitrate & sample point."""
    if pclk_mhz <= 0 or bitrate_kbps <= 0:
        raise ValueError("pclk_mhz and bitrate_kbps must be positive")

    pclk_khz = pclk_mhz * 1000.0
    best_score = None
    best_cfg = None

    for ts1 in range(1, 17):
        for ts2 in range(1, 9):
            tq = 1 + ts1 + ts2
            if tq < 8 or tq > 25:
                continue
            ideal_brp = pclk_khz / (bitrate_kbps * tq)
            for brp in {max(1, min(1024, int(math.floor(ideal_brp)))), max(1, min(1024, int(math.ceil(ideal_brp))))}:
                actual_kbps = pclk_khz / (brp * tq)
                err_pct = abs(actual_kbps - bitrate_kbps) / bitrate_kbps * 100.0
                sp = ((1 + ts1) / tq) * 100.0
                sp_diff = abs(sp - sample_point_pct)
                score = (round(err_pct, 5), round(sp_diff, 3), -tq)
                if best_score is None or score < best_score:
                    best_score = score
                    best_cfg = (brp, ts1, ts2, tq, actual_kbps, err_pct, sp)

    assert best_cfg is not None
    brp, ts1, ts2, tq, actual_kbps, err_pct, sp = best_cfg
    can_btr = ((sjw - 1) << 24) | ((ts2 - 1) << 20) | ((ts1 - 1) << 16) | (brp - 1)
    status = "OK" if err_pct <= 0.5 else ("WARN" if err_pct <= 1.5 else "CRITICAL")

    return {
        "calculator": "can_bittiming",
        "pclk_mhz": pclk_mhz,
        "target_bitrate_kbps": bitrate_kbps,
        "target_sample_point_pct": sample_point_pct,
        "brp": brp,
        "ts1": ts1,
        "ts2": ts2,
        "sjw": sjw,
        "total_tq": tq,
        "actual_bitrate_kbps": round(actual_kbps, 3),
        "error_percent": round(err_pct, 4),
        "sample_point_pct": round(sp, 2),
        "can_btr_hex": f"0x{can_btr:08X}",
        "status": status,
        "c_snippet": (
            f"/* APB1={pclk_mhz:g}MHz -> {actual_kbps:.2f}kbps @ SP {sp:.1f}% */\n"
            f"hcan1.Init.Prescaler = {brp};\n"
            f"hcan1.Init.TimeSeg1 = CAN_BS1_{ts1}TQ;\n"
            f"hcan1.Init.TimeSeg2 = CAN_BS2_{ts2}TQ;\n"
            f"hcan1.Init.SyncJumpWidth = CAN_SJW_{sjw}TQ;\n"
            f"CAN1->BTR = 0x{can_btr:08X}U;"
        ),
    }
