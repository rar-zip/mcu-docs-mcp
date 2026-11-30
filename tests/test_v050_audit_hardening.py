"""Comprehensive regression & hardening tests for v0.5.0 audit findings:
1. UART BRR 16-bit boundary & zero-mantissa checks
2. CAN BTR parameter validation & safe bitmasking (SILM/LBKM protection)
3. Timer PWM Nyquist frequency limit
4. PDF index FTS5 BM25 column weight alignment
5. Keil .uvprojx XML corrupt/conflict parsing resilience
6. FDCAN data phase bitrate, SJW, sample-point & TDC audit
7. CLI top-level exception handling & error formatting
"""

from __future__ import annotations

import io
from pathlib import Path
import sys
import tempfile
import pytest

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.calculators import (
    calc_tim_pwm,
    calc_uart_baud,
    eval_can_bittiming,
)
from mcu_docs_mcp.cli import main
from mcu_docs_mcp.pdf_index import ManualIndex
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file


def test_uart_baud_16bit_overflow_and_underflow():
    # 1. 84MHz / 300bps -> mantissa=17500 (> 4095), 19-bit BRR 0x445C0
    # Must flag CRITICAL with invalid range warning rather than claiming 'OK'
    ovf = calc_uart_baud(84.0, 300, oversampling=16)
    assert ovf["status"] == "CRITICAL"
    assert not ovf["is_valid_range"]
    assert "overflow" in ovf["range_warning"].lower()
    assert "CRITICAL" in ovf["c_snippet"]

    # 2. 10MHz / 5,000,000bps -> usartdiv = 0.125, mantissa = 0
    # STM32 hardware forbids mantissa=0 (divide-by-zero risk)
    udf = calc_uart_baud(10.0, 5000000, oversampling=16)
    assert udf["status"] == "CRITICAL"
    assert not udf["is_valid_range"]
    assert "mantissa" in udf["range_warning"].lower()

    # 3. Normal baudrate within valid range
    normal = calc_uart_baud(84.0, 115200, oversampling=16)
    assert normal["status"] == "OK"
    assert normal["is_valid_range"]
    assert normal["range_warning"] is None


def test_can_bittiming_strict_validation_and_masking():
    # Parameter range assertions
    with pytest.raises(ValueError, match="SJW"):
        eval_can_bittiming(42.0, brp=1, ts1=10, ts2=5, sjw=10)

    with pytest.raises(ValueError, match="BRP"):
        eval_can_bittiming(42.0, brp=0, ts1=10, ts2=5, sjw=1)

    with pytest.raises(ValueError, match="TimeSeg1"):
        eval_can_bittiming(42.0, brp=1, ts1=0, ts2=5, sjw=1)

    with pytest.raises(ValueError, match="TimeSeg2"):
        eval_can_bittiming(42.0, brp=1, ts1=10, ts2=9, sjw=1)

    # Valid evaluation: check exact register bitfields
    # SJW=2 (val=1 in bits 25:24), TS2=5 (val=4 in bits 22:20), TS1=10 (val=9 in bits 19:16), BRP=4 (val=3 in bits 9:0)
    # BTR = (1 << 24) | (4 << 20) | (9 << 16) | 3 = 0x01490003
    res = eval_can_bittiming(42.0, brp=4, ts1=10, ts2=5, sjw=2)
    assert res["can_btr_hex"] == "0x01490003"
    assert res["sjw_valid"] is True
    # Ensure mode bits (Bit 26 LBKM, Bit 27 SILM) are strictly untouched
    raw_val = int(res["can_btr_hex"], 16)
    assert (raw_val & (1 << 26)) == 0
    assert (raw_val & (1 << 27)) == 0


def test_tim_pwm_nyquist_limit():
    # 10 MHz clock, target 20 MHz (impossible for digital timer)
    with pytest.raises(ValueError, match="exceeds the timer Nyquist limit"):
        calc_tim_pwm(10.0, 20_000_000.0)

    # 10 MHz clock, target 6 MHz (> 10/2 = 5 MHz)
    with pytest.raises(ValueError, match="exceeds the timer Nyquist limit"):
        calc_tim_pwm(10.0, 6_000_000.0)

    # 10 MHz clock, target 5 MHz (exactly at limit: ARR=1, PSC=0)
    res = calc_tim_pwm(10.0, 5_000_000.0)
    assert res["actual_freq_hz"] == 5_000_000.0
    assert res["arr"] == 1
    assert res["psc"] == 0


