"""Deterministic silicon timing calculators & Cortex-M HardFault register decoder for STM32 MCUs."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from .i18n import resolve_lang
from .parsing import parse_mcu_int

if TYPE_CHECKING:
    from .svd_index import SvdDatabase


def _require_finite_number(val: float | int, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} must be finite (got {val!r})")
    return f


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
    tim_clk_mhz = _require_finite_number(tim_clk_mhz, "tim_clk_mhz")
    target_ns = _require_finite_number(target_ns, "target_ns")
    if tim_clk_mhz <= 0:
        raise ValueError("tim_clk_mhz must be positive")
    if target_ns < 0:
        raise ValueError("target_ns must be non-negative")
    if isinstance(ckd_div, bool) or ckd_div not in (1, 2, 4):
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
    """Compute optimal PSC, ARR, and CCR for a target PWM frequency and duty cycle (16/32-bit safe)."""
    tim_clk_mhz = _require_finite_number(tim_clk_mhz, "tim_clk_mhz")
    target_freq_hz = _require_finite_number(target_freq_hz, "target_freq_hz")
    duty_percent = _require_finite_number(duty_percent, "duty_percent")
    if isinstance(counter_bits, bool) or not isinstance(counter_bits, int) or not (1 <= counter_bits <= 32):
        raise ValueError(f"counter_bits must be an integer between 1 and 32 (got {counter_bits!r})")
    if tim_clk_mhz <= 0 or target_freq_hz <= 0:
        raise ValueError("tim_clk_mhz and target_freq_hz must be positive")
    if not (0.0 <= duty_percent <= 100.0):
        raise ValueError("duty_percent must be between 0 and 100")

    tim_clk_hz = tim_clk_mhz * 1_000_000.0
    if target_freq_hz > (tim_clk_hz / 2.0):
        raise ValueError(
            f"target_freq_hz ({target_freq_hz:g} Hz) exceeds the timer Nyquist limit "
            f"({tim_clk_hz / 2.0:g} Hz at tim_clk={tim_clk_mhz:g} MHz; minimum PWM period is 2 clock ticks)"
        )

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

    if best is None:
        psc, arr = 0, 1
        actual_freq = tim_clk_hz / 2.0
    else:
        _, _, psc, arr, actual_freq = best

    raw_ccr = round((duty_percent / 100.0) * (arr + 1))
    # Prevent 16-bit CCR register overflow (65536 -> 0x0000 = 0% duty!) when ARR == max_arr
    ccr_clamped = raw_ccr > max_arr
    ccr = min(max_arr, raw_ccr)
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
        "ccr_clamped": ccr_clamped,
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
    """Compute STM32 USART_BRR register value, 16-bit validity bounds, and actual baudrate error."""
    pclk_mhz = _require_finite_number(pclk_mhz, "pclk_mhz")
    baudrate_f = _require_finite_number(baudrate, "baudrate")
    if pclk_mhz <= 0 or baudrate_f <= 0:
        raise ValueError("pclk_mhz and baudrate must be positive")
    if isinstance(oversampling, bool) or oversampling not in (8, 16):
        raise ValueError("oversampling must be 8 or 16")

    pclk_hz = pclk_mhz * 1_000_000.0
    usartdiv = pclk_hz / (oversampling * baudrate_f)
    if not math.isfinite(usartdiv):
        raise ValueError("Computed USARTDIV overflowed; check pclk_mhz and baudrate")
    mantissa = int(usartdiv)
    frac_steps = oversampling
    fraction = round((usartdiv - mantissa) * frac_steps)
    if fraction >= frac_steps:
        mantissa += 1
        fraction = 0

    if mantissa == 0 and fraction == 0:
        raise ValueError(
            f"pclk_mhz ({pclk_mhz:g} MHz) is too low for baudrate {baudrate} bps at oversampling={oversampling} "
            "(USART_BRR rounds to 0x0000, causing hardware divide-by-zero)."
        )

    if oversampling == 16:
        brr = (mantissa << 4) | (fraction & 0xF)
        actual_baud = pclk_hz / (16.0 * (mantissa + fraction / 16.0))
    else:
        brr = (mantissa << 4) | (fraction & 0x7)
        actual_baud = pclk_hz / (8.0 * (mantissa + fraction / 8.0))

    err_pct = ((actual_baud - baudrate) / baudrate) * 100.0
    abs_err = abs(err_pct)

    # STM32 USART_BRR hardware boundary rules:
    # 1. BRR is a 16-bit register (0x0000..0xFFFF). Mantissa is 12 bits (1..4095).
    # 2. Mantissa must be >= 1 (cannot be 0; division by zero hardware malfunction).
    # 3. Mantissa > 4095 or BRR > 0xFFFF causes 16-bit hardware register truncation (e.g. 84MHz/300bps).
    is_overflow = (mantissa > 4095) or (brr > 0xFFFF)
    is_underflow = (mantissa < 1)
    is_valid_range = not (is_overflow or is_underflow)

    range_warning = None
    if is_overflow:
        range_warning = (
            f"USART_BRR 16-bit register overflow (BRR=0x{brr:X} exceeds 0xFFFF, mantissa={mantissa} > 4095). "
            "Hardware will truncate upper bits, causing silent baudrate corruption!"
        )
        status = "CRITICAL"
    elif is_underflow:
        range_warning = (
            "USART_BRR mantissa is 0 (hardware divide-by-zero risk; mantissa must be between 1 and 4095)."
        )
        status = "CRITICAL"
    else:
        status = "OK" if abs_err <= 1.5 else ("WARN" if abs_err <= 2.5 else "CRITICAL")

    c_note = f" /* CRITICAL: {range_warning} */" if range_warning else ""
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
        "is_valid_range": is_valid_range,
        "range_warning": range_warning,
        "status": status,
        "c_snippet": f"USARTx->BRR = 0x{brr:04X}U; /* Actual={actual_baud:.1f} bps ({err_pct:+.3f}%) */{c_note}",
    }


def eval_can_bittiming(
    pclk_mhz: float,
    brp: int,
    ts1: int,
    ts2: int,
    sjw: int = 1,
    is_fdcan: bool = False,
) -> dict:
    """Evaluate exact CAN bitrate, sample point, and masked register (safe against mode bit corruption).

    Supports both classical STM32 bxCAN (CAN_BTR) and CAN FD (FDCAN NBTP).
    """
    pclk_mhz = _require_finite_number(pclk_mhz, "pclk_mhz")
    if pclk_mhz <= 0:
        raise ValueError("pclk_mhz must be positive")
    for param_name, param_val in (("brp", brp), ("ts1", ts1), ("ts2", ts2), ("sjw", sjw)):
        if isinstance(param_val, bool) or not isinstance(param_val, int):
            raise ValueError(f"{param_name} must be an integer, got {param_val!r}")

    if is_fdcan:
        if not (1 <= brp <= 512):
            raise ValueError(f"FDCAN BRP prescaler must be between 1 and 512 (got {brp})")
        if not (1 <= ts1 <= 256):
            raise ValueError(f"FDCAN TimeSeg1 (TS1) must be between 1 and 256 TQ (got {ts1})")
        if not (1 <= ts2 <= 128):
            raise ValueError(f"FDCAN TimeSeg2 (TS2) must be between 1 and 128 TQ (got {ts2})")
        if not (1 <= sjw <= 128):
            raise ValueError(f"FDCAN SJW must be between 1 and 128 TQ (got {sjw})")
    else:
        if not (1 <= brp <= 1024):
            raise ValueError(f"CAN BRP prescaler must be between 1 and 1024 (got {brp})")
        if not (1 <= ts1 <= 16):
            raise ValueError(f"CAN TimeSeg1 (TS1) must be between 1 and 16 TQ (got {ts1})")
        if not (1 <= ts2 <= 8):
            raise ValueError(f"CAN TimeSeg2 (TS2) must be between 1 and 8 TQ (got {ts2})")
        if not (1 <= sjw <= 4):
            raise ValueError(f"CAN SJW must be between 1 and 4 TQ (got {sjw})")

    total_tq = 1 + ts1 + ts2
    bitrate_kbps = (pclk_mhz * 1000.0) / (brp * total_tq)
    sample_point_pct = ((1 + ts1) / total_tq) * 100.0

    # In STM32 CAN_BTR (bxCAN):
    # Bit 27: SILM (Silent mode), Bit 26: LBKM (Loop back mode)
    # Bits 25:24: SJW[1:0] (2 bits, 1..4 TQ)
    # Bits 22:20: TS2[2:0] (3 bits, 1..8 TQ)
    # Bits 19:16: TS1[3:0] (4 bits, 1..16 TQ)
    # Bits 9:0:   BRP[9:0] (10 bits, 1..1024)
    # Enforce strict bit masking so illegal/unmasked shifts never contaminate SILM or LBKM!
    can_btr = (
        (((sjw - 1) & 0x03) << 24)
        | (((ts2 - 1) & 0x07) << 20)
        | (((ts1 - 1) & 0x0F) << 16)
        | ((brp - 1) & 0x03FF)
    )
    sjw_valid = sjw <= ts2

    res = {
        "pclk_mhz": pclk_mhz,
        "brp": brp,
        "ts1": ts1,
        "ts2": ts2,
        "sjw": sjw,
        "sjw_valid": sjw_valid,
        "total_tq": total_tq,
        "bitrate_kbps": round(bitrate_kbps, 3),
        "sample_point_pct": round(sample_point_pct, 2),
        "can_btr_hex": f"0x{can_btr:08X}",
    }
    if is_fdcan:
        nbtp = (
            (((sjw - 1) & 0x7F) << 25)
            | (((brp - 1) & 0x1FF) << 16)
            | (((ts1 - 1) & 0xFF) << 8)
            | ((ts2 - 1) & 0x7F)
        )
        res["is_fdcan"] = True
        res["nbtp_hex"] = f"0x{nbtp:08X}"

    return res


def calc_can_bittiming(
    pclk_mhz: float,
    bitrate_kbps: float,
    sample_point_pct: float = 87.5,
    sjw: int = 1,
) -> dict:
    """Find optimal bxCAN BRP, TS1 (1..16), TS2 (sjw..8) enforcing ISO 11898 SJW <= TS2."""
    pclk_mhz = _require_finite_number(pclk_mhz, "pclk_mhz")
    bitrate_kbps = _require_finite_number(bitrate_kbps, "bitrate_kbps")
    sample_point_pct = _require_finite_number(sample_point_pct, "sample_point_pct")
    if pclk_mhz <= 0 or bitrate_kbps <= 0:
        raise ValueError("pclk_mhz and bitrate_kbps must be positive")
    if not (0.0 < sample_point_pct < 100.0):
        raise ValueError("sample_point_pct must be strictly between 0 and 100")
    if isinstance(sjw, bool) or not (1 <= sjw <= 4):
        raise ValueError("sjw must be between 1 and 4 for STM32 bxCAN")

    pclk_khz = pclk_mhz * 1000.0
    best_score = None
    best_cfg = None

    for ts1 in range(1, 17):
        for ts2 in range(sjw, 9):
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

    if best_cfg is None:
        raise ValueError(
            f"Unable to solve bxCAN bit timing for clk={pclk_mhz:g} MHz, target={bitrate_kbps:g} kbps"
        )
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
            f"/* APB1={pclk_mhz:g}MHz -> {actual_kbps:.2f}kbps @ SP {sp:.1f}% (SJW={sjw}<=TS2={ts2}) */\n"
            f"hcan1.Init.Prescaler = {brp};\n"
            f"hcan1.Init.TimeSeg1 = CAN_BS1_{ts1}TQ;\n"
            f"hcan1.Init.TimeSeg2 = CAN_BS2_{ts2}TQ;\n"
            f"hcan1.Init.SyncJumpWidth = CAN_SJW_{sjw}TQ;\n"
            f"CAN1->BTR = 0x{can_btr:08X}U;"
        ),
    }


def _solve_fdcan_phase(
    clk_khz: float,
    target_kbps: float,
    target_sp: float,
    brp_max: int,
    ts1_max: int,
    ts2_max: int,
    tq_min: int,
    tq_max: int,
) -> dict:
    best_score = None
    best_cfg = None
    for brp in range(1, brp_max + 1):
        ideal_tq = clk_khz / (brp * target_kbps)
        for tq in {int(math.floor(ideal_tq)), int(math.ceil(ideal_tq))}:
            if tq < tq_min or tq > tq_max:
                continue
            ts1 = round((target_sp / 100.0) * tq) - 1
            ts1 = max(1, min(ts1_max, ts1))
            ts2 = tq - 1 - ts1
            if ts2 < 1 or ts2 > ts2_max:
                continue
            actual_kbps = clk_khz / (brp * tq)
            err_pct = abs(actual_kbps - target_kbps) / target_kbps * 100.0
            sp = ((1 + ts1) / tq) * 100.0
            sp_diff = abs(sp - target_sp)
            score = (round(err_pct, 5), round(sp_diff, 3), brp, -tq)
            if best_score is None or score < best_score:
                best_score = score
                best_cfg = (brp, ts1, ts2, tq, actual_kbps, err_pct, sp)
    if best_cfg is None:
        raise ValueError(
            f"Unable to solve FDCAN bit timing for clk={clk_khz / 1000.0:g} MHz, target={target_kbps:g} kbps"
        )
    brp, ts1, ts2, tq, actual_kbps, err_pct, sp = best_cfg
    sjw = min(4, ts2)
    return {
        "prescaler": brp,
        "ts1": ts1,
        "ts2": ts2,
        "sjw": sjw,
        "total_tq": tq,
        "actual_kbps": round(actual_kbps, 3),
        "error_percent": round(err_pct, 4),
        "sample_point_pct": round(sp, 2),
    }


def calc_fdcan_bittiming(
    fdcan_clk_mhz: float,
    nominal_kbps: float = 500.0,
    data_kbps: float = 2000.0,
    nominal_sp_pct: float = 87.5,
    data_sp_pct: float = 75.0,
) -> dict:
    """Compute STM32G4/H7/U5 FDCAN Nominal (NBTP) and Data (DBTP) bit-timing registers."""
    fdcan_clk_mhz = _require_finite_number(fdcan_clk_mhz, "fdcan_clk_mhz")
    nominal_kbps = _require_finite_number(nominal_kbps, "nominal_kbps")
    data_kbps = _require_finite_number(data_kbps, "data_kbps")
    nominal_sp_pct = _require_finite_number(nominal_sp_pct, "nominal_sp_pct")
    data_sp_pct = _require_finite_number(data_sp_pct, "data_sp_pct")
    if fdcan_clk_mhz <= 0 or nominal_kbps <= 0 or data_kbps <= 0:
        raise ValueError("fdcan_clk_mhz, nominal_kbps, and data_kbps must be positive")
    if not (0.0 < nominal_sp_pct < 100.0) or not (0.0 < data_sp_pct < 100.0):
        raise ValueError("nominal_sp_pct and data_sp_pct must be strictly between 0 and 100")
    clk_khz = fdcan_clk_mhz * 1000.0
    nom = _solve_fdcan_phase(clk_khz, nominal_kbps, nominal_sp_pct, 512, 256, 128, 10, 80)
    dat = _solve_fdcan_phase(clk_khz, data_kbps, data_sp_pct, 32, 32, 16, 6, 40)

    nbtp = ((nom["sjw"] - 1) << 25) | ((nom["prescaler"] - 1) << 16) | ((nom["ts1"] - 1) << 8) | (nom["ts2"] - 1)
    tdc_recommended = data_kbps >= 2000.0
    dbtp = ((dat["prescaler"] - 1) << 16) | ((dat["ts1"] - 1) << 8) | ((dat["ts2"] - 1) << 4) | (dat["sjw"] - 1)
    if tdc_recommended:
        dbtp |= 1 << 23  # TDC bit

    status = "OK" if max(nom["error_percent"], dat["error_percent"]) <= 0.5 else "WARN"
    return {
        "calculator": "fdcan_bittiming",
        "fdcan_clk_mhz": fdcan_clk_mhz,
        "nominal": nom,
        "data": dat,
        "nbtp_hex": f"0x{nbtp:08X}",
        "dbtp_hex": f"0x{dbtp:08X}",
        "tdc_recommended": tdc_recommended,
        "status": status,
        "c_snippet": (
            f"/* FDCAN_CLK={fdcan_clk_mhz:g}MHz -> Nom {nom['actual_kbps']}kbps ({nom['sample_point_pct']}%), "
            f"Data {dat['actual_kbps']}kbps ({dat['sample_point_pct']}%) */\n"
            f"hfdcan1.Init.NominalPrescaler = {nom['prescaler']};\n"
            f"hfdcan1.Init.NominalTimeSeg1 = {nom['ts1']};\n"
            f"hfdcan1.Init.NominalTimeSeg2 = {nom['ts2']};\n"
            f"hfdcan1.Init.NominalSyncJumpWidth = {nom['sjw']};\n"
            f"hfdcan1.Init.DataPrescaler = {dat['prescaler']};\n"
            f"hfdcan1.Init.DataTimeSeg1 = {dat['ts1']};\n"
            f"hfdcan1.Init.DataTimeSeg2 = {dat['ts2']};\n"
            f"hfdcan1.Init.DataSyncJumpWidth = {dat['sjw']};"
        ),
    }


def _parse_hex_or_int(val: int | str | None) -> int | None:
    if val is None or (isinstance(val, str) and not val.strip()):
        return None
    parsed = parse_mcu_int(val, default=None, prefer_hex=True, strict=True)
    if parsed is not None and not (0 <= parsed <= 0xFFFFFFFF):
        raise ValueError(f"32-bit Cortex-M register value must be between 0x00000000 and 0xFFFFFFFF (got {val!r})")
    return parsed


_CFSR_BITS: list[tuple[int, str, str, str, str]] = [
    # (bit, group, name, en_desc, zh_desc)
    (0, "MMFSR", "IACCVIOL", "Instruction access violation (fetch from XN / unmapped region)", "指令访问违例（从不可执行 XN 或未映射区域取指）"),
    (1, "MMFSR", "DACCVIOL", "Data access violation (MPU region / NULL dereference)", "数据访问违例（MPU 权限不足或空指针访问）"),
    (3, "MMFSR", "MUNSTKERR", "MemManage fault on unstacking for exception return", "异常返回出栈时发生存储管理错误（检查堆栈溢出）"),
    (4, "MMFSR", "MSTKERR", "MemManage fault on stacking for exception entry (stack overflow!)", "异常入栈时发生存储管理错误（高度怀疑任务栈/主栈溢出！）"),
    (5, "MMFSR", "MLSPERR", "MemManage fault during FP lazy state preservation", "浮点惰性压栈期间发生存储管理错误"),
    (7, "MMFSR", "MMARVALID", "MMFAR holds a valid faulting address", "MMFAR 中记录了有效的故障地址"),
    (8, "BFSR", "IBUSERR", "Instruction bus error (corrupt flash/code fetch)", "指令总线错误（取指总线异常或 Flash 读错误）"),
    (9, "BFSR", "PRECISERR", "Precise data bus error (exact faulting address in BFAR if BFARVALID=1)", "精确数据总线错误（若 BFARVALID=1，BFAR 为精确出错地址）"),
    (10, "BFSR", "IMPRECISERR", "Imprecise data bus error (buffered write; disable write buffer via ACTLR.DISDEFWBUF to localize)", "非精确数据总线错误（异步写缓冲导致，可将 SCB->ACTLR.DISDEFWBUF 置 1 定位精确指令）"),
    (11, "BFSR", "UNSTKERR", "BusFault on exception return unstacking", "异常返回出栈时发生总线错误"),
    (12, "BFSR", "STKERR", "BusFault on exception entry stacking (stack pointer out of SRAM!)", "异常入栈时发生总线错误（SP 指针可能已越出 SRAM 边界！）"),
    (13, "BFSR", "LSPERR", "BusFault during FP lazy state preservation", "浮点惰性压栈期间发生总线错误"),
    (15, "BFSR", "BFARVALID", "BFAR holds a valid faulting bus address", "BFAR 中记录了有效的总线故障地址"),
    (16, "UFSR", "UNDEFINSTR", "Undefined instruction executed (corrupted PC or bad jump)", "执行了未定义指令（PC 跑飞、Bootloader 跳转错位或函数指针损坏）"),
    (17, "UFSR", "INVSTATE", "Invalid EPSR state (Thumb bit T=0! Check vector/function pointer bit 0)", "非法 EPSR 状态（Thumb 位 T=0，常见于函数指针或中断向量表最低位未置 1）"),
    (18, "UFSR", "INVPC", "Invalid PC load via EXC_RETURN", "异常返回 EXC_RETURN 加载了非法 PC"),
    (19, "UFSR", "NOCP", "No coprocessor (FPU instruction executed before CPACR.CP10/CP11 enabled!)", "协处理器未使能（未开启 SCB->CPACR 的 FPU 权限却执行了浮点指令！）"),
    (24, "UFSR", "UNALIGNED", "Unaligned memory access (STRD/LDRD or CCR.UNALIGN_TRP enabled)", "非对齐内存访问（结构体未对齐或使能了 UNALIGN_TRP）"),
    (25, "UFSR", "DIVBYZERO", "Integer divide by zero (SDIV/UDIV with CCR.DIV_0_TRP enabled)", "整数除以零异常（SDIV/UDIV 除数为 0）"),
]

_HFSR_BITS: list[tuple[int, str, str, str]] = [
    (1, "VECTTBL", "BusFault on vector table read during exception processing", "异常处理读取中断向量表时发生总线错误（检查 VTOR 对齐与地址）"),
    (30, "FORCED", "Forced HardFault escalated from configurable fault (inspect CFSR!)", "由可配置异常升级触发的强制 HardFault（根因在 CFSR 中）"),
    (31, "DEBUGEVT", "Debug event occurred while halting debug was disabled", "未连接调试器时触发了断点/调试事件（如残留 BKPT 指令）"),
]


def decode_cortex_m_fault(
    cfsr: int | str = 0,
    hfsr: int | str = 0,
    mmfar: int | str | None = None,
    bfar: int | str | None = None,
    svd_db: "SvdDatabase | None" = None,
    lang: str | None = None,
) -> dict:
    """Decode ARM Cortex-M SCB->CFSR/HFSR/MMFAR/BFAR registers and cross-link fault addresses to SVD."""
    zh = resolve_lang(lang) == "zh"
    cfsr_val = _parse_hex_or_int(cfsr) or 0
    hfsr_val = _parse_hex_or_int(hfsr) or 0
    mmfar_val = _parse_hex_or_int(mmfar)
    bfar_val = _parse_hex_or_int(bfar)

    active_cfsr = []
    active_names: set[str] = set()
    for bit, grp, name, en_d, zh_d in _CFSR_BITS:
        if (cfsr_val >> bit) & 1:
            active_names.add(name)
            active_cfsr.append({"bit": bit, "group": grp, "name": name, "description": zh_d if zh else en_d})

    active_hfsr = []
    for bit, name, en_d, zh_d in _HFSR_BITS:
        if (hfsr_val >> bit) & 1:
            active_names.add(name)
            active_hfsr.append({"bit": bit, "name": name, "description": zh_d if zh else en_d})

    resolved_bfar = svd_db.resolve_address(bfar_val) if (svd_db is not None and bfar_val is not None) else None
    resolved_mmfar = svd_db.resolve_address(mmfar_val) if (svd_db is not None and mmfar_val is not None) else None

    recommendations: list[str] = []
    if resolved_bfar is not None:
        target_name = resolved_bfar["full_name"]
        periph = resolved_bfar["peripheral"]
        recommendations.append(
            f"故障地址 BFAR={resolved_bfar['address']} 命中外设 {target_name}（偏移 {resolved_bfar['offset']}）—— "
            f"请优先检查是否在访问前已开启 {periph} 的 RCC 外设时钟（如 __HAL_RCC_{periph}_CLK_ENABLE()）以及总线访问位宽！"
            if zh
            else f"Fault address BFAR={resolved_bfar['address']} hits peripheral {target_name} (offset {resolved_bfar['offset']}) — "
            f"verify that {periph} RCC peripheral clock (__HAL_RCC_{periph}_CLK_ENABLE()) was enabled before register access!"
        )
    if "NOCP" in active_names:
        recommendations.append(
            "检测到 NOCP：请在 SystemInit() 中开启 FPU（SCB->CPACR |= (3UL << 20) | (3UL << 22); __DSB(); __ISB();）。"
            if zh
            else "NOCP detected: enable FPU in SystemInit() via SCB->CPACR |= (3UL << 20) | (3UL << 22); __DSB(); __ISB();."
        )
    if "STKERR" in active_names or "MSTKERR" in active_names:
        recommendations.append(
            "检测到入栈错误（STKERR/MSTKERR）：高度怀疑主栈 MSP 或 FreeRTOS 任务栈溢出，请增大栈空间并开启栈哨兵检测。"
            if zh
            else "Stacking fault (STKERR/MSTKERR): strongly indicates MSP or FreeRTOS task stack overflow; increase stack size."
        )
    if "INVSTATE" in active_names:
        recommendations.append(
            "检测到 INVSTATE：检查 Bootloader 跳转目标函数地址或回调指针的最低位（bit0 必须为 1 以维持 Thumb 状态）。"
            if zh
            else "INVSTATE detected: verify Bootloader jump target or callback pointer has bit 0 = 1 (Thumb state)."
        )
    if "IMPRECISERR" in active_names:
        recommendations.append(
            "检测到非精确总线错误（IMPRECISERR）：临时设置 SCB->ACTLR |= (1U << 1) 关闭写缓冲，可将其转为 PRECISERR 精准定位代码行。"
            if zh
            else "IMPRECISERR detected: temporarily set SCB->ACTLR |= (1U << 1) to disable write buffering and turn it into a precise fault."
        )

    return {
        "calculator": "cortex_m_fault",
        "cfsr_hex": f"0x{cfsr_val:08X}",
        "hfsr_hex": f"0x{hfsr_val:08X}",
        "mmfar_hex": f"0x{mmfar_val:08X}" if mmfar_val is not None else None,
        "bfar_hex": f"0x{bfar_val:08X}" if bfar_val is not None else None,
        "active_cfsr_flags": active_cfsr,
        "active_hfsr_flags": active_hfsr,
        "bfar_svd_match": resolved_bfar,
        "mmfar_svd_match": resolved_mmfar,
        "recommendations": recommendations,
    }
