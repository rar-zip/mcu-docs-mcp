"""Adversarial fuzz regression suite solidified in v0.7.7 (all 30+ bugs caught against v0.7.6)."""

from __future__ import annotations

from pathlib import Path
import pytest

from mcu_docs_mcp.calculators import (
    calc_can_bittiming,
    calc_fdcan_bittiming,
    calc_tim_deadtime,
    calc_tim_pwm,
    calc_uart_baud,
    decode_cortex_m_fault,
    eval_can_bittiming,
)
from mcu_docs_mcp.manual_catalog import download_pdf_from_url
from mcu_docs_mcp.parsing import resolve_safe_path
from mcu_docs_mcp.pdf_index import ManualIndex
from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.semantic_diff import diff_ioc, diff_uvprojx
from mcu_docs_mcp.svd_index import SvdDatabase


def test_resolve_safe_path_blocks_ads_drive_relative_and_trailing_dots(tmp_path: Path) -> None:
    proj = tmp_path / "proj" / "MDK-ARM"
    proj.mkdir(parents=True)
    for bad in [
        "../Src/main.c:evil_stream",
        "C:win.ini",
        "D:..\\..\\Windows\\win.ini",
        "../../../Windows./win.ini",
        "../../../../../etc/hosts",
    ]:
        p, reason = resolve_safe_path(proj, bad)
        assert p is None and reason is not None, f"Should reject: {bad}"


def test_calculators_reject_nan_inf_bool_div0_and_out_of_range() -> None:
    # Deadtime
    for args in [
        (float("nan"), 200, 1),
        (float("inf"), 200, 1),
        (168, float("nan"), 1),
        (168, float("inf"), 1),
        (168, 200, True),
    ]:
        with pytest.raises(ValueError):
            calc_tim_deadtime(*args)

    # PWM
    with pytest.raises(ValueError):
        calc_tim_pwm(float("inf"), 20000)
    with pytest.raises(ValueError):
        calc_tim_pwm(float("nan"), 20000)
    with pytest.raises(ValueError):
        calc_tim_pwm(168, 20000, counter_bits=0)
    with pytest.raises(ValueError):
        calc_tim_pwm(168, 20000, counter_bits=64)

    # UART (including tiny clock div-by-zero!)
    with pytest.raises(ValueError):
        calc_uart_baud(float("inf"), 115200)
    with pytest.raises(ValueError):
        calc_uart_baud(0.0001, 115200)
    with pytest.raises(ValueError):
        calc_uart_baud(84, 115200, oversampling=True)  # type: ignore[arg-type]

    # bxCAN & FDCAN
    for bad_sp in (0, 100, -10, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            calc_can_bittiming(42, 500, sample_point_pct=bad_sp)
        with pytest.raises(ValueError):
            calc_fdcan_bittiming(80, 500, 2000, nominal_sp_pct=bad_sp)
    with pytest.raises(ValueError):
        calc_can_bittiming(float("inf"), 500)
    with pytest.raises(ValueError):
        calc_fdcan_bittiming(float("inf"), 500, 2000)
    with pytest.raises(ValueError):
        calc_fdcan_bittiming(1, 500, 10000)
    with pytest.raises(ValueError):
        eval_can_bittiming(float("nan"), 6, 11, 2, 1)

    # 32-bit Cortex-M fault register bounds
    with pytest.raises(ValueError):
        decode_cortex_m_fault(cfsr=-1)
    with pytest.raises(ValueError):
        decode_cortex_m_fault(cfsr="0x1FFFFFFFF")
    with pytest.raises(ValueError):
        decode_cortex_m_fault(cfsr=True)


def test_svd_and_pin_xml_fuzz_hardening(tmp_path: Path) -> None:
    # Non-int lsb/msb, reversed bitRange, huge dimIndex range must NOT crash or OOM
    svd_f = tmp_path / "weird.svd"
    svd_f.write_text(
        "<device><name>T</name><peripherals><peripheral><name>P</name>"
        "<baseAddress>0x40000000</baseAddress><registers>"
        "<register><name>R%s</name><addressOffset>0x0</addressOffset>"
        "<dim>2</dim><dimIncrement>4</dimIncrement><dimIndex>0-5000000</dimIndex>"
        "<fields>"
        "<field><name>F1</name><lsb>abc</lsb><msb>xyz</msb></field>"
        "<field><name>F2</name><bitRange>[2:7]</bitRange></field>"
        "<field><name>F3</name><bitOffset>-5</bitOffset><bitWidth>0</bitWidth></field>"
        "</fields></register></registers></peripheral></peripherals></device>",
        encoding="utf-8",
    )
    db = SvdDatabase.from_file(svd_f)
    assert "R0" in db.peripherals["P"].registers
    assert "R1" in db.peripherals["P"].registers
    f2 = next(f for f in db.peripherals["P"].registers["R0"].fields if f.name == "F2")
    assert (f2.lsb, f2.width) == (2, 6)

    with pytest.raises(ValueError):
        db.decode_register_value("P", "R0", -1)
    with pytest.raises(ValueError):
        db.decode_register_value("P", "R0", "0x1FFFFFFFF")

    # Corrupted SVD & Pin XML raise clean ValueError (not raw ET.ParseError)
    bad_xml = tmp_path / "broken.xml"
    bad_xml.write_text("<device><unclosed", encoding="utf-8")
    with pytest.raises(ValueError, match="Corrupted or invalid CMSIS-SVD"):
        SvdDatabase.from_file(bad_xml)
    with pytest.raises(ValueError, match="Corrupted or invalid STM32 Pin XML"):
        PinDatabase.from_xml(bad_xml)


def test_semantic_diff_handles_malformed_inner_fields() -> None:
    d1 = diff_ioc({"pins": None, "clocks": "bad", "dma": None}, {"pins": {}, "clocks": {}})
    assert d1["pin_changes"] == []
    d2 = diff_uvprojx({"targets": None}, {"targets": [{}]})
    assert isinstance(d2["target_diffs"], list)


def test_pdf_dir_and_url_ssrf_guards(tmp_path: Path) -> None:
    idx = ManualIndex(tmp_path / "idx.sqlite")
    try:
        with pytest.raises(IsADirectoryError):
            idx.index_pdf(tmp_path)
    finally:
        idx.close()

    for bad_url in [
        "file:///C:/Windows/win.ini",
        "http://127.0.0.1:8080/secret.pdf",
        "http://localhost/test.pdf",
        "http://169.254.169.254/latest/meta-data/",
    ]:
        with pytest.raises(ValueError):
            download_pdf_from_url(bad_url, tmp_path / "dl")
