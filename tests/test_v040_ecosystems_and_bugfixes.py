"""Tests for v0.4.0 deep bug fixes, LocalViewerServer, DeepSeek Harness, Codex/VSCode installers, and VSCode extension."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import urllib.error
import urllib.request

import pymupdf
import pytest

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.deepseek_harness import DeepSeekHarness, build_deepseek_tools
from mcu_docs_mcp.installers import export_deepseek_config, install_codex, install_deepseek_harness, install_vscode
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.pdf_index import ManualIndex
from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.svd_index import SvdDatabase
from mcu_docs_mcp.web_viewer import LocalViewerServer
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "examples" / "stm32f407_motor_drive"


def test_pin_db_handles_cubemx_suffixed_pins(tmp_path: Path) -> None:
    xml = """<Mcu RefName="STM32F407VGTx" Family="STM32F4" Package="LQFP100">
  <Pin Name="PA13" Position="72" Type="I/O">
    <Signal Name="SYS_JTMS-SWDIO" GPIO_AF="GPIO_AF0_SWJ"/>
  </Pin>
  <Pin Name="PH0-OSC_IN" Position="12" Type="I/O">
    <Signal Name="RCC_OSC_IN"/>
  </Pin>
</Mcu>"""
    p = tmp_path / "pins.xml"
    p.write_text(xml, encoding="utf-8")
    db = PinDatabase.from_xml(p)

    ok_swd, _ = db.supports_signal("PA13 (JTMS-SWDIO)", "SYS_JTMS-SWDIO")
    ok_osc, _ = db.supports_signal("PH0 - OSC_IN", "RCC_OSC_IN")
    bad_sig, _ = db.supports_signal("PA13 (JTMS-SWDIO)", "SPI1_SCK")
    assert ok_swd is True
    assert ok_osc is True
    assert bad_sig is False
    assert db.lookup("PA13 (JTMS-SWDIO)")["query_type"] == "pin"


def test_auditor_can2_sjw_ckd_and_family_gated_errata(tmp_path: Path) -> None:
    # 1. CAN2 SJW > TS2 violation + TIM1 CKD=/2 deadtime calculation
    ioc_f4 = tmp_path / "f4_can2.ioc"
    ioc_f4.write_text(
        """
Mcu.Name=STM32F407VGTx
Mcu.Family=STM32F4
RCC.SYSCLKFreq_VALUE=168000000
RCC.HCLKFreq_Value=168000000
RCC.APB1Freq_Value=42000000
RCC.APB2Freq_Value=84000000
RCC.APB2TimFreq_Value=168000000
PA8.Signal=TIM1_CH1
PB13.Signal=TIM1_CH1N
TIM1.DeadTime=0
TIM1.ClockDivision=TIM_CLOCKDIVISION_DIV2
CAN2.Prescaler=6
CAN2.BS1=CAN_BS1_11TQ
CAN2.BS2=CAN_BS2_2TQ
CAN2.SJW=CAN_SJW_3TQ
""",
        encoding="utf-8",
    )
    rep_f4 = audit_project(ioc_f4, lang="en")
    codes_f4 = {f["code"] for f in rep_f4["findings"]}
    assert "CAN_SJW_EXCEEDS_TS2" in codes_f4
    tim_f = next(f for f in rep_f4["findings"] if f["code"] == "TIM_SHOOT_THROUGH_ZERO_DEADTIME")
    assert "CKD=/2" in tim_f["detail"]

    # 2. STM32H7 with I2C1 must NOT falsely trigger STM32F4 Errata §2.1.13!
    ioc_h7 = tmp_path / "h7_i2c1.ioc"
    ioc_h7.write_text(
        """
