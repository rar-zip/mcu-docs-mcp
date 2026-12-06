"""Hardening & fuzz regression tests for v0.7.6 (BUG-01, 02, 03, 05, 08, 09, 10, 11, 12, 13 + Registry Persistence)."""

from __future__ import annotations

import json
from pathlib import Path
import urllib.error

import pytest

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.calculators import decode_cortex_m_fault
from mcu_docs_mcp.fetcher import (
    _generate_pin_xml_candidates,
    _load_static_pin_index,
    _pick_best_filename,
    fetch_stm32_open_data,
)
from mcu_docs_mcp.ioc_parser import parse_ioc_file
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.parsing import parse_freq_hz, parse_mcu_int, read_text_safe, resolve_safe_path
from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.semantic_diff import diff_ioc, diff_uvprojx
from mcu_docs_mcp.svd_index import SvdDatabase
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


# ---------------------------------------------------------------------------
# 1. Unified parsing primitives (parsing.py)
# ---------------------------------------------------------------------------

def test_parse_mcu_int_leading_zero_and_register_hex() -> None:
    # BUG-01: real ST SVD unprefixed leading-zero hex values
    assert parse_mcu_int("00000010") == 0x10
    assert parse_mcu_int("00000020") == 0x20
    assert parse_mcu_int("00000000") == 0
    assert parse_mcu_int("0") == 0
    assert parse_mcu_int("32") == 32
    assert parse_mcu_int("0x40010044") == 0x40010044
    assert parse_mcu_int("0b1010") == 0b1010
    assert parse_mcu_int("#10xx") == 0b1000
    assert parse_mcu_int("-0x10") == -16
    assert parse_mcu_int("", default=99) == 99
    assert parse_mcu_int(None, default=7) == 7
    assert parse_mcu_int(True, default=-1) == -1
    # BUG-03: 8-digit debugger snapshots with prefer_hex=True
    assert parse_mcu_int("00008200", prefer_hex=True) == 0x00008200
    assert parse_mcu_int("40000000", prefer_hex=True) == 0x40000000


def test_parse_freq_hz_units_commas_and_rejections() -> None:
    assert parse_freq_hz("168000000") == (168_000_000.0, None)
    assert parse_freq_hz("72MHz") == (72_000_000.0, "NORMALIZED_FORMAT")
    assert parse_freq_hz("8 MHz") == (8_000_000.0, "NORMALIZED_FORMAT")
    assert parse_freq_hz("500kHz") == (500_000.0, "NORMALIZED_FORMAT")
    assert parse_freq_hz("8,000,000") == (8_000_000.0, "NORMALIZED_FORMAT")
    assert parse_freq_hz("1.5GHz") == (1_500_000_000.0, "NORMALIZED_FORMAT")
    # BUG-13: reject non-positive & non-finite values
    assert parse_freq_hz("-8") == (None, "NON_POSITIVE_CLOCK")
    assert parse_freq_hz("0") == (None, "NON_POSITIVE_CLOCK")
    assert parse_freq_hz(-168) == (None, "NON_POSITIVE_CLOCK")
    assert parse_freq_hz("NaN") == (None, "INVALID_NUMERIC")
    assert parse_freq_hz("inf") == (None, "INVALID_NUMERIC")
    assert parse_freq_hz("not_a_clock") == (None, "INVALID_NUMERIC")
    assert parse_freq_hz("") == (None, "EMPTY_CLOCK")