def test_pdf_index_fts5_bm25_search(tmp_path):
    # Verify FTS5 BM25 search executes cleanly with the aligned (0.0, 2.0, 1.0) column weights
    db_path = tmp_path / "test_manual.sqlite"
    index = ManualIndex(db_path)
    try:
        # Mock document insertion
        with index._conn:
            index._conn.execute(
                "INSERT INTO documents(doc_id, title, file_path, page_count, sha256, toc_json) VALUES (?, ?, ?, ?, ?, ?)",
                ("RM0090", "STM32F4 Reference Manual", "/tmp/mock.pdf", 100, "mock_sha256_hash", "[]"),
            )
            index._conn.execute(
                """
                INSERT INTO lines(doc_id, page, line_no, section_num, section_title, breadcrumb, x0, y0, x1, y1, page_w, page_h, text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("RM0090", 42, 1, "18.3", "USART_BRR register", "UART > Registers", 10, 20, 100, 30, 500, 700, "The baud rate register USART_BRR determines the division factor."),
            )
            # FTS table mirror
            index._conn.execute(
                "INSERT INTO lines_fts(rowid, doc_id, section_title, text) VALUES (1, ?, ?, ?)",
                ("RM0090", "USART_BRR register", "The baud rate register USART_BRR determines the division factor."),
            )

        hits = index.search("USART_BRR division")
        assert len(hits) == 1
        assert hits[0].doc_id == "RM0090"
        assert hits[0].line_no == 1
        assert "USART_BRR" in hits[0].text
    finally:
        index.close()


def test_uvprojx_parser_resilience(tmp_path):
    # 1. Non-existent file
    with pytest.raises(FileNotFoundError):
        parse_uvprojx_file(tmp_path / "missing.uvprojx")

    # 2. Corrupted file with Git conflict markers
    conflict_file = tmp_path / "conflict.uvprojx"
    conflict_file.write_text(
        "<<<<<<< HEAD\n<Project>\n=======\n<Project2>\n>>>>>>> branch\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Corrupted or invalid Keil .uvprojx XML"):
        parse_uvprojx_file(conflict_file)

    # 3. Auditor resilience when uvprojx is corrupt
    ioc_file = tmp_path / "test.ioc"
    ioc_file.write_text("Mcu.UserName=STM32F407VGT6\nRCC.SysClkSource=PLLCLK\n", encoding="utf-8")
    rep = audit_project(ioc_path=ioc_file, uvprojx_path=conflict_file)
    assert any(f["code"] == "UVPROJX_PARSE_ERROR" for f in rep["findings"])
    err_finding = next(f for f in rep["findings"] if f["code"] == "UVPROJX_PARSE_ERROR")
    assert err_finding["severity"] == "CRITICAL"


def test_fdcan_data_phase_audit(tmp_path):
    # Create an .ioc file with FDCAN nominal + data phase configuration
    ioc_content = """
Mcu.UserName=STM32G474VET6
RCC.FDCANFreq_Value=80000000
FDCAN1.NominalPrescaler=2
FDCAN1.NominalTimeSeg1=31
FDCAN1.NominalTimeSeg2=8
FDCAN1.NominalSyncJumpWidth=8
FDCAN1.TargetBitrateKbps=1000
FDCAN1.DataPrescaler=2
FDCAN1.DataTimeSeg1=15
FDCAN1.DataTimeSeg2=4
FDCAN1.DataSyncJumpWidth=5
FDCAN1.TargetDataBitrateKbps=2000
"""
    ioc_file = tmp_path / "fdcan_test.ioc"
    ioc_file.write_text(ioc_content, encoding="utf-8")

    # In this config: DataSyncJumpWidth (5) > DataTimeSeg2 (4) -> Should trigger FDCAN_DATA_SJW_EXCEEDS_TS2
    # And 2000 kbps without TxDelayCompensation -> Should trigger FDCAN_TDC_RECOMMENDED
    rep = audit_project(ioc_path=ioc_file)
    codes = {f["code"] for f in rep["findings"]}
    assert "FDCAN_DATA_SJW_EXCEEDS_TS2" in codes
    assert "FDCAN_TDC_RECOMMENDED" in codes


def test_cli_friendly_error_formatting(capsys):
    # Test that passing invalid argument produces clean error output rather than an unhandled traceback
    exit_code = main(["fault", "--cfsr", "invalid_hex"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Error:" in captured.err
    assert "Traceback" not in captured.err
