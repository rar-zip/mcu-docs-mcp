"""End-to-end stdio JSON-RPC subprocess tests for mcu-docs-mcp server."""

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def _rpc(proc: subprocess.Popen, req: dict) -> dict:
    line = json.dumps(req) + "\n"
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(line.encode("utf-8"))
    proc.stdin.flush()
    raw = proc.stdout.readline()
    assert raw, f"Server exited prematurely; stderr: {proc.stderr.read().decode('utf-8', errors='replace') if proc.stderr else ''}"
    return json.loads(raw.decode("utf-8"))


def test_mcp_stdio_roundtrip(tmp_path: Path):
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
            str(ROOT / "examples" / "stm32f407_motor_drive"),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        init_res = _rpc(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        assert init_res["result"]["serverInfo"]["name"] == "mcu-docs-mcp"

        # Notification (no response expected)
        assert proc.stdin is not None
        proc.stdin.write((json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n").encode("utf-8"))
        proc.stdin.flush()

        res_list = _rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
        assert res_list["result"]["resources"][0]["uri"] == "ui://mcu-docs/viewer.html"
        assert res_list["result"]["resources"][0]["mimeType"] == "text/html;profile=mcp-app"

        res_read = _rpc(proc, {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "ui://mcu-docs/viewer.html"}})
        html = res_read["result"]["contents"][0]["text"]
        assert "MCU Manual Viewer" in html

        tools_res = _rpc(proc, {"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        tools_by_name = {t["name"]: t for t in tools_res["result"]["tools"]}
        assert tools_by_name["open_manual_viewer"]["_meta"]["ui"]["resourceUri"] == "ui://mcu-docs/viewer.html"
        assert tools_by_name["app_render_page"]["_meta"]["ui"]["visibility"] == ["app"]

        search_res = _rpc(
            proc,
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "search_manual", "arguments": {"query": "TIMx_BDTR DTG"}},
            },
        )
        sc = search_res["result"]["structuredContent"]
        assert sc["hits"][0]["page"] == 3
        assert sc["viewer_state"]["image_data_url"].startswith("data:image/png;base64,")

        audit_res = _rpc(
            proc,
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "audit_project",
                    "arguments": {
                        "ioc_path": str(ROOT / "examples" / "stm32f407_motor_drive" / "motor_ctrl_v2.ioc"),
                        "uvprojx_path": str(ROOT / "examples" / "stm32f407_motor_drive" / "motor_ctrl_v2.uvprojx"),
                    },
                },
            },
        )
        assert audit_res["result"]["structuredContent"]["critical_count"] >= 2
        assert audit_res["result"]["structuredContent"]["viewer_state"]["highlights"]
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=5)
