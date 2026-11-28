"""Tests for deterministic STM32 peripheral timing calculators."""

from mcu_docs_mcp.calculators import (
    calc_can_bittiming,
    calc_tim_deadtime,
    calc_tim_pwm,
    calc_uart_baud,
)


def test_tim_deadtime_four_ranges():
    # Range 0: 168 MHz, 200 ns -> DTG = 34 (0x22), 202.38 ns
    r0 = calc_tim_deadtime(168.0, 200.0, ckd_div=1)
    assert r0["dtg_int"] == 34
    assert r0["dtg_hex"] == "0x22"
    assert r0["range_index"] == 0
    assert abs(r0["actual_ns"] - 202.381) < 0.01

    # Range 1: 168 MHz, 1000 ns -> (64 + 20) * 2 * 5.95238 = 1000.0 ns -> DTG = 0x94
    r1 = calc_tim_deadtime(168.0, 1000.0, ckd_div=1)
    assert r1["range_index"] == 1
    assert r1["dtg_hex"] == "0x94"
    assert abs(r1["actual_ns"] - 1000.0) < 0.05

    # Range 2: 168 MHz, 2400 ns
    r2 = calc_tim_deadtime(168.0, 2400.0, ckd_div=1)
    assert r2["range_index"] == 2
    assert abs(r2["actual_ns"] - 2400.0) < 50.0

    # Range 3: 168 MHz, 4500 ns
    r3 = calc_tim_deadtime(168.0, 4500.0, ckd_div=1)
    assert r3["range_index"] == 3
    assert abs(r3["actual_ns"] - 4500.0) < 100.0


def test_tim_pwm_20khz():
    res = calc_tim_pwm(168.0, 20000.0, duty_percent=25.0)
    assert res["psc"] == 0
    assert res["arr"] == 8399
    assert res["ccr"] == 2100
    assert abs(res["actual_freq_hz"] - 20000.0) < 0.01
    assert abs(res["actual_duty_percent"] - 25.0) < 0.01


def test_uart_baud_84mhz_115200():
    res = calc_uart_baud(84.0, 115200, oversampling=16)
    assert res["brr_hex"] == "0x02D9"
    assert res["status"] == "OK"
    assert abs(res["error_percent"]) < 0.1


def test_can_bittiming_42mhz_500kbps():
    res = calc_can_bittiming(42.0, 500.0, sample_point_pct=87.5)
    assert res["actual_bitrate_kbps"] == 500.0
    assert res["status"] == "OK"
    assert res["brp"] * res["total_tq"] == 84
