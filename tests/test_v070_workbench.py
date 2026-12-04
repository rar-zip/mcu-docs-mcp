"""Tests for v0.7.0 workspace status deduplication, viewer backup, right-side TOC, and drag-to-pan."""

from __future__ import annotations

from pathlib import Path

from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


def test_workspace_status_deduplicates_unique_mcus(tmp_path: Path) -> None:
    ws = tmp_path / "fw_proj"
    ws.mkdir()
    ioc_body = "Mcu.Family=STM32F1\nMcu.Name=STM32F103C8Tx\nMcu.UserName=STM32F103C8Tx\n"
    (ws / "a.ioc").write_text(ioc_body, encoding="utf-8")
    (ws / "b.ioc").write_text(ioc_body, encoding="utf-8")
    sub = ws / "board2"
    sub.mkdir()
    (sub / "c.ioc").write_text("Mcu.Family=STM32G4\nMcu.UserName=STM32G474RETx\n", encoding="utf-8")

    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=ws)
    srv = McpDocsServer(registry=reg)
    try:
        resp = srv.handle_request({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "app_workspace_status", "arguments": {"workspace": str(ws)}},
        })
        assert resp is not None
        sc = resp["result"]["structuredContent"]
        assert len(sc["discovered"]["ioc_files"]) == 3
        assert sc["discovered"]["unique_mcus"] == ["STM32F103C8Tx", "STM32G474RETx"]
    finally:
        reg.close()


def test_viewer_html_has_right_toc_and_drag_pan() -> None:
    repo = Path(__file__).resolve().parents[1]
    html = (repo / "src" / "mcu_docs_mcp" / "static" / "viewer.html").read_text(encoding="utf-8")
    assert "border-left: 1px solid" in html
    assert "pannable" in html
    assert "panning" in html
    vp_pos = html.find('id="viewport"')
    aside_pos = html.find('<aside class="sidebar')
    assert vp_pos != -1 and aside_pos != -1 and vp_pos < aside_pos
    assert (repo / "ui" / "backup_v060" / "viewer.html").exists()
