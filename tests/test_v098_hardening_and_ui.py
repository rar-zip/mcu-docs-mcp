"""v0.9.8 security hardening, silicon math, MCP protocol budget & UI overhaul regression tests."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import socket
import urllib.error
import urllib.request

import pymupdf
import pytest

from mcu_docs_mcp.calculators import calc_can_bittiming, eval_can_bittiming
from mcu_docs_mcp.manual_catalog import _SafeRedirectHandler, download_pdf_from_url
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.parsing import safe_parse_xml
from mcu_docs_mcp.pdf_index import is_protected_system_path
from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.svd_index import SvdDatabase
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file
from mcu_docs_mcp.web_viewer import LocalViewerServer
from mcu_docs_mcp.workspace_state import WorkspaceRegistry

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_sample_pdf(path: Path, title: str, lines: list[str]) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    page.insert_text((72, y), title, fontsize=14)
    y += 26
    for ln in lines:
        page.insert_text((72, y), ln, fontsize=11)
        y += 18
    doc.set_toc([[1, title, 1]])
    doc.save(str(path))
    doc.close()
    return path


def test_safe_parse_xml_blocks_xxe_doctype_and_oversize(tmp_path: Path) -> None:
    xxe_xml = tmp_path / "evil.uvprojx"
    xxe_xml.write_text(
        '<?xml version="1.0"?>'
        '<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>'
        "<Project><Targets/></Project>",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY"):
        safe_parse_xml(xxe_xml)
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY"):
        parse_uvprojx_file(xxe_xml)
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY"):
        SvdDatabase.from_file(xxe_xml)
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY"):
        PinDatabase.from_xml(xxe_xml)

    big_xml = tmp_path / "big.xml"
    big_xml.write_bytes(b"<root>" + b"A" * 2048 + b"</root>")
    with pytest.raises(ValueError, match="size limit"):
        safe_parse_xml(big_xml, max_bytes=1024)


def test_ssrf_blocks_loopback_rfc1918_dns_and_redirects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Literal non-global targets (alternate loopback, RFC1918, IPv4-mapped IPv6, link-local)
    for bad_url in [
        "http://127.0.0.2/secret.pdf",
        "http://[::ffff:127.0.0.1]/secret.pdf",
        "http://10.0.0.1/internal.pdf",
        "http://192.168.1.1/router.pdf",
        "http://172.16.0.5/lan.pdf",
        "http://localhost.localdomain/a.pdf",
    ]:
        with pytest.raises(ValueError):
            download_pdf_from_url(bad_url, tmp_path / "dl")

    # DNS resolving to loopback (e.g. nip.io / DNS rebinding)
    def fake_getaddrinfo_loopback(host, port, type=0):  # noqa: A002
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo_loopback)
    with pytest.raises(ValueError, match="non-public|loopback"):
        download_pdf_from_url("https://127.0.0.1.nip.io/manual.pdf", tmp_path / "dl")

    # Hex-form IP resolved via socket.getaddrinfo -> 127.0.0.1
    with pytest.raises(ValueError, match="non-public|loopback"):
        download_pdf_from_url("http://0x7f000001/manual.pdf", tmp_path / "dl")

    # Redirect hop to private/loopback IP must be rejected by _SafeRedirectHandler
    handler = _SafeRedirectHandler()
    req = urllib.request.Request("https://example.com/manual.pdf")
    with pytest.raises(ValueError, match="non-public|loopback"):
        handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1:8080/internal.pdf")

    # TUN / Clash fake-ip (198.18.0.0/15) must be allowed for genuine public domains,
    # while literal 198.18.x.x URLs remain rejected
    from mcu_docs_mcp.manual_catalog import _validate_remote_url_target

    def fake_getaddrinfo_tun(host, port, type=0):  # noqa: A002
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.18.0.119", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo_tun)
    _validate_remote_url_target("https://www.ti.com/lit/ds/symlink/drv8323.pdf")
    with pytest.raises(ValueError, match="non-public|loopback"):
        _validate_remote_url_target("http://198.18.0.119/manual.pdf")


def test_can_calculator_fixes() -> None:
    # Verify calc_can_bittiming has no stale undefined clk_khz/target_kbps references and solves cleanly
    import inspect
    import re
    src = inspect.getsource(calc_can_bittiming)
    assert re.search(r"\bclk_khz\b", src) is None
    assert re.search(r"\btarget_kbps\b", src) is None
    solved = calc_can_bittiming(pclk_mhz=42.0, bitrate_kbps=500.0, sjw=1)
    assert solved["status"] == "OK"

    # Booleans rejected for integer CAN parameters
    with pytest.raises(ValueError, match="integer"):
        eval_can_bittiming(42.0, True, 11, 2, 1)  # type: ignore[arg-type]

    # FDCAN NBRP is 9-bit (1..512), so brp > 512 must raise ValueError instead of wrapping
    with pytest.raises(ValueError, match="512"):
        eval_can_bittiming(170.0, 513, 10, 2, 1, is_fdcan=True)

    ok_fd = eval_can_bittiming(170.0, 512, 10, 2, 1, is_fdcan=True)
    assert ok_fd["is_fdcan"] is True
    assert ok_fd["nbtp_hex"].startswith("0x")


def test_protected_system_path_blocks_credential_dirs(tmp_path: Path) -> None:
    for seg in (".ssh", ".aws", ".gnupg", ".kube"):
        p = tmp_path / seg / "secret.pdf"
        assert is_protected_system_path(p) is True


def test_mcp_server_protocol_budget_clamping_and_delete_preservation(tmp_path: Path) -> None:
    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=tmp_path)
    srv = McpDocsServer(registry=reg)
    try:
        # 1. aux_pane entrypoint declares hideFloatingComposer=True, analyze_project drops inline_meta
        tools = {t["name"]: t for t in srv._tool_definitions()}
        aux_eps = tools["open_manual_viewer"]["_meta"]["com.google.antigravity/ui"]["entrypoints"]
        aux = next(ep for ep in aux_eps if ep["type"] == "aux_pane")
        assert aux.get("hideFloatingComposer") is True
        assert "_meta" not in tools["analyze_project"]

        # 2. Empty library (after clearing auto-seeded starter docs) returns structuredContent.empty=True
        reg.ensure_bootstrapped()
        for existing in reg.index.list_document_summaries():
            reg.remove_document(existing["doc_id"], delete_managed_file=False)
        r_empty = srv._call_tool("open_manual_viewer", {})
        assert r_empty["structuredContent"]["empty"] is True
        assert r_empty["structuredContent"]["docs"] == []

        # 3. Index two docs
        p1 = _make_sample_pdf(tmp_path / "DOC_A.pdf", "1.1 Intro", ["TIM1_BDTR DTG dead-time register line."])
        p2 = _make_sample_pdf(tmp_path / "DOC_B.pdf", "2.1 Notes", ["USART_BRR baudrate register line."])
        reg.index.index_pdf(p1, doc_id="DOC_A")
        reg.index.index_pdf(p2, doc_id="DOC_B")

        # 4. Huge line_end clamped safely (<=200) instead of OOM
        r_clamp = srv._call_tool("open_manual_viewer", {"doc_id": "DOC_A", "page": 1, "line_start": 1, "line_end": 10**9})
        assert not r_clamp.get("isError")
        assert r_clamp["structuredContent"]["viewer_state"]["doc_id"] == "DOC_A"

        # 5. Oversized highlight_lines array rejected
        r_hl = srv._call_tool("app_render_page", {"doc_id": "DOC_A", "page": 1, "highlight_lines": list(range(1, 250))})
        assert r_hl.get("isError") is True

        # 6. app_delete_doc preserves active_doc_id when deleting another manual
        r_del = srv._call_tool("app_delete_doc", {"doc_id": "DOC_B", "active_doc_id": "DOC_A", "active_page": 1})
        assert r_del["structuredContent"]["removed"] is True
        assert r_del["structuredContent"]["viewer_state"]["doc_id"] == "DOC_A"

        # 7. budget_for_model truncates giant TOCs (>250) and sets toc_truncated=True
        big_toc = [{"level": 1, "title": f"Sec {i}", "section_num": str(i), "section_title": f"Sec {i}", "breadcrumb": f"Sec {i}", "page": 1} for i in range(300)]
        orig_render = reg.index.render_page

        def patched_render(*args, **kwargs):
            out = orig_render(*args, **kwargs)
            if kwargs.get("include_toc", True):
                out["toc"] = list(big_toc)
            return out

        reg.index.render_page = patched_render  # type: ignore[method-assign]
        budgeted = srv._build_viewer_state(doc_id="DOC_A", page=1, include_toc=True, budget_for_model=True)
        assert budgeted is not None
        assert len(budgeted["toc"]) == 250
        assert budgeted["toc_truncated"] is True
    finally:
        reg.close()


def test_web_viewer_host_origin_and_rpc_allowlist(tmp_path: Path) -> None:
    p1 = _make_sample_pdf(tmp_path / "DOC_W.pdf", "1.1 Title", ["TIM1_BDTR line"])
    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=tmp_path)
    reg.index.index_pdf(p1, doc_id="DOC_W")
    srv = McpDocsServer(registry=reg)
    viewer = LocalViewerServer(mcp_server=srv, host="127.0.0.1", port=0)
    viewer.start(open_browser=False)
    try:
        port = viewer._httpd.server_address[1]

        # 1. DNS rebinding / spoofed Host header rejected with 403
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/", headers={"Host": "evil.attacker.com"})
        resp = conn.getresponse()
        assert resp.status == 403
        conn.close()

        # 2. Cross-site Sec-Fetch-Site rejected
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/", headers={"Host": f"127.0.0.1:{port}", "Sec-Fetch-Site": "cross-site"})
        resp = conn.getresponse()
        assert resp.status == 403
        conn.close()

        # 3. Cross-origin POST rejected even with valid token
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "app_list_docs", "arguments": {}}}).encode("utf-8")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/rpc",
            body=body,
            headers={
                "Host": f"127.0.0.1:{port}",
                "Origin": "https://evil.example",
                "Content-Type": "application/json",
                "X-MCU-Token": viewer.token,
            },
        )
        resp = conn.getresponse()
        assert resp.status == 403
        conn.close()

        # 4. Non-app_* tool rejected on /rpc with 403
        bad_tool = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "audit_project", "arguments": {}}}).encode("utf-8")
        req_bad = urllib.request.Request(
            f"http://127.0.0.1:{port}/rpc",
            data=bad_tool,
            headers={"Content-Type": "application/json", "X-MCU-Token": viewer.token},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req_bad, timeout=5)
        assert exc_info.value.code == 403

        # 5. Legitimate urllib POST /rpc for app_list_docs (no Origin, valid Host + token) succeeds
        req_ok = urllib.request.Request(
            f"http://127.0.0.1:{port}/rpc",
            data=body,
            headers={"Content-Type": "application/json", "X-MCU-Token": viewer.token},
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=5) as ok_resp:
            assert ok_resp.status == 200
            data = json.loads(ok_resp.read().decode("utf-8"))
            assert data["result"]["structuredContent"]["docs"][0]["doc_id"] == "DOC_W"
    finally:
        viewer.stop()
        reg.close()


def test_rebuilt_viewer_html_ui_and_protocol_invariants() -> None:
    viewer_html = (REPO_ROOT / "src" / "mcu_docs_mcp" / "static" / "viewer.html").read_text(encoding="utf-8")
    viewer_ts = (REPO_ROOT / "ui" / "src" / "viewer.ts").read_text(encoding="utf-8")

    # New UI overhaul invariants
    assert "page-jump-input" in viewer_html
    assert 'data-theme="light"' in viewer_html
    assert 'data-theme="dark"' in viewer_html
    assert "com.google.antigravity/ui" in viewer_html
    assert "content: [{ type: \"text\", text: prompt }]" in viewer_ts
    assert "border-left: 1px solid" in viewer_html
    assert viewer_html.find('id="viewport"') < viewer_html.find('<aside class="sidebar')
    assert "design_resource_detail" not in viewer_html
    assert "ST 官网" not in viewer_html


def test_index_pdf_heals_stale_file_path_when_sha256_matches(tmp_path: Path) -> None:
    from mcu_docs_mcp.pdf_index import ManualIndex

    (tmp_path / "old_dir").mkdir()
    (tmp_path / "new_dir").mkdir()
    old_path = _make_sample_pdf(tmp_path / "old_dir" / "RM0440.pdf", "26.4.18 TIMx_BDTR", ["DTG dead-time"])
    new_path = tmp_path / "new_dir" / "RM0440.pdf"
    new_path.write_bytes(old_path.read_bytes())

    idx = ManualIndex(tmp_path / "idx.sqlite")
    try:
        idx.index_pdf(old_path, doc_id="RM0440_Starter")
        old_path.unlink()
        # Re-indexing identical content from new_path (force=False) must heal file_path instead of keeping dead old_path
        res = idx.index_pdf(new_path, doc_id="RM0440_Starter", force=False)
        assert res["status"] == "cached"
        doc = idx.get_document("RM0440_Starter")
        assert doc is not None and Path(doc["file_path"]).resolve() == new_path.resolve()
        rendered = idx.render_page("RM0440_Starter", page=1)
        assert rendered["image_data_url"].startswith("data:image/png;base64,")
    finally:
        idx.close()

