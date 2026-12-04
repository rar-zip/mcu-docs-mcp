"""Tests for v0.9.0 mainstream manual catalog, built-in starter manuals, and DSH Chinese README."""

from __future__ import annotations

from pathlib import Path

from mcu_docs_mcp.manual_catalog import (
    list_starter_pdfs,
    search_manual_catalog,
    seed_starter_manuals,
)
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


def test_manual_catalog_search_and_portals() -> None:
    all_cat = search_manual_catalog()
    assert all_cat["total"] >= 18
    assert all_cat["starter_available"] is True
    assert len(all_cat["portals"]) >= 5

    g4 = search_manual_catalog(query="RM0440")
    assert any(item["id"] == "RM0440" for item in g4["items"])
    assert any("RM0440" in p["resolved_url"] for p in g4["portals"])

    esp = search_manual_catalog(query="ESP32-S3", vendor="Espressif")
    assert len(esp["items"]) >= 1
    assert esp["items"][0]["direct_import"] is True

    gd = search_manual_catalog(query="GD32")
    assert len(gd["items"]) >= 1

    wch = search_manual_catalog(query="CH32V307")
    assert len(wch["items"]) >= 1


def test_starter_manuals_auto_seed_once_and_reload(tmp_path: Path) -> None:
    pdfs = list_starter_pdfs()
    names = {p.name for p in pdfs}
    assert "RM0440_STM32G4_Starter.pdf" in names
    assert "RM0090_STM32F407_ZH_Starter.pdf" in names

    # Simulate a brand-new pip-installed user workspace with no demo_dir and no local PDFs
    empty_ws = tmp_path / "user_ws"
    empty_ws.mkdir()
    data_dir = tmp_path / "data"
    reg = WorkspaceRegistry(data_dir=data_dir, workspace_dir=empty_ws, demo_dir=tmp_path / "nonexistent")
    try:
        reg.ensure_bootstrapped()
        docs = reg.index.list_document_summaries()
        doc_ids = {d["doc_id"] for d in docs}
        assert "RM0440_STM32G4_Starter" in doc_ids
        assert "RM0090_STM32F407_ZH_Starter" in doc_ids

        # Deleting a starter manual should stay deleted across restarts (honors .starter_seeded)
        reg.remove_document("RM0440_STM32G4_Starter")
        assert seed_starter_manuals(reg.index, data_dir, force=False) == []
        assert "RM0440_STM32G4_Starter" not in {d["doc_id"] for d in reg.index.list_document_summaries()}

        # Explicit reload via app_load_starter_pack restores RM0440 and returns highlighted viewer_state
        srv = McpDocsServer(registry=reg, default_lang="zh")
        out = srv._call_tool("app_load_starter_pack", {"lang": "zh"})
        assert not out.get("isError")
        sc = out["structuredContent"]
        assert sc["viewer_state"]["doc_id"] == "RM0440_STM32G4_Starter"
        assert sc["viewer_state"]["page"] == 2
        assert sc["viewer_state"]["highlights"]

        # app_manual_catalog returns structured catalog
        cat_out = srv._call_tool("app_manual_catalog", {"query": "G474"})
        assert not cat_out.get("isError")
        assert any(i["id"] == "RM0440" for i in cat_out["structuredContent"]["items"])
    finally:
        reg.close()


def test_dsh_readme_is_chinese_first() -> None:
    readme = (Path(__file__).resolve().parents[1] / "dsh-plugin" / "README.md").read_text(encoding="utf-8")
    first_300 = readme[:300]
    assert "MCU 芯片手册与硬件审计助手" in first_300
    assert "右侧栏" in readme
    assert "一键更新" in readme
    assert "English Overview" in readme
