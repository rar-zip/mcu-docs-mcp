"""Tests for multi-family STM32 silicon profiles, git textconv norm/install, and open-data fetcher."""

import json
from pathlib import Path
import subprocess

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.cli import _format_norm_text, install_git_textconv
from mcu_docs_mcp.fetcher import fetch_stm32_open_data
from mcu_docs_mcp.silicon_profiles import resolve_silicon_profile

DEMO_DIR = Path(__file__).resolve().parents[1] / "examples" / "stm32f407_motor_drive"


def test_silicon_profiles_multi_family():
    p_f1 = resolve_silicon_profile("STM32F103C8Tx")
    assert p_f1.max_sysclk_mhz == 72.0
    assert p_f1.max_apb1_mhz == 36.0

    p_g4 = resolve_silicon_profile("STM32G474RETx")
    assert p_g4.max_sysclk_mhz == 170.0
    assert p_g4.max_apb1_mhz == 170.0

    p_h7 = resolve_silicon_profile("STM32H743VITx")
    assert p_h7.max_sysclk_mhz == 480.0
    assert p_h7.max_apb1_mhz == 120.0


def test_audit_h7_400mhz_no_false_overclock(tmp_path: Path):
    h7_ioc = tmp_path / "h7_demo.ioc"
    h7_ioc.write_text(
        "\n".join(
            [
                "Mcu.UserName=STM32H743VITx",
                "RCC.SYSCLKFreq_VALUE=400000000",
                "RCC.PCLK1Freq_VALUE=100000000",
                "RCC.PCLK2Freq_VALUE=100000000",
            ]
        ),
        encoding="utf-8",
    )
    report = audit_project(h7_ioc)
    codes = {f["code"] for f in report["findings"]}
    assert "SYSCLK_OVERCLOCK" not in codes
    assert "APB1_OVERCLOCK" not in codes
    assert report["silicon_profile"]["family_prefix"] == "STM32H7"


def test_norm_and_git_install(tmp_path: Path):
    norm_ioc = _format_norm_text(DEMO_DIR / "motor_ctrl_v1.ioc")
    assert "[Pins]" in norm_ioc
    assert "PA9: USART1_TX [DBG_TX]" in norm_ioc

    norm_uv = _format_norm_text(DEMO_DIR / "motor_ctrl_v1.uvprojx")
    assert "[Target: motor_ctrl]" in norm_uv
    assert "../App/Src/drv_gate_driver.c" in norm_uv

    repo = tmp_path / "fw_repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
    res = install_git_textconv(repo)
    assert "*.ioc diff=mcu-ioc" in (repo / ".gitattributes").read_text(encoding="utf-8")
    assert res["drivers"] == ["mcu-ioc", "mcu-uvprojx"]


def test_fetcher_offline_mock(tmp_path: Path):
    def fake_http_get(url: str) -> bytes:
        if "STM32_open_pin_data/contents/mcu" in url:
            return json.dumps([{"name": "STM32G474RETx.xml"}, {"name": "STM32F407VGTx.xml"}]).encode("utf-8")
        if "cmsis-svd-data/contents/data/STMicro" in url:
            return json.dumps([{"name": "STM32G474xx.svd"}, {"name": "STM32F407.svd"}]).encode("utf-8")
        if url.endswith(".xml"):
            return b"<Mcu RefName='STM32G474RETx'/>"
        if url.endswith(".svd"):
            return b"<device><name>STM32G474</name><peripherals/></device>"
        raise AssertionError(f"Unexpected URL: {url}")

    res = fetch_stm32_open_data("STM32G474RETx", tmp_path, http_get=fake_http_get)
    assert res["errors"] == []
    assert Path(res["pin_xml"]).name == "STM32G474RETx.xml"
    assert Path(res["svd_file"]).name == "STM32G474xx.svd"
