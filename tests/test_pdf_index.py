"""Tests for PyMuPDF TOC + line bbox SQLite FTS5 manual indexing and rendering."""

from pathlib import Path

from mcu_docs_mcp.pdf_index import ManualIndex

DEMO_DOCS = Path(__file__).resolve().parents[1] / "examples" / "stm32f407_motor_drive" / "docs"


def test_pdf_index_search_and_render(tmp_path: Path):
    db_path = tmp_path / "manual.sqlite"
    idx = ManualIndex(db_path)
    try:
        res_rm = idx.index_pdf(DEMO_DOCS / "RM0090_STM32F407_Excerpt.pdf")
        res_es = idx.index_pdf(DEMO_DOCS / "ES0182_STM32F407_Errata.pdf")
        assert res_rm["page_count"] == 6
        assert res_rm["line_count"] > 20
        assert res_es["page_count"] == 3

        # Re-indexing unchanged file uses sha256 cache
        res_cached = idx.index_pdf(DEMO_DOCS / "RM0090_STM32F407_Excerpt.pdf")
        assert res_cached["status"] == "cached"

        # FTS5 punctuation-safe lookup on TIMx_BDTR DTG[7:0]
        hits = idx.search("TIMx_BDTR DTG[7:0] dead-time", limit=3)
        assert hits
        top = hits[0]
        assert top.doc_id == "RM0090_STM32F407_Excerpt"
        assert top.page == 3
        assert top.section_num == "17.4.18"
        assert 0.0 <= top.bbox["nx0"] < 1.0
        assert 0.0 <= top.bbox["ny0"] < 1.0
        assert "P.3" in top.citation

        # Errata lookup
        err_hits = idx.search("I2C1 BUSY SWRST", limit=2)
        assert err_hits
        assert err_hits[0].doc_id == "ES0182_STM32F407_Errata"
        assert err_hits[0].section_num == "2.1.13"

        # Fast PNG page slice rendering
        rendered = idx.render_page("RM0090_STM32F407_Excerpt", page=3, highlight_lines=[top.line_no], dpi=120)
        assert rendered["image_data_url"].startswith("data:image/png;base64,")
        assert len(rendered["image_data_url"]) < 500_000
        assert len(rendered["highlights"]) == 1
        assert rendered["highlights"][0]["line_no"] == top.line_no
        assert len(rendered["lines"]) > 5
    finally:
        idx.close()