Mcu.Name=STM32H743VITx
Mcu.Family=STM32H7
RCC.SYSCLKFreq_VALUE=480000000
RCC.HCLKFreq_Value=240000000
RCC.APB1Freq_Value=120000000
RCC.APB2Freq_Value=120000000
I2C1.Timing=0x10707DBC
""",
        encoding="utf-8",
    )
    idx = ManualIndex(tmp_path / "errata_idx.sqlite")
    try:
        idx.index_pdf(DEMO_DIR / "docs" / "ES0182_STM32F407_Errata.pdf")
        rep_h7 = audit_project(ioc_h7, manual_index=idx, lang="en")
        codes_h7 = {f["code"] for f in rep_h7["findings"]}
        assert "ERRATA_I2C1_BUSY" not in codes_h7
    finally:
        idx.close()


def test_svd_cluster_dim_and_alpha_dimindex(tmp_path: Path) -> None:
    svd_xml = """<device>
  <name>STM32H7_TEST</name>
  <peripherals>
    <peripheral>
      <name>DMA1</name>
      <baseAddress>0x40020000</baseAddress>
      <registers>
        <cluster>
          <name>ST%s</name>
          <dim>2</dim>
          <dimIncrement>0x18</dimIncrement>
          <dimIndex>0-1</dimIndex>
          <addressOffset>0x10</addressOffset>
          <register>
            <name>CR</name>
            <addressOffset>0x0</addressOffset>
          </register>
          <register>
            <name>NDTR</name>
            <addressOffset>0x4</addressOffset>
          </register>
        </cluster>
        <register>
          <name>FLAG%s</name>
          <dim>3</dim>
          <dimIncrement>4</dimIncrement>
          <dimIndex>A-C</dimIndex>
          <addressOffset>0x100</addressOffset>
        </register>
      </registers>
    </peripheral>
  </peripherals>