def test_resolve_safe_path_blocks_traversal(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    proj = workspace / "MDK-ARM"
    proj.mkdir(parents=True)
    # Within explicit workspace root, CubeMX ../Core/Src/main.c is safe
    ok_path, ok_err = resolve_safe_path(proj, "../Core/Src/main.c", root_dir=workspace)
    assert ok_err is None and ok_path is not None
    # Without explicit root_dir, boundary defaults to base_dir so .. escapes are blocked
    esc_path, esc_err = resolve_safe_path(proj, "../Core/Src/main.c")
    assert esc_path is None and esc_err == "PATH_OUTSIDE_PROJECT_ROOT"

    for evil in [
        r"..\..\..\Windows\win.ini",
        r"..\..\..\..\..\..\etc\passwd",
        r"C:\Windows\System32\drivers\etc\hosts",
        r"\\attacker\share\evil.c",
        "../Core/Src/main.c\x00.txt",
        "/etc/shadow",
    ]:
        p, reason = resolve_safe_path(proj, evil)
        assert p is None and reason is not None, f"Failed to block traversal: {evil}"


# ---------------------------------------------------------------------------
# 2. BUG-01 & BUG-08: SVD leading-zero hex + missing addressOffset + dim cap
# ---------------------------------------------------------------------------

def test_svd_leading_zero_and_missing_offset_and_dim_cap(tmp_path: Path) -> None:
    svd_xml = """<?xml version="1.0" encoding="utf-8"?>
<device>
  <name>STM32F103_TEST</name>
  <peripherals>
    <peripheral>
      <name>SPI3</name>
      <baseAddress>0x40003C00</baseAddress>
      <registers>
        <register>
          <name>I2SPR</name>
          <addressOffset>00000020</addressOffset>
          <size>32</size>
          <resetValue>00000010</resetValue>
        </register>
        <register>
          <name>BROKEN_NO_OFFSET</name>
          <size>32</size>
        </register>
        <register>
          <name>BAD_OFFSET</name>
          <addressOffset>not_hex</addressOffset>
        </register>
        <register>
          <name>HUGE_ARR%s</name>
          <addressOffset>0x100</addressOffset>
          <dim>999999</dim>
          <dimIncrement>4</dimIncrement>
        </register>
      </registers>
    </peripheral>
  </peripherals>
</device>
"""
    svd_file = tmp_path / "test.svd"
    svd_file.write_text(svd_xml, encoding="utf-8")
    db = SvdDatabase.from_file(svd_file)

    reg = db.peripherals["SPI3"].registers["I2SPR"]
    assert reg.address_offset == 0x20
    assert reg.reset_value == 0x10
    # BUG-08 / v0.7.8 T-03: malformed registers preserved with address_offset=None,
    # excluded from _by_addr (never silently placed at offset 0), and diagnosed explicitly.
    broken = db.peripherals["SPI3"].registers["BROKEN_NO_OFFSET"]
    bad = db.peripherals["SPI3"].registers["BAD_OFFSET"]
    assert broken.address_offset is None and broken.absolute_address is None
    assert bad.address_offset is None and bad.absolute_address is None
    assert db.resolve_address(0x40003C00)["match_type"] == "peripheral_range"
    diag_codes = {d["code"] for d in db.diagnostics}
    assert "SVD_MISSING_OFFSET" in diag_codes
    assert "SVD_INVALID_NUMERIC" in diag_codes
    assert len(db.warnings) >= 3
    # dim DoS capped cleanly
    assert "HUGE_ARR0" in db.peripherals["SPI3"].registers
    assert len(db.peripherals["SPI3"].registers) <= 4100


# ---------------------------------------------------------------------------
# 3. BUG-03: HardFault decoder accepts unprefixed leading-zero / 8-digit hex
# ---------------------------------------------------------------------------

def test_decode_cortex_m_fault_leading_zero_hex() -> None:
    res = decode_cortex_m_fault(cfsr="00008200", hfsr="40000000", bfar="40010044")
    assert res["cfsr_hex"] == "0x00008200"
    assert res["hfsr_hex"] == "0x40000000"
    assert res["bfar_hex"] == "0x40010044"
    cfsr_names = {f["name"] for f in res["active_cfsr_flags"]}
    hfsr_names = {f["name"] for f in res["active_hfsr_flags"]}
    assert "PRECISERR" in cfsr_names
    assert "BFARVALID" in cfsr_names
    assert "FORCED" in hfsr_names


# ---------------------------------------------------------------------------
# 4. BUG-02: ST bracketed Pin XML matching, static index, local overrides & 403 fallback
# ---------------------------------------------------------------------------

def test_static_pin_index_and_bracket_candidates() -> None:
    static_names = _load_static_pin_index()
    assert len(static_names) >= 1500
    assert _pick_best_filename(static_names, "STM32F103C8Tx", ".xml") == "STM32F103C(8-B)Tx.xml"
    assert _pick_best_filename(static_names, "STM32F103C8T6", ".xml") == "STM32F103C(8-B)Tx.xml"
    assert _pick_best_filename(static_names, "STM32F103C(8-B)Tx", ".xml") == "STM32F103C(8-B)Tx.xml"
    assert _pick_best_filename(static_names, "STM32G474RETx", ".xml") is not None

    cands = _generate_pin_xml_candidates("STM32F103C8T6")
    assert "STM32F103C(8-B)Tx.xml" in cands


def test_fetcher_local_override_makes_zero_network_calls(tmp_path: Path) -> None:
    calls: list[str] = []

    def fail_if_called(url: str) -> bytes:
        calls.append(url)
        raise AssertionError(f"Unexpected network call: {url}")

    local_xml = tmp_path / "STM32F103C8Tx.xml"
    local_xml.write_text('<Mcu RefName="STM32F103C8Tx"><Pin Name="PA9"><Signal Name="USART1_TX"/></Pin></Mcu>', encoding="utf-8")
    local_svd = tmp_path / "STM32F103xx.svd"
    local_svd.write_text("<device><name>STM32F103</name><peripherals/></device>", encoding="utf-8")

    res = fetch_stm32_open_data(
        "STM32F103C8Tx",
        tmp_path / "out",
        http_get=fail_if_called,
        pin_xml_path=local_xml,
        svd_path=local_svd,
    )
    assert calls == []
    assert res["pin_xml"] == str(local_xml.resolve())
    assert res["svd_file"] == str(local_svd.resolve())
    assert res["errors"] == []


def test_fetcher_403_returns_structured_error_without_crash(tmp_path: Path) -> None:
    def mock_403(url: str) -> bytes:
        raise urllib.error.HTTPError(url, 403, "rate limit exceeded", hdrs={}, fp=None)

    res = fetch_stm32_open_data("STM32F103C8Tx", tmp_path, http_get=mock_403)
    assert res["pin_xml"] is None
    assert res["svd_file"] is None
    assert len(res["errors"]) == 2
    assert any("GITHUB_TOKEN" in e for e in res["errors"])


# ---------------------------------------------------------------------------
# 5. BUG-05 & BUG-13: Non-canonical / negative / incomplete .ioc clocks
# ---------------------------------------------------------------------------

def test_ioc_clock_normalization_negative_and_incomplete(tmp_path: Path) -> None:
    # 72MHz & 8,000,000 normalized + overclock detected!
    ioc_unit = tmp_path / "unit_overclock.ioc"
    ioc_unit.write_text(
        "Mcu.UserName=STM32F103C8Tx\n"
        "RCC.HSE_VALUE=8,000,000\n"
        "RCC.SYSCLKFreq_VALUE=128MHz\n"
        "RCC.PCLK1Freq_VALUE=54MHz\n",
        encoding="utf-8",
    )
    parsed = parse_ioc_file(ioc_unit)
    assert parsed["clocks"]["hse_hz"] == 8_000_000.0
    assert parsed["clocks"]["sysclk_mhz"] == 128.0
    assert parsed["clocks"]["apb1_mhz"] == 54.0
    assert any(d["code"] == "IOC_CLOCK_NORMALIZED" for d in parsed["diagnostics"])

    rep = audit_project(ioc_unit)
    codes = {f["code"] for f in rep["findings"]}
    assert "SYSCLK_OVERCLOCK" in codes
    assert "APB1_OVERCLOCK" in codes

    # Negative clock rejected (never -0.0) + surfaced as WARN finding
    ioc_neg = tmp_path / "neg_clk.ioc"
    ioc_neg.write_text("Mcu.UserName=STM32F103C8Tx\nRCC.SYSCLKFreq_VALUE=-8\n", encoding="utf-8")
    parsed_neg = parse_ioc_file(ioc_neg)
    assert "sysclk_mhz" not in parsed_neg["clocks"]
    assert any(d["code"] == "IOC_INVALID_CLOCK_VALUE" for d in parsed_neg["diagnostics"])
    rep_neg = audit_project(ioc_neg)
    assert any(f["code"] == "IOC_INVALID_CLOCK_VALUE" for f in rep_neg["findings"])

    # Incomplete .ioc (Mcu.Name only) must NOT silently produce 0 findings!
    ioc_min = tmp_path / "minimal.ioc"
    ioc_min.write_text("Mcu.Name=STM32F103C8Tx\n", encoding="utf-8")
    rep_min = audit_project(ioc_min)
    assert rep_min["finding_count"] >= 1
    assert any(f["code"] == "IOC_INCOMPLETE_CONFIG" for f in rep_min["findings"])


# ---------------------------------------------------------------------------
# 6. BUG-09: Pin XML nested <PinOut> fallback + empty XML explicit rejection
# ---------------------------------------------------------------------------

def test_pin_xml_nested_wrapper_and_empty_reject(tmp_path: Path) -> None:
    nested = tmp_path / "nested.xml"
    nested.write_text(
        '<Mcu RefName="STM32F407"><PinOut><Pin Name="PA9" Position="68" Type="I/O">'
        '<Signal Name="USART1_TX" GPIO_AF="GPIO_AF7_USART1"/></Pin></PinOut></Mcu>',
        encoding="utf-8",
    )
    db = PinDatabase.from_xml(nested)
    assert "PA9" in db.pins
    assert len(db.warnings) == 1

    empty_xml = tmp_path / "empty.xml"
    empty_xml.write_text('<Mcu RefName="EMPTY"></Mcu>', encoding="utf-8")
    with pytest.raises(ValueError, match="No <Pin> elements found"):
        PinDatabase.from_xml(empty_xml)


# ---------------------------------------------------------------------------
# 7. BUG-10, BUG-11, BUG-12: Directory check, diff contract, uvprojx path traversal
# ---------------------------------------------------------------------------

def test_directory_passed_as_file_raises_clean_error(tmp_path: Path) -> None:
    with pytest.raises(IsADirectoryError):
        parse_ioc_file(tmp_path)
    with pytest.raises(IsADirectoryError):
        parse_uvprojx_file(tmp_path)
    with pytest.raises(IsADirectoryError):
        PinDatabase.from_xml(tmp_path)
    with pytest.raises(IsADirectoryError):
        SvdDatabase.from_file(tmp_path)
    with pytest.raises(IsADirectoryError):
        read_text_safe(tmp_path)


def test_semantic_diff_validates_dict_contract() -> None:
    with pytest.raises(ValueError):
        diff_ioc(None, None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        diff_uvprojx(None, {})  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        diff_uvprojx({"targets": []}, {"targets": []}, after_ioc="bad")  # type: ignore[arg-type]


def test_uvprojx_records_path_traversal_in_unsafe_paths(tmp_path: Path) -> None:
    uv_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Project>
  <Targets>
    <Target>
      <TargetName>Target 1</TargetName>
      <TargetOption>
        <TargetCommonOption><Device>STM32F103C8</Device></TargetCommonOption>
        <TargetArmAds><Cads><VariousControls>
          <Define>STM32F10X_MD</Define>
          <IncludePath>../Inc;..\\..\\..\\Windows\\System32</IncludePath>
        </VariousControls></Cads></TargetArmAds>
      </TargetOption>
      <Groups>
        <Group>
          <GroupName>User</GroupName>
          <Files>
            <File><FilePath>../Src/main.c</FilePath></File>
            <File><FilePath>..\\..\\..\\Windows\\win.ini</FilePath></File>
          </Files>
        </Group>
      </Groups>
    </Target>
  </Targets>
</Project>
"""
    uv_file = tmp_path / "Proj.uvprojx"
    uv_file.write_text(uv_xml, encoding="utf-8")
    parsed = parse_uvprojx_file(uv_file)
    assert any("win.ini" in p for p in parsed["unsafe_paths"])
    assert any("System32" in p for p in parsed["unsafe_paths"])

    # Also verify auditor flags UV_UNSAFE_PATH_TRAVERSAL
    ioc = tmp_path / "Proj.ioc"
    ioc.write_text("Mcu.UserName=STM32F103C8Tx\nRCC.SYSCLKFreq_VALUE=72000000\n", encoding="utf-8")
    rep = audit_project(ioc, uv_file)
    assert any(f["code"] == "UV_UNSAFE_PATH_TRAVERSAL" for f in rep["findings"])


# ---------------------------------------------------------------------------
# 8. Registry persistence across server restarts + actionable missing-DB messages
# ---------------------------------------------------------------------------

def test_registry_persists_svd_and_pin_xml_across_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    ext_dir = tmp_path / "external_assets"
    ext_dir.mkdir()
    svd_f = ext_dir / "Custom.svd"
    svd_f.write_text(
        '<device><name>CUSTOM_MCU</name><peripherals><peripheral><name>TIM1</name>'
        '<baseAddress>0x40012C00</baseAddress><registers><register><name>BDTR</name>'
        '<addressOffset>0x44</addressOffset></register></registers></peripheral></peripherals></device>',
        encoding="utf-8",
    )
    pin_f = ext_dir / "CustomPins.xml"
    pin_f.write_text(
        '<Mcu RefName="CUSTOM_MCU"><Pin Name="PA9"><Signal Name="USART1_TX" GPIO_AF="GPIO_AF7_USART1"/></Pin></Mcu>',
        encoding="utf-8",
    )

    reg1 = WorkspaceRegistry(data_dir=data_dir, workspace_dir=tmp_path, demo_dir=tmp_path / "no_demo")
    try:
        reg1.register_svd(svd_f)
        reg1.register_pin_xml(pin_f)
        assert (data_dir / "registry_state.json").is_file()
    finally:
        reg1.close()

    # Restart brand new registry pointing at same data_dir
    reg2 = WorkspaceRegistry(data_dir=data_dir, workspace_dir=tmp_path, demo_dir=tmp_path / "no_demo")
    try:
        reg2.ensure_bootstrapped()
        assert reg2.svd_db is not None and reg2.svd_db.device_name == "CUSTOM_MCU"
        assert reg2.pin_db is not None and "PA9" in reg2.pin_db.pins
    finally:
        reg2.close()


def test_mcp_server_missing_svd_and_dir_errors_are_structured(tmp_path: Path) -> None:
    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=tmp_path, demo_dir=tmp_path / "no_demo")
    srv = McpDocsServer(registry=reg, default_lang="zh")
    try:
        r_svd = srv._call_tool("lookup_register", {"query": "TIM1_BDTR"})
        assert r_svd["isError"] is True
        assert "fetch_stm32_data" in r_svd["content"][0]["text"]

        r_pin = srv._call_tool("lookup_pin_af", {"query": "PA9"})
        assert r_pin["isError"] is True
        assert "fetch_stm32_data" in r_pin["content"][0]["text"]

        r_dir = srv._call_tool("audit_project", {"ioc_path": str(tmp_path)})
        assert r_dir["isError"] is True
        assert "directory" in r_dir["content"][0]["text"].lower()
    finally:
        reg.close()
