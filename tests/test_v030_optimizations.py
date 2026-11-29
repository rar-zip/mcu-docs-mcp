"""Regression and feature tests for v0.3.0 bug fixes and upgrades."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pymupdf

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.calculators import (
    calc_can_bittiming,
    calc_fdcan_bittiming,
    calc_tim_pwm,
    decode_cortex_m_fault,
)
from mcu_docs_mcp.fetcher import fetch_stm32_open_data
from mcu_docs_mcp.ioc_parser import parse_ioc_file
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.pdf_index import ManualIndex
from mcu_docs_mcp.svd_index import SvdDatabase
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


DEMO_DIR = Path(__file__).resolve().parents[1] / "examples" / "stm32f407_motor_drive"


def test_windows_cp1252_cli_stdout_safety() -> None:
    """CLI must never crash with UnicodeEncodeError when stdout encoding is cp1252."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp1252"
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "mcu_docs_mcp.cli", "--lang", "zh", "search", "死区时间 DTG"],
        capture_output=True,
        env=env,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")


def test_real_cubemx_escaped_pins_and_h7_clocks(tmp_path: Path) -> None:
    ioc_file = tmp_path / "h7.ioc"
    ioc_file.write_text(
        """
Mcu.Name=STM32H743VITx
Mcu.Family=STM32H7
RCC.SYSCLKFreq_VALUE=480000000
RCC.HCLKFreq_Value=240000000
RCC.APB1Freq_Value=120000000
RCC.APB2Freq_Value=120000000
RCC.FDCANFreq_Value=80000000
PA13\\ (JTMS-SWDIO).Signal=SYS_JTMS-SWDIO
PA13\\ (JTMS-SWDIO).Locked=true
PH0\\ -\\ OSC_IN.Signal=RCC_OSC_IN
PH0\\ -\\ OSC_IN.Mode=HSE-External-Oscillator
""",
        encoding="utf-8",
    )
    cfg = parse_ioc_file(ioc_file)
    assert "PA13 (JTMS-SWDIO)" in cfg["pins"]
    assert cfg["pins"]["PA13 (JTMS-SWDIO)"]["signal"] == "SYS_JTMS-SWDIO"
    assert "PH0 - OSC_IN" in cfg["pins"]
    assert cfg["pins"]["PH0 - OSC_IN"]["signal"] == "RCC_OSC_IN"
    assert cfg["clocks"]["apb1_mhz"] == 120.0
    assert cfg["clocks"]["apb2_mhz"] == 120.0
    assert cfg["clocks"]["fdcan_mhz"] == 80.0


def test_keil_space_separated_defines(tmp_path: Path) -> None:
    uv_file = tmp_path / "app.uvprojx"
    uv_file.write_text(
        """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<Project>
  <Targets><Target>
    <TargetName>App</TargetName>
    <TargetOption>
      <TargetCommonOption><Device>STM32F407VGTx</Device></TargetCommonOption>
      <TargetArmAds><Cads><VariousControls>
        <Define>USE_HAL_DRIVER STM32F407xx HSE_VALUE=8000000U;DEBUG=1</Define>
        <IncludePath>Inc;Drivers</IncludePath>
      </VariousControls></Cads></TargetArmAds>
    </TargetOption>
    <Groups><Group><GroupName>App</GroupName><Files>
      <File><FilePath>Core/Src/main.c</FilePath></File>
    </Files></Group></Groups>
  </Target></Targets>
</Project>""",
        encoding="utf-8",
    )
    proj = parse_uvprojx_file(uv_file)
    defs = proj["targets"][0]["defines"]
    assert "USE_HAL_DRIVER" in defs
    assert "STM32F407xx" in defs
    assert "HSE_VALUE=8000000U" in defs
    assert "DEBUG=1" in defs


