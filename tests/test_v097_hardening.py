"""Regression tests for v0.9.7 security, validation, and reliability fixes (MCU-01..MCU-15)."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess

import pymupdf
import pytest

from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.pdf_index import is_protected_system_path
from mcu_docs_mcp.web_viewer import _build_host_shell_html
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


def _make_tiny_pdf(path: Path, text: str = "TIM1_BDTR DTG dead-time register") -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), text)
    doc.save(str(path))
    doc.close()


def _make_server(tmp_path: Path) -> McpDocsServer:
    pdf_path = tmp_path / "RM_DEMO.pdf"
    _make_tiny_pdf(pdf_path)
    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=tmp_path)
    reg.ensure_bootstrapped()
    reg.index.index_pdf(pdf_path, doc_id="RM_DEMO")
    return McpDocsServer(registry=reg, default_lang="zh")


def test_mcu01_mcu02_strict_doc_id_no_silent_fallback(tmp_path: Path) -> None:
    srv = _make_server(tmp_path)
    try:
        # MCU-01: app_render_page must return isError=True for non-existent doc_id
        r1 = srv._call_tool("app_render_page", {"doc_id": "NON_EXISTENT_DOC_123", "page": 2})
        assert r1.get("isError") is True
        assert "NON_EXISTENT_DOC_123" in r1["content"][0]["text"]

        # MCU-02: open_manual_viewer must NEVER silently fall back to another indexed doc
        r2 = srv._call_tool("open_manual_viewer", {"doc_id": "../../../../Windows/win.ini", "page": 1})
        assert r2.get("isError") is True
        assert "viewer_state" not in (r2.get("structuredContent") or {})

        # Valid doc_id must still succeed normally
        r3 = srv._call_tool("app_render_page", {"doc_id": "RM_DEMO", "page": 1})
        assert not r3.get("isError")
        assert r3["structuredContent"]["viewer_state"]["doc_id"] == "RM_DEMO"
    finally:
        srv.registry.close()


def test_mcu04_mcu15_protected_paths_and_bounded_directory_index(tmp_path: Path) -> None:
    srv = _make_server(tmp_path)
    try:
        # Root drive / protected OS directories must be rejected immediately
        root_target = "C:\\" if os.name == "nt" else "/"
        assert is_protected_system_path(root_target) is True
        r_root = srv._call_tool("index_pdf_manual", {"path": root_target})
        assert r_root.get("isError") is True
        assert "not allowed" in r_root["content"][0]["text"].lower()

        if os.name == "nt":
            sam_path = r"C:\Windows\System32\config\SAM"
            assert is_protected_system_path(sam_path) is True
            r_sam = srv._call_tool("index_pdf_manual", {"path": sam_path})
            assert r_sam.get("isError") is True
            assert "WinError" not in r_sam["content"][0]["text"]

        # Deep directory beyond max_depth must be pruned
        deep = tmp_path / "a" / "b" / "c" / "d" / "e" / "f"
        deep.mkdir(parents=True)
        _make_tiny_pdf(deep / "too_deep.pdf", "deep text")
        shallow_dir = tmp_path / "a"
        _make_tiny_pdf(shallow_dir / "ok_shallow.pdf", "shallow text")

        res = srv.registry.index.index_directory(shallow_dir, recursive=True, max_depth=2, max_files=5)
        doc_ids = {d["doc_id"] for d in res["indexed"] + res["cached"]}
        assert "ok_shallow" in doc_ids
        assert "too_deep" not in doc_ids
    finally:
        srv.registry.close()


def test_mcu09_long_query_rejected_cleanly(tmp_path: Path) -> None:
    srv = _make_server(tmp_path)
    try:
        huge = "A" * 200_000
        res = srv._call_tool("search_manual", {"query": huge})
        assert res.get("isError") is True
        txt = res["content"][0]["text"]
        assert "LIKE or GLOB" not in txt
        assert "max length" in txt.lower()
    finally:
        srv.registry.close()


def test_mcu10_strict_argument_type_validation(tmp_path: Path) -> None:
    srv = _make_server(tmp_path)
    try:
        r1 = srv._call_tool("calc_peripheral_timing", {"mode": "tim_deadtime", "clk_mhz": "170MHz", "target_ns": 500})
        assert r1.get("isError") is True
        assert "could not convert" not in r1["content"][0]["text"]
        assert "clk_mhz" in r1["content"][0]["text"]

        r2 = srv._call_tool("calc_peripheral_timing", {"mode": 123, "clk_mhz": {"a": 1}, "target_ns": [1, 2]})
        assert r2.get("isError") is True
        assert "float() argument" not in r2["content"][0]["text"]

        r3 = srv._call_tool("index_pdf_manual", {"path": {"toString": "x"}})
        assert r3.get("isError") is True
        assert "os.PathLike" not in r3["content"][0]["text"]

        r4 = srv._call_tool("open_manual_viewer", {"doc_id": "RM_DEMO", "page": "3"})
        assert r4.get("isError") is True
        assert "integer" in r4["content"][0]["text"].lower()
    finally:
        srv.registry.close()


def test_mcu11_diff_project_configs_input_validation(tmp_path: Path) -> None:
    srv = _make_server(tmp_path)
    try:
        # Empty args must fail
        r_empty = srv._call_tool("diff_project_configs", {})
        assert r_empty.get("isError") is True
        assert "## MCU Configuration Semantic Diff" not in r_empty["content"][0]["text"]

        # Half pair must fail
        fake_ioc = tmp_path / "a.ioc"
        fake_ioc.write_text("Mcu.Name=STM32F407VGTx\n", encoding="utf-8")
        r_half = srv._call_tool("diff_project_configs", {"ioc_before": str(fake_ioc)})
        assert r_half.get("isError") is True

        # Non-ioc extension (e.g. .ini / .pdf) must fail
        fake_ini = tmp_path / "win.ini"
        fake_ini.write_text("[fonts]\na=b\n", encoding="utf-8")
        r_ext = srv._call_tool("diff_project_configs", {"ioc_before": str(fake_ini), "ioc_after": str(fake_ini)})
        assert r_ext.get("isError") is True

        # Bogus .ioc without CubeMX keys must fail
        bogus1 = tmp_path / "bogus1.ioc"
        bogus2 = tmp_path / "bogus2.ioc"
        bogus1.write_text("hello=world\n", encoding="utf-8")
        bogus2.write_text("hello=world2\n", encoding="utf-8")
        r_bogus = srv._call_tool("diff_project_configs", {"ioc_before": str(bogus1), "ioc_after": str(bogus2)})
        assert r_bogus.get("isError") is True
    finally:
        srv.registry.close()


def test_web_viewer_inline_script_valid_js_syntax() -> None:
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("node not available")
    html = _build_host_shell_html("tok123", "zh-CN", "MCU Viewer")
    scripts = re.findall(r"<script[^>]*>([\s\S]*?)</script>", html, flags=re.IGNORECASE)
    assert len(scripts) >= 1
    for script in scripts:
        proc = subprocess.run(
            [node_bin, "-e", "const vm = require('node:vm'); let s = ''; process.stdin.on('data', d => s += d); process.stdin.on('end', () => new vm.Script(s));"],
            input=script,
            text=True,
            capture_output=True,
            timeout=10,
        )
        assert proc.returncode == 0, f"Invalid inline JS in web_viewer.py: {proc.stderr}"
