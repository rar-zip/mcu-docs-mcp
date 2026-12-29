"""Tests for multi-document viewer import, cross-doc search, dynamic DPI zoom, and indexing optimizations."""

from __future__ import annotations

import base64
from pathlib import Path

import pymupdf
import pytest

from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.pdf_index import ManualIndex
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


DEMO_DIR = Path(__file__).resolve().parents[1] / "examples" / "stm32f407_motor_drive"


def _make_sample_pdf(path: Path, title: str, lines: list[str]) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((48, 82), title, fontsize=14, fontname="helv")
    y = 118
    for ln in lines:
        page.insert_text((48, y), ln, fontsize=10, fontname="helv")
        y += 18
    doc.set_toc([[1, title, 1, 70]])
    doc.save(str(path))
    doc.close()
    return path


def test_chunked_pdf_upload_cross_doc_search_and_delete(tmp_path: Path) -> None:
    """Viewer chunked upload saves to manuals/, indexes immediately, searches across docs, and deletes cleanly."""
    src_pdf = _make_sample_pdf(
        tmp_path / "MPU6050_Datasheet.pdf",
        "4.21 WHO_AM_I Register (0x75)",
        [
            "Register 117 (0x75) WHO_AM_I contains the 6-bit I2C address of the MPU-6050.",
            "The default reset value of WHO_AM_I is 0x68 when AD0 pin is pulled low.",
        ],
    )
    raw = src_pdf.read_bytes()
    mid = len(raw) // 2
    chunks = [raw[:mid], raw[mid:]]

    reg = WorkspaceRegistry(data_dir=tmp_path / "data", demo_dir=DEMO_DIR)
    srv = McpDocsServer(registry=reg)
    try:
        # Chunk 0 -> chunk_ok
        r0 = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "app_import_pdf_chunk",
                    "arguments": {
                        "filename": "MPU6050_Datasheet.pdf",
                        "chunk_b64": base64.b64encode(chunks[0]).decode("ascii"),
                        "chunk_index": 0,
                        "total_chunks": 2,
                        "upload_id": "test_up_1",
                    },
                },
            }
        )
        assert r0["result"].get("isError") is not True
        assert r0["result"]["structuredContent"]["import_result"]["status"] == "chunk_ok"

        # Chunk 1 -> indexed + viewer_state returned
        r1 = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "app_import_pdf_chunk",
                    "arguments": {
                        "filename": "MPU6050_Datasheet.pdf",
                        "chunk_b64": base64.b64encode(chunks[1]).decode("ascii"),
                        "chunk_index": 1,
                        "total_chunks": 2,
                        "upload_id": "test_up_1",
                    },
                },
            }
        )
        sc1 = r1["result"]["structuredContent"]
        assert sc1["import_result"]["status"] == "indexed"
        assert sc1["viewer_state"]["doc_id"] == "MPU6050_Datasheet"

        # Cross-document search (doc_id=None) finds the newly uploaded sensor datasheet alongside STM32 manuals
        r_search = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "app_search_in_doc",
                    "arguments": {"query": "WHO_AM_I 0x68", "doc_id": None, "limit": 10},
                },
            }
        )
        vs = r_search["result"]["structuredContent"]["viewer_state"]
        assert vs["doc_id"] == "MPU6050_Datasheet"
        assert any(h["doc_id"] == "MPU6050_Datasheet" for h in vs["hits"])

        # Dynamic DPI rendering for Ctrl+wheel zoom HD upgrade
        r_hd = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "app_render_page",
                    "arguments": {"doc_id": "MPU6050_Datasheet", "page": 1, "dpi": 225, "include_toc": False},
                },
            }
        )
        hd_vs = r_hd["result"]["structuredContent"]["viewer_state"]
        assert hd_vs["dpi"] == 225
        assert hd_vs["width_px"] > vs["width_px"]

        # Reject invalid non-PDF upload gracefully
        r_bad = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "app_import_pdf_chunk",
                    "arguments": {
                        "filename": "fake.pdf",
                        "chunk_b64": base64.b64encode(b"NOT_A_PDF_FILE").decode("ascii"),
                        "chunk_index": 0,
                        "total_chunks": 1,
                    },
                },
            }
        )
        assert r_bad["result"]["isError"] is True

        # Delete document removes it cleanly from index
        r_del = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "app_delete_doc", "arguments": {"doc_id": "MPU6050_Datasheet"}},
            }
        )
        assert r_del["result"]["structuredContent"]["removed"] is True
        assert all(d["doc_id"] != "MPU6050_Datasheet" for d in r_del["result"]["structuredContent"]["docs"])
    finally:
        reg.close()