def test_fetcher_git_trees_api_and_catalog_cache(tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_get(url: str) -> bytes:
        calls.append(url)
        if "git/trees" in url and "STM32_open_pin_data" in url:
            return json.dumps(
                {"tree": [{"path": "mcu/STM32G474RETx.xml", "type": "blob"}]}
            ).encode("utf-8")
        if "git/trees" in url and "cmsis-svd-data" in url:
            return json.dumps(
                {"tree": [{"path": "data/STMicro/STM32G474.svd", "type": "blob"}]}
            ).encode("utf-8")
        if url.endswith("STM32G474RETx.xml"):
            return b'<Mcu RefName="STM32G474RETx"></Mcu>'
        if url.endswith("STM32G474.svd"):
            return b"<device><name>STM32G474</name><peripherals/></device>"
        raise FileNotFoundError(url)

    r1 = fetch_stm32_open_data(
        "STM32G474RETx",
        dest_dir=tmp_path,
        http_get=fake_get,
        use_git_trees=True,
    )
    assert r1["pin_xml"] and Path(r1["pin_xml"]).exists()
    assert r1["svd_file"] and Path(r1["svd_file"]).exists()
    assert (tmp_path / "catalog_cache.json").exists()

    # Second call should reuse cached catalog without hitting git/trees again
    calls.clear()
    r2 = fetch_stm32_open_data(
        "STM32G474RETx",
        dest_dir=tmp_path,
        http_get=fake_get,
        use_git_trees=True,
    )
    assert r2["pin_xml"] == r1["pin_xml"]
    assert not any("git/trees" in c for c in calls)


def test_svd_dim_arrays_multihop_derived_and_address_reverse_lookup(tmp_path: Path) -> None:
    svd_xml = """<device>
  <name>TEST_MCU</name>
  <peripherals>
    <peripheral derivedFrom="TIM2">
      <name>TIM4</name>
      <baseAddress>0x40000800</baseAddress>
    </peripheral>
    <peripheral derivedFrom="TIM1">
      <name>TIM2</name>
      <baseAddress>0x40000000</baseAddress>
    </peripheral>
    <peripheral>
      <name>TIM1</name>
      <baseAddress>0x40010000</baseAddress>
      <registers>
        <register>
          <name>CCR%s</name>
          <dim>4</dim>
          <dimIncrement>4</dimIncrement>
          <dimIndex>1,2,3,4</dimIndex>
          <addressOffset>0x34</addressOffset>
          <description>Capture/compare register</description>
        </register>
        <register>
          <name>BDTR</name>
          <addressOffset>0x44</addressOffset>
          <description>Break and dead-time register</description>
        </register>
      </registers>
    </peripheral>
  </peripherals>
</device>"""
    svd_path = tmp_path / "test.svd"
    svd_path.write_text(svd_xml, encoding="utf-8")
    db = SvdDatabase.from_file(svd_path)

    # Multi-hop derivedFrom: TIM4 -> TIM2 -> TIM1
    assert "TIM4" in db.peripherals
    assert "BDTR" in db.peripherals["TIM4"].registers
    assert db.peripherals["TIM4"].registers["BDTR"].absolute_address == 0x40000844

    # <dim> register array expansion: CCR1..CCR4
    for idx, expected_off in enumerate((0x34, 0x38, 0x3C, 0x40), start=1):
        reg = db.peripherals["TIM1"].registers[f"CCR{idx}"]
        assert reg.address_offset == expected_off

    # Reverse address lookup via resolve_address and lookup_register
    resolved = db.resolve_address(0x40010044)
    assert resolved and resolved["full_name"] == "TIM1_BDTR"
    hits = db.lookup_register("0x40010044")
    assert hits and hits[0]["full_name"] == "TIM1_BDTR"


def test_calculators_pwm_clamp_can_sjw_fdcan_and_hardfault() -> None:
    # 16-bit PWM CCR clamp at 100% duty (even at 1 Hz where ARR hits 65535)
    pwm_1hz = calc_tim_pwm(168.0, 1.0, duty_percent=100.0, counter_bits=16)
    assert pwm_1hz["ccr"] <= 65535

    # bxCAN enforces SJW <= TS2
    can = calc_can_bittiming(42.0, 500.0, sample_point_pct=87.5, sjw=4)
    assert can["sjw"] == 4
    assert can["ts2"] >= can["sjw"]

    # FDCAN dual-phase (170MHz -> 500kbps nominal / 2000kbps data)
    fdcan = calc_fdcan_bittiming(170.0, nominal_kbps=500.0, data_kbps=2000.0)
    assert abs(fdcan["nominal"]["actual_kbps"] - 500.0) < 1.0
    assert abs(fdcan["data"]["actual_kbps"] - 2000.0) < 5.0
    assert fdcan["tdc_recommended"] is True
    assert fdcan["nbtp_hex"].startswith("0x") and fdcan["dbtp_hex"].startswith("0x")

    # HardFault decoder + SVD address cross-resolution
    svd_db = SvdDatabase.from_file(DEMO_DIR / "svd" / "STM32F407_demo.svd")
    fault_en = decode_cortex_m_fault(
        cfsr="0x00008200", hfsr="0x40000000", bfar="0x40010044", svd_db=svd_db, lang="en"
    )
    names = {f["name"] for f in fault_en["active_cfsr_flags"]}
    assert {"PRECISERR", "BFARVALID"}.issubset(names)
    assert fault_en["bfar_svd_match"]["full_name"] == "TIM1_BDTR"

    fault_zh = decode_cortex_m_fault(cfsr="0x00080000", svd_db=svd_db, lang="zh")
    assert any(f["name"] == "NOCP" for f in fault_zh["active_cfsr_flags"])
    assert any("FPU" in r or "CPACR" in r for r in fault_zh["recommendations"])


def test_fdcan_audit_bitrate_drift(tmp_path: Path) -> None:
    ioc_file = tmp_path / "g4_fdcan.ioc"
    ioc_file.write_text(
        """
Mcu.Name=STM32G474RETx
Mcu.Family=STM32G4
RCC.SYSCLKFreq_VALUE=170000000
RCC.HCLKFreq_Value=170000000
RCC.APB1Freq_Value=170000000
RCC.APB2Freq_Value=170000000
RCC.FDCANFreq_Value=85000000
FDCAN1.NominalPrescaler=10
FDCAN1.NominalTimeSeg1=13
FDCAN1.NominalTimeSeg2=2
""",
        encoding="utf-8",
    )
    # 85MHz / (10 * (1+13+2)) = 531.25 kbps -> drifts from 500 kbps!
    report = audit_project(ioc_file, lang="en")
    codes = {f["code"] for f in report["findings"]}
    assert "FDCAN_BITRATE_DRIFT" in codes


def test_pdf_ranking_header_footer_cache_and_zh_clipping(tmp_path: Path) -> None:
    # 1. ZH demo PDF Page 3 must have zero right-margin text clipping
    zh_pdf = DEMO_DIR / "docs" / "RM0090_STM32F407_ZH_Excerpt.pdf"
    doc = pymupdf.open(str(zh_pdf))
    try:
        p3 = doc[2]
        pw = p3.rect.width
        for b in p3.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                assert ln["bbox"][2] <= pw + 0.5, f"Clipped line on ZH Page 3: {ln['bbox']}"
    finally:
        doc.close()

    # 2. Search ranking skips tiny labels / headers and caches rendered pages
    idx = ManualIndex(tmp_path / "idx.sqlite")
    try:
        idx.index_pdf(DEMO_DIR / "docs" / "RM0090_STM32F407_Excerpt.pdf")
        hits = idx.search("dead-time DTG", limit=5)
        assert hits
        assert hits[0].text.strip() != "t_DTG"
        assert len(hits[0].text.strip()) > 12

        r1 = idx.render_page("RM0090_STM32F407_Excerpt", 3, include_toc=True)
        assert len(r1["toc"]) > 0
        r2 = idx.render_page("RM0090_STM32F407_Excerpt", 3, include_toc=False)
        assert "toc" not in r2 or r2["toc"] == []
        assert r2["image_data_url"] == r1["image_data_url"]
    finally:
        idx.close()


def test_workspace_multi_mcu_matching_and_mcp_error_handling(tmp_path: Path) -> None:
    svd_dir = tmp_path / "svd"
    svd_dir.mkdir()
    (svd_dir / "STM32F407.svd").write_text(
        "<device><name>STM32F407</name><peripherals/></device>", encoding="utf-8"
    )
    (svd_dir / "STM32G474.svd").write_text(
        "<device><name>STM32G474</name><peripherals/></device>", encoding="utf-8"
    )
    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=tmp_path)
    try:
        assert reg.get_svd_for_mcu("STM32G474RETx").device_name == "STM32G474"
        assert reg.get_svd_for_mcu("STM32F407VGTx").device_name == "STM32F407"
    finally:
        reg.close()

    # MCP server must return graceful isError: True instead of raising uncaught exceptions
    mcp_reg = WorkspaceRegistry(data_dir=tmp_path / "mcp_data", demo_dir=DEMO_DIR)
    srv = McpDocsServer(registry=mcp_reg)
    try:
        r_missing = srv.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "index_pdf_manual", "arguments": {}}}
        )
        assert r_missing["result"]["isError"] is True

        r_bad_file = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "audit_project", "arguments": {"ioc_path": "nonexistent_file.ioc"}},
            }
        )
        assert r_bad_file["result"]["isError"] is True

        r_fault = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "decode_fault_registers",
                    "arguments": {"cfsr": "0x00008200", "bfar": "0x40010044", "lang": "zh"},
                },
            }
        )
        assert r_fault["result"].get("isError") is not True
        assert "TIM1_BDTR" in r_fault["result"]["content"][0]["text"]
    finally:
        mcp_reg.close()