</device>"""
    p = tmp_path / "cluster.svd"
    p.write_text(svd_xml, encoding="utf-8")
    db = SvdDatabase.from_file(p)
    regs = db.peripherals["DMA1"].registers
    assert regs["ST0_CR"].absolute_address == 0x40020010
    assert regs["ST1_CR"].absolute_address == 0x40020028
    assert regs["ST1_NDTR"].absolute_address == 0x4002002C
    assert {"FLAGA", "FLAGB", "FLAGC"}.issubset(regs.keys())


def test_encrypted_pdf_rejected_cleanly(tmp_path: Path) -> None:
    enc_pdf = tmp_path / "secret.pdf"
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 50), "Top Secret")
    doc.save(
        str(enc_pdf),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="pw123",
        owner_pw="owner123",
    )
    doc.close()

    idx = ManualIndex(tmp_path / "idx.sqlite")
    try:
        with pytest.raises(ValueError, match="encrypted|password"):
            idx.index_pdf(enc_pdf)
    finally:
        idx.close()


def test_local_viewer_server_auth_rpc_and_live_push(tmp_path: Path) -> None:
    reg = WorkspaceRegistry(data_dir=tmp_path / "data", demo_dir=DEMO_DIR)
    reg.ensure_bootstrapped()
    srv = McpDocsServer(registry=reg, default_lang="zh")
    bridge = LocalViewerServer(srv, host="127.0.0.1", port=0, lang="zh")
    url = bridge.start(open_browser=False)
    try:
        # 1. Host shell and /frame serve cleanly
        shell_html = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
        assert "viewer-frame" in shell_html
        frame_html = urllib.request.urlopen(url + "frame", timeout=5).read().decode("utf-8")
        assert "MCU Manual Viewer" in frame_html

        # 2. /rpc rejects missing token with HTTP 403
        bad_req = urllib.request.Request(
            url + "rpc",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "app_list_docs", "arguments": {}}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(bad_req, timeout=5)
        assert exc_info.value.code == 403

        # 3. /rpc succeeds with X-MCU-Token
        good_req = urllib.request.Request(
            url + "rpc",
            data=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "app_list_docs", "arguments": {}}}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-MCU-Token": bridge.token},
            method="POST",
        )
        rpc_resp = json.loads(urllib.request.urlopen(good_req, timeout=5).read().decode("utf-8"))
        assert len(rpc_resp["result"]["structuredContent"]["docs"]) >= 2

        # 4. Live push -> /poll delivers updated viewer_state
        bridge.push_viewer_state({"doc_id": "RM0090_STM32F407_Excerpt", "page": 3})
        poll_req = urllib.request.Request(url + "poll?since=0", headers={"X-MCU-Token": bridge.token})
        poll_resp = json.loads(urllib.request.urlopen(poll_req, timeout=5).read().decode("utf-8"))
        assert poll_resp["seq"] == 1
        assert poll_resp["viewer_state"]["page"] == 3
    finally:
        bridge.stop()
        reg.close()


def test_deepseek_harness_multiturn_reasoning_and_live_viewer_sync(tmp_path: Path) -> None:
    tools = build_deepseek_tools()
    tool_names = {t["function"]["name"] for t in tools}
    assert {"search_manual", "calc_peripheral_timing", "decode_fault_registers", "audit_project"}.issubset(tool_names)
    assert "app_render_page" not in tool_names  # app-only UI tools must never leak to LLM

    reg = WorkspaceRegistry(data_dir=tmp_path / "data", demo_dir=DEMO_DIR)
    reg.ensure_bootstrapped()
    srv = McpDocsServer(registry=reg, default_lang="zh")
    bridge = LocalViewerServer(srv, host="127.0.0.1", port=0, lang="zh")
    bridge.start(open_browser=False)

    sent_payloads: list[dict] = []

    def fake_deepseek_post(url: str, headers: dict, payload: dict) -> dict:
        sent_payloads.append(json.loads(json.dumps(payload)))
        if len(sent_payloads) == 1:
            return {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "reasoning_content": "Need deterministic DTG math and RM0090 citation.",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "calc_peripheral_timing",
                                        "arguments": json.dumps({"mode": "tim_deadtime", "clk_mhz": 168, "target_ns": 200}),
                                    },
                                },
                                {
                                    "id": "call_2",
                                    "type": "function",
                                    "function": {
                                        "name": "search_manual",
                                        "arguments": json.dumps({"query": "死区时间 DTG", "lang": "zh"}),
                                    },
                                },
                            ],
                        }
                    }
                ]
            }
        return {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "在 168 MHz 下 200ns 死区应配置 DTG=0x22（实际 202.38 ns），见 [RM0090_STM32F407_ZH_Excerpt §17.4.18, P.3]。",
                    }
                }
            ],
            "usage": {"total_tokens": 320},
        }

    try:
        harness = DeepSeekHarness(
            mcp_server=srv,
            api_key="sk-test",
            model="deepseek-reasoner",
            lang="zh",
            viewer_bridge=bridge,
            http_post=fake_deepseek_post,
        )
        out = harness.run_turn("168MHz 下 200ns 死区 DTG 怎么配？")
        assert "0x22" in out["answer"]
        assert len(out["tool_calls"]) == 2
        # DeepSeek-R1 reasoning_content MUST be preserved in 2nd turn's assistant message
        asst_msgs = [m for m in sent_payloads[1]["messages"] if m["role"] == "assistant"]
        assert asst_msgs and asst_msgs[0]["reasoning_content"] == "Need deterministic DTG math and RM0090 citation."
        # Viewer bridge received live highlight from search_manual!
        assert bridge._push_seq >= 1
        assert bridge._latest_viewer_state is not None
    finally:
        bridge.stop()
        reg.close()


def test_codex_vscode_deepseek_installers_and_vscode_bundle(tmp_path: Path) -> None:
    # 1. Codex installer preserves existing TOML sections and installs skills idempotently
    codex_home = tmp_path / ".codex"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text('model = "o3"\n\n[mcp_servers.other]\ncommand = "foo"\n', encoding="utf-8")
    r_codex = install_codex(workspace=tmp_path, codex_home=codex_home, lang="zh", use_uvx=False)
    toml_txt = (codex_home / "config.toml").read_text(encoding="utf-8")
    assert 'model = "o3"' in toml_txt
    assert "[mcp_servers.other]" in toml_txt
    assert "[mcp_servers.mcu_docs_mcp]" in toml_txt
    assert len(r_codex["skills_installed"]) == 4

    # Idempotent 2nd run does not duplicate [mcp_servers.mcu_docs_mcp]
    install_codex(workspace=tmp_path, codex_home=codex_home, lang="en", use_uvx=True)
    toml_txt2 = (codex_home / "config.toml").read_text(encoding="utf-8")
    assert toml_txt2.count("[mcp_servers.mcu_docs_mcp]") == 1

    # 2. VS Code installer merges .vscode/mcp.json cleanly
    ws = tmp_path / "fw_repo"
    (ws / ".vscode").mkdir(parents=True)
    (ws / ".vscode" / "mcp.json").write_text(json.dumps({"servers": {"existing": {"command": "bar"}}}), encoding="utf-8")
    r_vsc = install_vscode(workspace=ws, lang="zh", use_uvx=False)
    mcp_cfg = json.loads((ws / ".vscode" / "mcp.json").read_text(encoding="utf-8"))
    assert "existing" in mcp_cfg["servers"]
    assert "mcu_docs_mcp" in mcp_cfg["servers"]
    assert mcp_cfg["servers"]["mcu_docs_mcp"]["type"] == "stdio"
    assert (ws / ".github" / "copilot-instructions.md").exists()
    assert r_vsc["copilot_instructions_created"] is True

    # 3. DeepSeek Harness (dsh) Desktop installer preserves existing cordis.patch.yml, skips node_modules, & installs 4 skills
    dsh_home = tmp_path / ".dsh"
    web_prof = dsh_home / "profiles" / "web"
    web_prof.mkdir(parents=True)
    (dsh_home / "profiles" / "node_modules").mkdir(parents=True)
    (web_prof / "cordis.patch.yml").write_text(
        "- insert:\n  - id: mcp-other\n    name: '@deepseek-ai/dsh-mcp-client'\n    config:\n      serverName: other\n",
        encoding="utf-8",
    )
    r_dsh = install_deepseek_harness(workspace=tmp_path, dsh_home=dsh_home, lang="zh", use_uvx=True)
    assert all("node_modules" not in p for p in r_dsh["config_paths"])
    patch_txt = (web_prof / "cordis.patch.yml").read_text(encoding="utf-8")
    assert "id: mcp-other" in patch_txt
    assert "id: mcp-mcu-docs" in patch_txt
    assert "@deepseek-ai/dsh-mcp-client" in patch_txt
    assert len(r_dsh["skills_installed"]) == 4
    assert (dsh_home / "skills" / "manual-deep-locator" / "SKILL.md").exists()
    assert (web_prof / "cordis.patch.yml.bak").exists()

    # Idempotent 2nd run does not duplicate mcp-mcu-docs
    install_deepseek_harness(workspace=tmp_path, dsh_home=dsh_home, lang="en", use_uvx=False)
    patch_txt2 = (web_prof / "cordis.patch.yml").read_text(encoding="utf-8")
    assert patch_txt2.count("id: mcp-mcu-docs") == 1
    assert "id: mcp-other" in patch_txt2

    # DeepSeek config export
    ds_cfg = export_deepseek_config()
    assert ds_cfg["tools_count"] >= 10
    assert ds_cfg["dsh_plugin"] == "@deepseek-ai/dsh-mcp-client"

    # 4. Built VS Code extension bundle exists and exports activate/deactivate
    ext_bundle = ROOT / "vscode-extension" / "dist" / "extension.js"
    assert ext_bundle.exists()
    bundle_txt = ext_bundle.read_text(encoding="utf-8")
    assert "ManualViewerPanel" in bundle_txt
    assert "McpStdioClient" in bundle_txt
    assert "mcuDocs.auditIoc" in bundle_txt


def test_app_copy_to_clipboard_tool_roundtrip(tmp_path: Path) -> None:
    """Verify app_copy_to_clipboard MCP tool works end-to-end and roundtrips Unicode text on Windows."""
    import sys
    from mcu_docs_mcp.clipboard import _read_windows, copy_to_os_clipboard

    reg = WorkspaceRegistry(data_dir=tmp_path / "data", demo_dir=DEMO_DIR)
    srv = McpDocsServer(registry=reg)
    sample = "[RM0090_STM32F407_ZH_Excerpt §17.4.18, P.3, L.6] 位 7:0 DTG[7:0]：死区发生器配置"
    previous_clip = _read_windows() if sys.platform == "win32" else None
    try:
        r = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {"name": "app_copy_to_clipboard", "arguments": {"text": sample}},
            }
        )
        assert r["result"].get("isError") is not True
        sc = r["result"]["structuredContent"]
        assert sc["length"] == len(sample)
        if sys.platform == "win32":
            assert sc["ok"] is True
            assert sc["backend"] == "win32"
            assert _read_windows() == sample
    finally:
        if sys.platform == "win32" and previous_clip is not None:
            copy_to_os_clipboard(previous_clip)
        reg.close()