def test_folder_path_import_quoted_windows_path_and_rescan(tmp_path: Path) -> None:
    """Supports batch folder import, Windows Copy-as-path quoted strings, and workspace rescan."""
    folder = tmp_path / "my_manuals"
    folder.mkdir()
    _make_sample_pdf(
        folder / "W25Q128_Flash.pdf",
        "6.2 JEDEC ID Instruction (9Fh)",
        ["Sending command 0x9F returns Manufacturer ID 0xEF and Device ID 0x4018."],
    )
    _make_sample_pdf(
        folder / "TMC2209_Driver.pdf",
        "5.1 StealthChop2 Chopper Control",
        ["IHOLD_IRUN register controls stepper motor run and standstill current."],
    )

    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=tmp_path)
    srv = McpDocsServer(registry=reg)
    try:
        # Import entire folder with Windows-style surrounding double quotes
        r_imp = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "app_import_path", "arguments": {"path": f'"{folder}"'}},
            }
        )
        sc = r_imp["result"]["structuredContent"]
        assert sc["import_result"]["mode"] == "directory"
        assert sc["import_result"]["total_processed"] == 2
        doc_ids = {d["doc_id"] for d in sc["docs"]}
        assert {"W25Q128_Flash", "TMC2209_Driver"}.issubset(doc_ids)

        # Add a 3rd PDF later and trigger app_rescan_workspace
        _make_sample_pdf(
            folder / "ADS1256_ADC.pdf",
            "8.3 DRDY Data Ready Output",
            ["DRDY transitions low when a new 24-bit conversion result is ready."],
        )
        r_scan = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "app_rescan_workspace", "arguments": {}},
            }
        )
        scan_sc = r_scan["result"]["structuredContent"]
        assert any(d["doc_id"] == "ADS1256_ADC" for d in scan_sc["docs"])
    finally:
        reg.close()


def test_pdf_index_fast_summaries_and_dpi_clamp(tmp_path: Path) -> None:
    pdf_path = _make_sample_pdf(
        tmp_path / "fast.pdf",
        "1.1 Fast Index",
        ["CAN_BTR prescaler formula check."],
    )
    idx = ManualIndex(tmp_path / "idx.sqlite")
    try:
        idx.index_pdf(pdf_path)
        summaries = idx.list_document_summaries()
        assert len(summaries) == 1
        assert "toc" not in summaries[0]
        assert summaries[0]["doc_id"] == "fast"

        # DPI clamped safely to [72, 260]
        r_lo = idx.render_page("fast", 1, dpi=10)
        r_hi = idx.render_page("fast", 1, dpi=999)
        assert r_lo["dpi"] == 72
        assert r_hi["dpi"] == 260
        assert r_hi["width_px"] > r_lo["width_px"]

        # Page lines LRU cache hit returns identical lines
        l1 = idx.get_page_lines("fast", 1)
        l2 = idx.get_page_lines("fast", 1)
        assert l1 == l2

        # Delete non-existent returns False cleanly
        assert idx.delete_document("does_not_exist") is False
        assert idx.delete_document("fast") is True
        assert idx.list_document_summaries() == []
    finally:
        idx.close()


def test_built_viewer_html_contains_zoom_and_import_controls() -> None:
    viewer_html = (
        Path(__file__).resolve().parents[1] / "src" / "mcu_docs_mcp" / "static" / "viewer.html"
    ).read_text(encoding="utf-8")
    assert "applyZoomInPlace" in viewer_html or "btn-zoom-in" in viewer_html
    assert "app_import_pdf_chunk" in viewer_html
    assert "btn-choose-pdf" in viewer_html
    assert "mcu-viewer-lang-change" in viewer_html
    assert "btn-scope" in viewer_html
    assert "drop-overlay" in viewer_html
