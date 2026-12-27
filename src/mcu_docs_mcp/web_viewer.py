"""Zero-dependency local 127.0.0.1 SEP-1865 MCP Apps host bridge for DeepSeek, Codex, and CLI."""

from __future__ import annotations

import html as _html
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser

from . import __version__
from .i18n import resolve_lang
from .mcp_server import McpDocsServer, _load_viewer_html

ALLOWED_APP_TOOLS: frozenset[str] = frozenset({
    "app_list_docs",
    "app_render_page",
    "app_search_in_doc",
    "app_import_pdf_chunk",
    "app_import_path",
    "app_rescan_workspace",
    "app_delete_doc",
    "app_copy_to_clipboard",
    "app_workspace_status",
    "app_manual_catalog",
    "app_load_starter_pack",
    "app_import_url",
})


def _build_host_shell_html(token: str, locale: str, title: str) -> str:
    """Host page embedding viewer.html in an iframe and bridging SEP-1865 postMessage to /rpc."""
    token_json = json.dumps(token)
    locale_json = json.dumps(locale)
    version_json = json.dumps(__version__)
    safe_title = _html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <style>
    html, body {{ margin: 0; padding: 0; height: 100%; overflow: hidden; background: #111827; }}
    iframe {{ border: none; width: 100%; height: 100%; display: block; }}
  </style>
</head>
<body>
  <iframe id="viewer-frame" src="/frame" title="MCU Manual Viewer" allow="clipboard-write"></iframe>
  <script>
    (function () {{
      const TOKEN = {token_json};
      const LOCALE = {locale_json};
      const VERSION = {version_json};
      const frame = document.getElementById("viewer-frame");
      let lastSeq = 0;
      let viewerReady = false;

      function postToFrame(msg) {{
        if (frame && frame.contentWindow) {{
          frame.contentWindow.postMessage(msg, window.location.origin);
        }}
      }}

      const darkMql = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
      if (darkMql && typeof darkMql.addEventListener === "function") {{
        darkMql.addEventListener("change", (ev) => {{
          if (!viewerReady) return;
          postToFrame({{
            jsonrpc: "2.0",
            method: "ui/notifications/host-context-changed",
            params: {{ theme: ev.matches ? "dark" : "light" }},
          }});
        }});
      }}

      window.addEventListener("message", async (event) => {{
        if (event.source !== frame.contentWindow) return;
        const msg = event.data;
        if (!msg || msg.jsonrpc !== "2.0") return;

        if (msg.method === "ui/initialize") {{
          const isDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
          postToFrame({{
            jsonrpc: "2.0",
            id: msg.id,
            result: {{
              protocolVersion: "2026-01-26",
              hostInfo: {{ name: "mcu-docs-local-companion", version: VERSION }},
              hostCapabilities: {{ openLinks: {{}} }},
              hostContext: {{
                theme: isDark ? "dark" : "light",
                locale: LOCALE,
              }},
            }},
          }});
          return;
        }}

        if (msg.method === "ui/notifications/initialized") {{
          viewerReady = true;
          const sp = new URLSearchParams(window.location.search);
          const initDoc = sp.get("doc");
          const initPage = parseInt(sp.get("page") || "1", 10) || 1;
          const l1 = parseInt(sp.get("l1") || "0", 10);
          const l2 = parseInt(sp.get("l2") || String(l1 || 0), 10);
          if (initDoc) {{
            const hl = [];
            if (l1 > 0) {{
              const end = Math.max(l1, l2 || l1);
              for (let n = l1; n <= end && hl.length < 40; n++) hl.push(n);
            }}
            fetch("/rpc", {{
              method: "POST",
              headers: {{ "Content-Type": "application/json", "X-MCU-Token": TOKEN }},
              body: JSON.stringify({{
                jsonrpc: "2.0",
                id: "init-focus",
                method: "tools/call",
                params: {{
                  name: "app_render_page",
                  arguments: {{ doc_id: initDoc, page: initPage, highlight_lines: hl, include_toc: true }},
                }},
              }}),
            }})
              .then((r) => r.json())
              .then((resp) => {{
                const vs = resp && resp.result && resp.result.structuredContent && resp.result.structuredContent.viewer_state;
                if (vs) {{
                  postToFrame({{
                    jsonrpc: "2.0",
                    method: "ui/notifications/tool-result",
                    params: {{ content: [{{ type: "text", text: "Deep-link loaded" }}], structuredContent: {{ viewer_state: vs }} }},
                  }});
                }}
              }})
              .catch(() => {{}});
          }}
          pollUpdates();
          return;
        }}

        if (msg.method === "tools/call") {{
          try {{
            const resp = await fetch("/rpc", {{
              method: "POST",
              headers: {{
                "Content-Type": "application/json",
                "X-MCU-Token": TOKEN,
              }},
              body: JSON.stringify(msg),
            }});
            const data = await resp.json();
            postToFrame(data);
          }} catch (err) {{
            postToFrame({{
              jsonrpc: "2.0",
              id: msg.id,
              error: {{ code: -32603, message: String(err) }},
            }});
          }}
          return;
        }}

        if (msg.method === "ui/open-link") {{
          const url = String((msg.params && msg.params.url) || "").trim();
          let ok = false;
          if (/^https?:\\/\\//i.test(url)) {{
            try {{
              const w = window.open(url, "_blank", "noopener,noreferrer");
              ok = Boolean(w);
            }} catch {{
              ok = false;
            }}
          }}
          if (msg.id !== undefined) {{
            postToFrame({{ jsonrpc: "2.0", id: msg.id, result: ok ? {{}} : {{ isError: true }} }});
          }}
          return;
        }}

        // Acknowledge harmless UI requests cleanly
        if (msg.id !== undefined) {{
          postToFrame({{ jsonrpc: "2.0", id: msg.id, result: {{}} }});
        }}
      }});

      async function pollUpdates() {{
        if (!viewerReady || document.hidden) return;
        try {{
          const resp = await fetch("/poll?since=" + lastSeq, {{
            headers: {{ "X-MCU-Token": TOKEN }},
          }});
          if (!resp.ok) return;
          const data = await resp.json();
          if (data.seq > lastSeq && data.viewer_state) {{
            lastSeq = data.seq;
            postToFrame({{
              jsonrpc: "2.0",
              method: "ui/notifications/tool-result",
              params: {{
                content: [{{ type: "text", text: "Updated from agent harness" }}],
                structuredContent: {{ viewer_state: data.viewer_state }},
              }},
            }});
          }}
        }} catch {{
          // Retry on next tick
        }}
      }}

      setInterval(pollUpdates, 700);
    }})();
  </script>
</body>
</html>"""


class LocalViewerServer:
    """Thread-safe local HTTP bridge hosting viewer.html for DeepSeek Harness, Codex CLI, and terminal use."""

    def __init__(
        self,
        mcp_server: McpDocsServer,
        host: str = "127.0.0.1",
        port: int = 0,
        lang: str | None = None,
    ) -> None:
        self.mcp_server = mcp_server
        self.host = host
        self.port = port
        self.lang = resolve_lang(lang or mcp_server.default_lang)
        self.token = secrets.token_urlsafe(18)
        self._rpc_lock = threading.Lock()
        self._push_lock = threading.Lock()
        self._push_seq = 0
        self._latest_viewer_state: dict[str, Any] | None = None
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        if self._httpd is None:
            return f"http://{self.host}:{self.port}/"
        actual_port = self._httpd.server_address[1]
        return f"http://{self.host}:{actual_port}/"

    def push_viewer_state(self, viewer_state: dict[str, Any]) -> int:
        with self._push_lock:
            self._push_seq += 1
            self._latest_viewer_state = viewer_state
            return self._push_seq

    def start(self, open_browser: bool = False) -> str:
        bridge = self
        locale = "zh-CN" if self.lang == "zh" else "en-US"
        title = "MCU 芯片手册高精度阅读器" if self.lang == "zh" else "MCU Manual Viewer"
        shell_html = _build_host_shell_html(self.token, locale, title).encode("utf-8")

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

            def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "SAMEORIGIN")
                self.end_headers()
                self.wfile.write(body)

            def _check_host_and_origin(self, is_post: bool = False) -> bool:
                sec_fetch = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
                if sec_fetch == "cross-site":
                    return False
                actual_port = bridge._httpd.server_address[1] if bridge._httpd else bridge.port
                allowed_hosts = {
                    f"127.0.0.1:{actual_port}",
                    f"localhost:{actual_port}",
                    f"[::1]:{actual_port}",
                    f"{bridge.host.lower()}:{actual_port}",
                }
                host_hdr = (self.headers.get("Host") or "").strip().lower()
                if host_hdr not in allowed_hosts:
                    return False
                if is_post:
                    origin = (self.headers.get("Origin") or "").strip().lower()
                    if origin:
                        allowed_origins = {f"http://{h}" for h in allowed_hosts}
                        if origin not in allowed_origins:
                            return False
                return True

            def _check_token(self) -> bool:
                got = self.headers.get("X-MCU-Token") or ""
                return bool(got) and secrets.compare_digest(got, bridge.token)

            def do_GET(self) -> None:  # noqa: N802
                if not self._check_host_and_origin(is_post=False):
                    self._send_bytes(HTTPStatus.FORBIDDEN, "application/json", b'{"error":"forbidden_host"}')
                    return
                parsed = urlparse(self.path)
                if parsed.path == "/":
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", shell_html)
                    return
                if parsed.path == "/frame":
                    html = _load_viewer_html(bridge.mcp_server.viewer_html_path).encode("utf-8")
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html)
                    return
                if parsed.path == "/poll":
                    if not self._check_token():
                        self._send_bytes(HTTPStatus.FORBIDDEN, "application/json", b'{"error":"forbidden"}')
                        return
                    qs = parse_qs(parsed.query)
                    try:
                        since = int(qs.get("since", ["0"])[0] or "0")
                    except ValueError:
                        since = 0
                    with bridge._push_lock:
                        if bridge._push_seq > since and bridge._latest_viewer_state is not None:
                            payload = {"seq": bridge._push_seq, "viewer_state": bridge._latest_viewer_state}
                        else:
                            payload = {"seq": bridge._push_seq, "viewer_state": None}
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", body)
                    return
                self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain", b"Not Found")

            def do_POST(self) -> None:  # noqa: N802
                if not self._check_host_and_origin(is_post=True):
                    self._send_bytes(HTTPStatus.FORBIDDEN, "application/json", b'{"error":"forbidden_origin"}')
                    return
                if self.path != "/rpc":
                    self._send_bytes(HTTPStatus.NOT_FOUND, "application/json", b'{"error":"not_found"}')
                    return
                if not self._check_token():
                    self._send_bytes(HTTPStatus.FORBIDDEN, "application/json", b'{"error":"forbidden"}')
                    return
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json", b'{"error":"invalid_content_length"}')
                    return
                if length <= 0 or length > 25 * 1024 * 1024:
                    self._send_bytes(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "application/json", b'{"error":"invalid_body_size"}')
                    return
                raw = self.rfile.read(length)
                try:
                    req = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError as exc:
                    err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
                    self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json", json.dumps(err).encode("utf-8"))
                    return
                if not isinstance(req, dict):
                    err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid JSON-RPC request"}}
                    self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json", json.dumps(err).encode("utf-8"))
                    return
                req_id = req.get("id")
                params = req.get("params") if isinstance(req.get("params"), dict) else {}
                tool_name = params.get("name")
                if req.get("method") != "tools/call" or not isinstance(tool_name, str) or tool_name not in ALLOWED_APP_TOOLS:
                    err = {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Tool or method not allowed on /rpc: {tool_name!r}"},
                    }
                    self._send_bytes(HTTPStatus.FORBIDDEN, "application/json", json.dumps(err).encode("utf-8"))
                    return
                with bridge._rpc_lock:
                    resp = bridge.mcp_server.handle_request(req)
                out = json.dumps(resp or {}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", out)

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        if open_browser:
            webbrowser.open(self.url)
        return self.url

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
