"""Tests for .ioc & .uvprojx parsing, semantic diff impact warnings, and hardware audit."""

from pathlib import Path

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.ioc_parser import parse_ioc_file
from mcu_docs_mcp.pdf_index import ManualIndex
from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.semantic_diff import diff_ioc, diff_uvprojx, format_diff_markdown
from mcu_docs_mcp.svd_index import SvdDatabase
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file

DEMO_DIR = Path(__file__).resolve().parents[1] / "examples" / "stm32f407_motor_drive"


def test_ioc_and_uvprojx_semantic_diff():
    ioc_v1 = parse_ioc_file(DEMO_DIR / "motor_ctrl_v1.ioc")
    ioc_v2 = parse_ioc_file(DEMO_DIR / "motor_ctrl_v2.ioc")
    uv_v1 = parse_uvprojx_file(DEMO_DIR / "motor_ctrl_v1.uvprojx")
    uv_v2 = parse_uvprojx_file(DEMO_DIR / "motor_ctrl_v2.uvprojx")

    d_ioc = diff_ioc(ioc_v1, ioc_v2)
    pin_changes = {p["pin"]: p for p in d_ioc["pin_changes"]}
    assert pin_changes["PA9"]["before_signal"] == "USART1_TX"
    assert pin_changes["PA9"]["after_signal"] == "GPIO_Output"

    warn_cats = {w["category"] for w in d_ioc["warnings"]}
    assert "CAN_BITRATE_DRIFT" in warn_cats
    assert "COMPLEMENTARY_SHOOT_THROUGH" in warn_cats

    d_uv = diff_uvprojx(uv_v1, uv_v2, after_ioc=ioc_v2)
    uv_cats = {w["category"] for w in d_uv["warnings"]}
    assert "KEIL_REMOVED_FILES" in uv_cats
    assert "HSE_VALUE_MISMATCH" in uv_cats
    assert "../App/Src/drv_gate_driver.c" in d_uv["target_diffs"][0]["removed_files"]

    md = format_diff_markdown(d_ioc, d_uv)
    assert "CAN_BITRATE_DRIFT" in md
    assert "drv_gate_driver.c" in md


def test_cross_project_hardware_audit(tmp_path: Path):
    idx = ManualIndex(tmp_path / "audit.sqlite")
    try:
        idx.index_pdf(DEMO_DIR / "docs" / "RM0090_STM32F407_Excerpt.pdf")
        idx.index_pdf(DEMO_DIR / "docs" / "ES0182_STM32F407_Errata.pdf")
        svd = SvdDatabase.from_file(DEMO_DIR / "svd" / "STM32F407_demo.svd")
        pins = PinDatabase.from_xml(DEMO_DIR / "pin_db" / "STM32F407VGTx_pins.xml")

        report = audit_project(
            ioc_path=DEMO_DIR / "motor_ctrl_v2.ioc",
            uvprojx_path=DEMO_DIR / "motor_ctrl_v2.uvprojx",
            svd_db=svd,
            pin_db=pins,
            manual_index=idx,
        )
        codes = {f["code"] for f in report["findings"]}
        assert "HSE_VALUE_MISMATCH" in codes
        assert "TIM_SHOOT_THROUGH_ZERO_DEADTIME" in codes
        assert "CAN_BITRATE_DRIFT" in codes
        assert "ERRATA_I2C1_BUSY" in codes
        assert report["primary_citation"] is not None
        assert report["primary_citation"]["page"] >= 1
    finally:
        idx.close()
