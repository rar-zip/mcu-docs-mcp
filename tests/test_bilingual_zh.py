"""Tests for Chinese (zh-CN) PDF CJK FTS5 search, bilingual diff/audit, CLI, and MCP server."""

import json
import os
from pathlib import Path
import subprocess
import sys

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.cli import main as cli_main
from mcu_docs_mcp.i18n import has_cjk, resolve_lang
from mcu_docs_mcp.ioc_parser import parse_ioc_file
from mcu_docs_mcp.pdf_index import ManualIndex
from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.semantic_diff import diff_ioc, diff_uvprojx, format_diff_markdown
from mcu_docs_mcp.svd_index import SvdDatabase
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "examples" / "stm32f407_motor_drive"


def test_cjk_detection_and_resolve_lang(monkeypatch):
    monkeypatch.delenv("MCU_DOCS_LANG", raising=False)
    assert has_cjk("死区时间 DTG")
    assert not has_cjk("TIM1_BDTR DTG")
    assert resolve_lang(None, query_hint="死区时间") == "zh"
    assert resolve_lang("zh") == "zh"
    assert resolve_lang("en", query_hint="死区时间") == "en"


def test_chinese_pdf_cjk_fts5_search(tmp_path: Path):
    idx = ManualIndex(tmp_path / "zh_manual.sqlite")
    try:
        res = idx.index_pdf(DEMO_DIR / "docs" / "RM0090_STM32F407_ZH_Excerpt.pdf")
        assert res["page_count"] == 4
        assert res["line_count"] > 15

        hits_dt = idx.search("死区时间", limit=3)
        assert hits_dt
        assert hits_dt[0].doc_id == "RM0090_STM32F407_ZH_Excerpt"

        hits_reg = idx.search("刹车和死区寄存器", limit=2)
        assert hits_reg
        assert hits_reg[0].page == 3
        assert hits_reg[0].section_num == "17.4.18"

        hits_spi = idx.search("片选关闭", limit=2)
        assert hits_spi
        assert hits_spi[0].page == 4
    finally:
        idx.close()


def test_bilingual_zh_diff_and_audit(tmp_path: Path, capsys):
    ioc_v1 = parse_ioc_file(DEMO_DIR / "motor_ctrl_v1.ioc")
    ioc_v2 = parse_ioc_file(DEMO_DIR / "motor_ctrl_v2.ioc")
    uv_v1 = parse_uvprojx_file(DEMO_DIR / "motor_ctrl_v1.uvprojx")
    uv_v2 = parse_uvprojx_file(DEMO_DIR / "motor_ctrl_v2.uvprojx")

    d_ioc = diff_ioc(ioc_v1, ioc_v2, lang="zh")
    d_uv = diff_uvprojx(uv_v1, uv_v2, after_ioc=ioc_v2, lang="zh")
    md = format_diff_markdown(d_ioc, d_uv, lang="zh")
    assert "## MCU 硬件配置语义对比报告" in md
    assert "### 衍生硬件影响预警" in md
    assert "引脚分配变更" in md
    assert "丢失的源文件" in md

    idx = ManualIndex(tmp_path / "zh_audit.sqlite")
    try:
        idx.index_pdf(DEMO_DIR / "docs" / "RM0090_STM32F407_ZH_Excerpt.pdf")
        idx.index_pdf(DEMO_DIR / "docs" / "ES0182_STM32F407_Errata.pdf")
        svd = SvdDatabase.from_file(DEMO_DIR / "svd" / "STM32F407_demo.svd")
        pins = PinDatabase.from_xml(DEMO_DIR / "pin_db" / "STM32F407VGTx_pins.xml")
        report = audit_project(
            DEMO_DIR / "motor_ctrl_v2.ioc",
            DEMO_DIR / "motor_ctrl_v2.uvprojx",
            svd_db=svd,
            pin_db=pins,
            manual_index=idx,
            lang="zh",
        )
        assert report["critical_count"] >= 2
        assert any("炸管风险" in f["title"] for f in report["findings"])
        assert report["primary_citation"]["doc_id"] == "RM0090_STM32F407_ZH_Excerpt"
    finally:
        idx.close()

    rc = cli_main(
        [
            "--lang",
            "zh",
            "--data-dir",
            str(tmp_path / "cli_data"),
            "--demo-dir",
            str(DEMO_DIR),
            "audit",
            str(DEMO_DIR / "motor_ctrl_v2.ioc"),
            "--uvprojx",
            str(DEMO_DIR / "motor_ctrl_v2.uvprojx"),
        ]
    )
    assert rc == 0
    captured = capsys.readouterr().out
    assert "芯片型号: STM32F407VGTx" in captured
    assert "RM0090_STM32F407_ZH_Excerpt" in captured


def test_mcp_server_cjk_auto_zh(tmp_path: Path):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "mcu_docs_mcp.mcp_server",
            "--data-dir",
            str(tmp_path),
            "--demo-dir",
            str(DEMO_DIR),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        for req in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "search_manual", "arguments": {"query": "死区时间 DTG"}},
            },
        ]:
            proc.stdin.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
            proc.stdin.flush()
            resp = json.loads(proc.stdout.readline().decode("utf-8"))
        sc = resp["result"]["structuredContent"]
        assert sc["viewer_state"]["lang"] == "zh"
        assert sc["hits"][0]["doc_id"] == "RM0090_STM32F407_ZH_Excerpt"
        assert "共找到" in resp["result"]["content"][0]["text"]
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=5)
