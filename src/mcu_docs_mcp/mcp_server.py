"""Binary-safe JSON-RPC 2.0 MCP stdio server with full SEP-1865 MCP Apps UI support."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sys
import traceback
from typing import Any

from . import __version__
from .auditor import AmbiguousProjectError, audit_project
from .github_reference import search_similar_github_projects
from .project_analyzer import analyze_project
from .calculators import (
    calc_can_bittiming,
    calc_fdcan_bittiming,
    calc_tim_deadtime,
    calc_tim_pwm,
    calc_uart_baud,
    decode_cortex_m_fault,
)
from .clipboard import copy_to_os_clipboard
from .fetcher import fetch_stm32_open_data
from .i18n import resolve_lang
from .ioc_parser import parse_ioc_file
from .manual_catalog import search_manual_catalog
from .pdf_index import MAX_QUERY_LEN, is_protected_system_path
from .pin_af import PinDatabase
from .semantic_diff import diff_ioc, diff_uvprojx, format_diff_markdown
from .svd_index import SvdDatabase
from .uvprojx_parser import parse_uvprojx_file
from .workspace_state import WorkspaceRegistry

_SHORT_STRING_PARAMS = {
    "query", "doc_id", "fallback_doc_id", "active_doc_id", "peripheral", "part", "mcu",
    "target_name", "decode_hex", "cfsr", "hfsr", "bfar", "mmfar", "vendor",
    "mode", "lang", "upload_id", "goal", "title",
}
_PATH_STRING_PARAMS = {
    "path", "ioc_path", "uvprojx_path", "ioc_before", "ioc_after",
    "uvprojx_before", "uvprojx_after", "pin_xml_path", "svd_path",
    "workspace", "filename",
}
_INT_OR_STR_HEX_PARAMS = {"cfsr", "hfsr", "bfar", "mmfar", "decode_hex"}
_UNBOUNDED_STRING_PARAMS = {"chunk_b64", "text"}

_MAX_CLIPBOARD_CHARS = 262_144
_MAX_CHUNK_B64_CHARS = 4 * 1024 * 1024
_MAX_HIGHLIGHT_LINES = 200
_MAX_STDIO_LINE_BYTES = 32 * 1024 * 1024
_MAX_INLINE_TOC_ENTRIES = 250

APP_URI = "ui://mcu-docs/viewer.html"
UI_MIME = "text/html;profile=mcp-app"


def _resolve_viewer_html_path(explicit_path: str | None = None) -> Path:
    env_path = explicit_path or os.environ.get("MCU_DOCS_VIEWER_HTML")
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parent / "static" / "viewer.html"


def _load_viewer_html(explicit_path: str | None = None) -> str:
    p = _resolve_viewer_html_path(explicit_path)
    if p.exists():
        return p.read_text(encoding="utf-8")
    return (
        "<!DOCTYPE html><html><body><h3>MCU Manual Viewer HTML not built yet.</h3>"
        "<p>Run <code>node ui/build.mjs</code>.</p></body></html>"
    )


class McpDocsServer:
    """Stateful MCP server exposing line-level PDF viewer, SVD, Pin AF, calculators, and .ioc diff/audit."""

    def __init__(
        self,
        registry: WorkspaceRegistry,
        viewer_html_path: str | None = None,
        default_lang: str | None = None,
    ) -> None:
        self.registry = registry
        self.viewer_html_path = viewer_html_path
        self.default_lang = default_lang

    def _doc_summaries(self) -> list[dict]:
        return [
            {"doc_id": d["doc_id"], "title": d["title"], "page_count": d["page_count"]}
            for d in self.registry.index.list_document_summaries()
        ]

    def _build_viewer_state(
        self,
        doc_id: str | None = None,
        page: int = 1,
        highlight_lines: list[int] | None = None,
        hits: list[dict] | None = None,
        banner_title: str = "",
        banner_subtitle: str = "",
        banner_severity: str = "INFO",
        query: str = "",
        lang: str | None = None,
        include_toc: bool = True,
        dpi: int = 125,
        budget_for_model: bool = False,
    ) -> dict | None:
        docs = self._doc_summaries()
        if not docs:
            return None
        eff_lang = resolve_lang(lang or self.default_lang, query_hint=query)
        target_doc = doc_id if doc_id and any(d["doc_id"] == doc_id for d in docs) else docs[0]["doc_id"]
        rendered = self.registry.index.render_page(
            doc_id=target_doc,
            page=page,
            highlight_lines=highlight_lines or [],
            dpi=dpi,
            include_toc=include_toc,
        )
        if budget_for_model:
            img_url = str(rendered.get("image_data_url") or "")
            if len(img_url) > 620_000 and dpi > 96:
                rendered = self.registry.index.render_page(
                    doc_id=target_doc,
                    page=page,
                    highlight_lines=highlight_lines or [],
                    dpi=96,
                    include_toc=include_toc,
                )
                img_url = str(rendered.get("image_data_url") or "")
            if len(img_url) > 650_000 and int(rendered.get("dpi") or dpi) > 72:
                rendered = self.registry.index.render_page(
                    doc_id=target_doc,
                    page=page,
                    highlight_lines=highlight_lines or [],
                    dpi=72,
                    include_toc=include_toc,
                )
            toc = rendered.get("toc")
            if include_toc and isinstance(toc, list) and len(toc) > _MAX_INLINE_TOC_ENTRIES:
                rendered["toc"] = toc[:_MAX_INLINE_TOC_ENTRIES]
                rendered["toc_truncated"] = True
        rendered["docs"] = docs
        rendered["lang"] = eff_lang
        if hits is not None:
            rendered["hits"] = hits
        if banner_title:
            rendered["banner_title"] = banner_title
        if banner_subtitle:
            rendered["banner_subtitle"] = banner_subtitle
        rendered["banner_severity"] = banner_severity
        if query:
            rendered["query"] = query
        return rendered

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(req, dict):
            return self._error(None, -32600, "Invalid Request: expected JSON object")
        method = req.get("method")
        req_id = req.get("id")
        raw_params = req.get("params")
        if raw_params is not None and not isinstance(raw_params, dict):
            return self._error(req_id, -32602, "Invalid params: expected JSON object")
        params = raw_params or {}

        # Notifications have no id and require no response
        if req_id is None:
            return None

        try:
            if method == "initialize":
                proto = params.get("protocolVersion") or "2025-03-26"
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": proto,
                        "capabilities": {
                            "tools": {"listChanged": False},
                            "resources": {"subscribe": False, "listChanged": False},
                            "prompts": {"listChanged": False},
                        },
                        "serverInfo": {"name": "mcu-docs-mcp", "version": __version__},
                    },
                }

            if method == "ping":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}

            if method == "resources/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "resources": [
                            {
                                "uri": APP_URI,
                                "name": "MCU Manual Viewer",
                                "description": "Interactive PDF manual viewer with line-level bounding-box highlights and chapter TOC.",
                                "mimeType": UI_MIME,
                                "_meta": {"ui": {"prefersBorder": False}},
                            }
                        ]
                    },
                }

            if method == "resources/read":
                uri = params.get("uri")
                if uri != APP_URI:
                    return self._error(req_id, -32602, f"Unknown resource URI: {uri}")
                html = _load_viewer_html(self.viewer_html_path)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "contents": [
                            {
                                "uri": APP_URI,
                                "mimeType": UI_MIME,
                                "text": html,
                                "_meta": {"ui": {"prefersBorder": False}},
                            }
                        ]
                    },
                }

            if method == "prompts/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "prompts": [
                            {
                                "name": "audit-cubemx-project",
                                "description": "Audit a CubeMX .ioc and Keil .uvprojx project against silicon limits, SVD registers, and errata manuals.",
                                "arguments": [
                                    {"name": "ioc_path", "description": "Path to .ioc file", "required": True},
                                    {"name": "uvprojx_path", "description": "Optional path to .uvprojx file", "required": False},
                                ],
                            }
                        ]
                    },
                }

            if method == "prompts/get":
                pname = params.get("name")
                pargs = params.get("arguments") or {}
                if pname == "audit-cubemx-project":
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "description": "Audit CubeMX .ioc and Keil .uvprojx hardware config",
                            "messages": [
                                {
                                    "role": "user",
                                    "content": {
                                        "type": "text",
                                        "text": f"Run audit_project on ioc_path={pargs.get('ioc_path', '')} and inspect any critical findings in the manual viewer.",
                                    },
                                }
                            ],
                        },
                    }
                return self._error(req_id, -32602, f"Unknown prompt: {pname}")

            if method == "tools/list":
                return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self._tool_definitions()}}

            if method == "tools/call":
                name = params.get("name")
                args = params.get("arguments") or {}
                res = self._call_tool(name, args)
                return {"jsonrpc": "2.0", "id": req_id, "result": res}

            return self._error(req_id, -32601, f"Method not found: {method}")
        except Exception as exc:
            sys.stderr.write(f"[mcu-docs-mcp] Error in {method}: {exc}\n{traceback.format_exc()}\n")
            return self._error(req_id, -32603, str(exc))

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    @staticmethod
    def _tool_definitions() -> list[dict[str, Any]]:
        inline_meta = {"ui": {"resourceUri": APP_URI}}
        pane_meta = {
            "ui": {"resourceUri": APP_URI},
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {"type": "aux_pane", "title": "MCU Manual Viewer", "hideFloatingComposer": True},
                    {"type": "global", "title": "MCU Manual Viewer"},
                ]
            },
        }
        app_only_meta = {"ui": {"visibility": ["app"]}}
        lang_prop = {"type": "string", "enum": ["auto", "zh", "en"], "description": "Output & viewer UI language ('zh' for Simplified Chinese, 'en' for English, 'auto' to detect)."}

        return [
            {
                "name": "open_manual_viewer",
                "title": "MCU Manual Viewer",
                "description": "Open the interactive MCU PDF manual viewer at a specific document, page, line range, or search query.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string", "description": "Optional indexed document ID."},
                        "page": {"type": "integer", "description": "1-based page number to open."},
                        "line_start": {"type": "integer", "description": "First visual line number to highlight."},
                        "line_end": {"type": "integer", "description": "Last visual line number to highlight."},
                        "query": {"type": "string", "description": "Optional search query to jump directly to the best matching line."},
                        "lang": lang_prop,
                    },
                },
                "_meta": pane_meta,
            },
            {
                "name": "search_manual",
                "title": "Search MCU Manual (Chapter, Page & Line)",
                "description": "Search indexed MCU reference manuals, datasheets, and errata PDFs. Returns exact [doc §section, P.page, L.line] citations and opens the interactive viewer highlighted on the top hit.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Register name, bitfield, peripheral, or errata keywords (e.g. 'TIMx_BDTR DTG', '死区时间', 'I2C1 BUSY')."},
                        "doc_id": {"type": "string", "description": "Optional document ID filter."},
                        "limit": {"type": "integer", "description": "Max hits to return (default 5).", "default": 5},
                        "lang": lang_prop,
                    },
                    "required": ["query"],
                },
                "_meta": inline_meta,
            },
            {
                "name": "index_pdf_manual",
                "title": "Index Local PDF Manual or Folder",
                "description": "Index any local MCU reference manual, datasheet, sensor PDF, or an entire folder of PDFs into the line-level SQLite FTS5 locator.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Absolute or workspace-relative path to a PDF file or directory of PDFs."},
                        "doc_id": {"type": "string", "description": "Optional short ID when indexing a single PDF (defaults to file stem)."},
                        "title": {"type": "string", "description": "Optional display title when indexing a single PDF."},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "lookup_register",
                "title": "Lookup SVD Register & Bitfields",
                "description": "Look up exact peripheral register base/absolute addresses, reset values, and bitfields from CMSIS-SVD, optionally decoding a 32-bit hex snapshot and jumping the manual viewer to the register section.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Register or bitfield query, e.g. 'TIM1_BDTR', 'SPI1_SR', 'CAN1_BTR'."},
                        "peripheral": {"type": "string", "description": "Optional peripheral name filter, e.g. 'TIM1'."},
                        "decode_hex": {"type": "string", "description": "Optional 32-bit hex/int register value to decode bit-by-bit (e.g. '0x00008C22')."},
                        "lang": lang_prop,
                    },
                    "required": ["query"],
                },
                "_meta": inline_meta,
            },
            {
                "name": "lookup_pin_af",
                "title": "Lookup STM32 Pin & Alternate Function",
                "description": "Query STM32 pinout XML for valid alternate functions (GPIO_AFx) by pin name (e.g. 'PA9') or peripheral signal (e.g. 'TIM1_CH1N', 'USART1_TX').",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Pin name (PA9, PB6) or signal/peripheral (TIM1_CH2, USART1)."},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "calc_peripheral_timing",
                "title": "Calculate STM32 Peripheral Timing & Register Values",
                "description": "Deterministic silicon calculator for STM32 TIMx_BDTR.DTG[7:0] nonlinear dead-time, TIM PWM PSC/ARR/CCR, USART_BRR baudrate, and bxCAN CAN_BTR timing.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "enum": ["tim_deadtime", "tim_pwm", "uart_baud", "can_bittiming", "fdcan_bittiming"],
                            "description": "Calculator mode.",
                        },
                        "clk_mhz": {"type": "number", "description": "Input peripheral/timer clock in MHz (e.g. 168, 84, 42, 170)."},
                        "target_ns": {"type": "number", "description": "Target dead-time in nanoseconds (for tim_deadtime)."},
                        "ckd_div": {"type": "integer", "description": "TIMx_CR1.CKD clock division 1, 2, or 4 (default 1)."},
                        "target_freq_hz": {"type": "number", "description": "Target PWM frequency in Hz (for tim_pwm)."},
                        "duty_percent": {"type": "number", "description": "PWM duty cycle 0..100 (default 50)."},
                        "baudrate": {"type": "integer", "description": "Target UART baudrate (for uart_baud, e.g. 115200)."},
                        "oversampling": {"type": "integer", "description": "UART oversampling 16 or 8 (default 16)."},
                        "bitrate_kbps": {"type": "number", "description": "Target CAN/FDCAN nominal bitrate in kbps (default 500)."},
                        "data_kbps": {"type": "number", "description": "Target FDCAN data-phase bitrate in kbps (default 2000)."},
                        "sample_point_pct": {"type": "number", "description": "Target CAN sample point % (default 87.5)."},
                        "sjw": {"type": "integer", "description": "bxCAN SJW 1..4 (default 1; enforced <= TS2)."},
                    },
                    "required": ["mode", "clk_mhz"],
                },
            },
            {
                "name": "decode_fault_registers",
                "title": "Decode Cortex-M HardFault (CFSR/HFSR/BFAR/MMFAR)",
                "description": "Decode ARM Cortex-M SCB->CFSR, HFSR, MMFAR, and BFAR fault registers and cross-resolve faulting peripheral addresses (e.g. 0x40010044 -> TIM1_BDTR) against loaded SVD.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "cfsr": {"type": "string", "description": "SCB->CFSR 32-bit hex/int (e.g. '0x00008200')."},
                        "hfsr": {"type": "string", "description": "SCB->HFSR 32-bit hex/int (e.g. '0x40000000')."},
                        "bfar": {"type": "string", "description": "Optional SCB->BFAR 32-bit faulting address."},
                        "mmfar": {"type": "string", "description": "Optional SCB->MMFAR 32-bit faulting address."},
                        "mcu": {"type": "string", "description": "Optional MCU part name to pick matching SVD."},
                        "lang": lang_prop,
                    },
                },
            },
            {
                "name": "diff_project_configs",
                "title": "Semantic Diff .ioc & .uvprojx",
                "description": "Compute human- and AI-readable semantic diff between before/after CubeMX .ioc and/or Keil .uvprojx files, including derived CAN/UART bitrate drift and lost-file warnings.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "ioc_before": {"type": "string", "description": "Path to baseline .ioc file."},
                        "ioc_after": {"type": "string", "description": "Path to updated .ioc file."},
                        "uvprojx_before": {"type": "string", "description": "Optional path to baseline .uvprojx file."},
                        "uvprojx_after": {"type": "string", "description": "Optional path to updated .uvprojx file."},
                        "lang": lang_prop,
                    },
                },
            },
            {
                "name": "audit_project",
                "title": "Audit CubeMX & Keil Hardware Config",
                "description": "Cross-audit an STM32 project directory, CubeMX .ioc, and/or Keil .uvprojx (supports dual-source, ioc-only, and uv-only modes with single-pass C source scanning) against clock limits, HSE_VALUE consistency, pin AF/GPIO conflicts, TIM dead-time, CAN/UART timing, Keil build hygiene, and indexed Errata PDFs.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Optional project directory, .ioc file, or .uvprojx file for auto-discovery & pairing.",
                        },
                        "ioc_path": {"type": "string", "description": "Optional path to CubeMX .ioc file."},
                        "uvprojx_path": {"type": "string", "description": "Optional path to Keil .uvprojx file."},
                        "target_name": {"type": "string", "description": "Optional Keil target name filter for multi-target .uvprojx files."},
                        "include_backups": {
                            "type": "boolean",
                            "description": "Include backup/copy project files during directory auto-discovery (default false).",
                        },
                        "lang": lang_prop,
                    },
                },
                "_meta": inline_meta,
            },
            {
                "name": "analyze_project",
                "title": "Panoramic MCU Project Analysis & Optimization",
                "description": "Single-pass offline panoramic analysis of an STM32 project directory, .ioc, and/or Keil .uvprojx: extracts hardware/toolchain profile, clock/pin topology, layered module dependency Mermaid graph, test readiness rating, goal-focused error triage, 8 evidence-backed optimizations (including optional .map memory usage), and a privacy-safe GitHub reference search kit for the host AI Agent.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Optional project directory, .ioc, or .uvprojx path."},
                        "ioc_path": {"type": "string", "description": "Optional CubeMX .ioc file path."},
                        "uvprojx_path": {"type": "string", "description": "Optional Keil .uvprojx file path."},
                        "target_name": {"type": "string", "description": "Optional Keil target name filter."},
                        "goal": {"type": "string", "description": "Optional user testing/debugging goal (e.g. 'debug OLED and TIM4 PWM') to focus findings."},
                        "include_backups": {"type": "boolean", "description": "Include backup/copy files during directory discovery (default false)."},
                        "include_map": {"type": "boolean", "description": "Parse project .map file for Flash/RAM utilization if present (default true)."},
                        "lang": lang_prop,
                    },
                },
            },
            {
                "name": "search_similar_github_projects",
                "title": "Search Similar Open-Source MCU Projects on GitHub",
                "description": "Optionally search GitHub for similar high-star open-source MCU projects using strictly sanitized hardware/module fingerprints (with 24h local cache and graceful offline/403 fallback returning github_search_kit for the host AI Agent).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Optional project directory, .ioc, or .uvprojx to auto-extract a sanitized fingerprint."},
                        "ioc_path": {"type": "string", "description": "Optional CubeMX .ioc file path."},
                        "uvprojx_path": {"type": "string", "description": "Optional Keil .uvprojx file path."},
                        "mcu": {"type": "string", "description": "Optional explicit MCU family (e.g. 'STM32F103', 'STM32G474')."},
                        "peripherals": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional peripheral list (e.g. ['TIM_PWM', 'I2C', 'USART']).",
                        },
                        "modules": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional open hardware module list (e.g. ['OLED', 'PID', 'Motor']).",
                        },
                        "query": {"type": "string", "description": "Optional explicit sanitized GitHub search query."},
                        "min_stars": {"type": "integer", "description": "Minimum GitHub star count (default 10)."},
                        "limit": {"type": "integer", "description": "Maximum repositories to return (1-10, default 5)."},
                        "lang": lang_prop,
                    },
                },
            },
            {
                "name": "fetch_stm32_data",
                "title": "Fetch Official STM32 Pin XML & SVD",
                "description": "Download (or load local) official STM32_open_pin_data XML and CMSIS-SVD files for any STM32 part number (e.g. STM32F103C8Tx, STM32G474RETx, STM32H743VITx).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "part": {"type": "string", "description": "STM32 part number or prefix (e.g. 'STM32F103C8Tx', 'STM32G474')."},
                        "pin_xml_path": {"type": "string", "description": "Optional local CubeMX pin XML file path (skips network fetch)."},
                        "svd_path": {"type": "string", "description": "Optional local CMSIS-SVD file path (skips network fetch)."},
                    },
                    "required": ["part"],
                },
            },
            {
                "name": "app_list_docs",
                "title": "List Indexed Manuals (App Only)",
                "description": "Internal UI tool returning indexed manual summaries.",
                "inputSchema": {"type": "object", "properties": {}},
                "_meta": app_only_meta,
            },
            {
                "name": "app_render_page",
                "title": "Render Manual Page (App Only)",
                "description": "Internal UI tool rendering a PDF page with highlights, optional HD DPI, and line metadata.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string"},
                        "page": {"type": "integer"},
                        "highlight_lines": {"type": "array", "items": {"type": "integer"}},
                        "include_toc": {"type": "boolean"},
                        "dpi": {"type": "integer"},
                        "lang": lang_prop,
                    },
                    "required": ["doc_id", "page"],
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_search_in_doc",
                "title": "Search Manual From Viewer (App Only)",
                "description": "Internal UI tool executing FTS5 search across one manual or all indexed manuals.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "doc_id": {"type": ["string", "null"]},
                        "fallback_doc_id": {"type": ["string", "null"]},
                        "limit": {"type": "integer"},
                        "lang": lang_prop,
                    },
                    "required": ["query"],
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_import_pdf_chunk",
                "title": "Import PDF Upload Chunk From Viewer (App Only)",
                "description": "Internal UI tool uploading a local PDF file (single or multi-chunk base64) into the manuals vault and indexing it.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "filename": {"type": "string"},
                        "chunk_b64": {"type": "string"},
                        "chunk_index": {"type": "integer"},
                        "total_chunks": {"type": "integer"},
                        "upload_id": {"type": "string"},
                        "doc_id": {"type": "string"},
                        "title": {"type": "string"},
                        "lang": lang_prop,
                    },
                    "required": ["filename", "chunk_b64"],
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_import_path",
                "title": "Import Local PDF File or Folder From Viewer (App Only)",
                "description": "Internal UI tool indexing a local PDF file path or folder of PDFs directly from disk.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "lang": lang_prop,
                    },
                    "required": ["path"],
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_rescan_workspace",
                "title": "Rescan Workspace Manuals (App Only)",
                "description": "Internal UI tool incrementally rescanning workspace and manuals directories for new PDFs.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "lang": lang_prop,
                    },
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_delete_doc",
                "title": "Remove Indexed Manual (App Only)",
                "description": "Internal UI tool removing a manual from the local SQLite library.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string"},
                        "active_doc_id": {"type": "string"},
                        "active_page": {"type": "integer"},
                        "lang": lang_prop,
                    },
                    "required": ["doc_id"],
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_copy_to_clipboard",
                "title": "Copy Citation To OS Clipboard (App Only)",
                "description": "Internal UI tool writing selected citation & manual line text directly to the host OS clipboard (bypasses sandboxed iframe clipboard restrictions).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                    },
                    "required": ["text"],
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_workspace_status",
                "title": "Workspace & Library Status (App Only)",
                "description": "Internal UI tool returning indexed PDFs, loaded SVD/Pin DBs, and auto-discovered CubeMX .ioc / Keil .uvprojx / PDF files in the active workspace.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "workspace": {"type": "string"},
                    },
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_manual_catalog",
                "title": "Search Mainstream MCU Manual Catalog (App Only)",
                "description": "Internal UI tool searching the curated catalog of STM32, GD32, CH32V, ESP32, RP2040, NXP, TI, Nordic & sensor manuals plus official download portals.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "vendor": {"type": "string"},
                    },
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_load_starter_pack",
                "title": "Load Built-In Starter Manuals (App Only)",
                "description": "Internal UI tool loading built-in STM32G4 (RM0440 TIMx_BDTR) & STM32F407 (RM0090 ZH / ES0182) starter manuals so first-time users can test highlighted viewing immediately.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "lang": lang_prop,
                    },
                },
                "_meta": app_only_meta,
            },
            {
                "name": "app_import_url",
                "title": "Download & Index Direct PDF Manual URL (App Only)",
                "description": "Internal UI tool downloading a direct-link PDF manual (e.g. ESP32 TRM, RP2040/RP2350, W25Q128, DRV8323, or custom URL) into the local library and indexing it.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "filename": {"type": "string"},
                        "doc_id": {"type": "string"},
                        "lang": lang_prop,
                    },
                    "required": ["url"],
                },
                "_meta": app_only_meta,
            },
        ]

    def _validate_tool_args(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """Validate tool arguments strictly against inputSchema before execution."""
        tool_map = getattr(self, "_cached_tool_schemas", None)
        if tool_map is None:
            tool_map = {t["name"]: t.get("inputSchema") or {} for t in self._tool_definitions()}
            self._cached_tool_schemas = tool_map
        schema = tool_map.get(name)
        if schema is None:
            return None, f"Unknown tool: {name}"

        props = schema.get("properties") or {}
        required = schema.get("required") or []
        cleaned: dict[str, Any] = {}

        for req_key in required:
            if req_key not in args or args[req_key] is None:
                return None, f"Missing required parameter '{req_key}' for tool '{name}'."
            if isinstance(args[req_key], str) and not args[req_key].strip() and req_key not in _UNBOUNDED_STRING_PARAMS:
                return None, f"Parameter '{req_key}' must not be empty."

        for k, v in args.items():
            if v is None:
                spec = props.get(k)
                if spec and isinstance(spec.get("type"), list) and "null" in spec["type"]:
                    cleaned[k] = None
                continue
            spec = props.get(k)
            if spec is None:
                continue

            expected_raw = spec.get("type")
            expected_types = expected_raw if isinstance(expected_raw, list) else ([expected_raw] if expected_raw else [])

            if k in _INT_OR_STR_HEX_PARAMS and isinstance(v, int) and not isinstance(v, bool):
                cleaned[k] = hex(v)
                continue

            if "string" in expected_types:
                if not isinstance(v, str):
                    return None, f"Invalid parameter '{k}': expected string, got {type(v).__name__}."
                val = v if k in _UNBOUNDED_STRING_PARAMS else v.strip()
                if k == "text" and len(val) > _MAX_CLIPBOARD_CHARS:
                    return None, f"Invalid parameter '{k}': exceeds max length ({_MAX_CLIPBOARD_CHARS} chars)."
                if k == "chunk_b64" and len(val) > _MAX_CHUNK_B64_CHARS:
                    return None, f"Invalid parameter '{k}': exceeds max length ({_MAX_CHUNK_B64_CHARS} chars)."
                if k in _SHORT_STRING_PARAMS and len(val) > MAX_QUERY_LEN:
                    return None, f"Invalid parameter '{k}': exceeds max length ({MAX_QUERY_LEN} chars)."
                if (k in _PATH_STRING_PARAMS or k == "url") and len(val) > 4096:
                    return None, f"Invalid parameter '{k}': path/url exceeds max length (4096 chars)."
                if k not in _UNBOUNDED_STRING_PARAMS and len(val) > 8192:
                    return None, f"Invalid parameter '{k}': exceeds max length (8192 chars)."
                if "enum" in spec and val and val not in spec["enum"]:
                    return None, f"Invalid parameter '{k}': expected one of {spec['enum']}, got '{val}'."
                cleaned[k] = val
            elif "integer" in expected_types:
                if isinstance(v, bool) or not isinstance(v, int):
                    return None, f"Invalid parameter '{k}': expected integer, got {type(v).__name__}."
                cleaned[k] = v
            elif "number" in expected_types:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                    return None, f"Invalid parameter '{k}': expected finite number, got {type(v).__name__}."
                cleaned[k] = float(v)
            elif "boolean" in expected_types:
                if not isinstance(v, bool):
                    return None, f"Invalid parameter '{k}': expected boolean, got {type(v).__name__}."
                cleaned[k] = v
            elif "array" in expected_types:
                if not isinstance(v, list):
                    return None, f"Invalid parameter '{k}': expected array, got {type(v).__name__}."
                if k == "highlight_lines" and len(v) > _MAX_HIGHLIGHT_LINES:
                    return None, f"Invalid parameter '{k}': too many items (max {_MAX_HIGHLIGHT_LINES})."
                item_type = (spec.get("items") or {}).get("type")
                if item_type == "integer":
                    if any(isinstance(x, bool) or not isinstance(x, int) for x in v):
                        return None, f"Invalid parameter '{k}': all items must be integers."
                elif item_type == "string":
                    if any(not isinstance(x, str) or len(x) > MAX_QUERY_LEN for x in v):
                        return None, f"Invalid parameter '{k}': all items must be strings (max {MAX_QUERY_LEN} chars)."
                cleaned[k] = v
            else:
                cleaned[k] = v

        # Guard protected OS system paths early before any filesystem calls
        for pk in _PATH_STRING_PARAMS:
            raw_p = cleaned.get(pk)
            if isinstance(raw_p, str) and raw_p:
                if pk == "filename":
                    continue
                if is_protected_system_path(raw_p):
                    return None, f"Invalid parameter '{pk}': access to filesystem root or protected system path is not allowed."

        return cleaned, None

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(args, dict):
            return {"content": [{"type": "text", "text": "Invalid tool arguments: expected JSON object."}], "isError": True}
        validated, err = self._validate_tool_args(name, args)
        if err is not None:
            return {"content": [{"type": "text", "text": err}], "isError": True}
        assert validated is not None
        try:
            return self._dispatch_tool(name, validated)
        except KeyError as exc:
            return {
                "content": [{"type": "text", "text": f"Missing required parameter {exc} for tool '{name}'."}],
                "isError": True,
            }
        except PermissionError:
            return {
                "content": [{"type": "text", "text": f"Tool '{name}' error: Access denied for the requested path."}],
                "isError": True,
            }
        except (ValueError, TypeError, FileNotFoundError, IsADirectoryError, OSError, RuntimeError) as exc:
            return {
                "content": [{"type": "text", "text": f"Tool '{name}' error: {exc}"}],
                "isError": True,
            }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.registry.ensure_bootstrapped()
        eff_lang = resolve_lang(args.get("lang") or self.default_lang, query_hint=str(args.get("query") or ""))
        zh = eff_lang == "zh"

        if name == "open_manual_viewer":
            query = str(args.get("query") or "").strip()
            raw_doc_id = args.get("doc_id")
            doc_id = str(raw_doc_id).strip() if raw_doc_id else None
            page = max(1, int(args.get("page") or 1))
            hl_lines: list[int] = []
            hits_data: list[dict] = []
            banner_title = ""
            banner_sub = ""

            if doc_id:
                existing_doc = self.registry.index.get_document(doc_id)
                if existing_doc is None:
                    avail = [d["doc_id"] for d in self._doc_summaries()]
                    hint = (", ".join(avail[:8]) if avail else ("无" if zh else "none"))
                    msg = (
                        f"未找到已索引手册 '{doc_id}'（当前可用手册：{hint}）。"
                        if zh
                        else f"Indexed manual '{doc_id}' not found (available: {hint})."
                    )
                    return {"content": [{"type": "text", "text": msg}], "isError": True}

            if query:
                hits = self.registry.index.search(query, doc_id=doc_id, limit=6)
                hits_data = [h.to_dict() for h in hits]
                if hits:
                    top = hits[0]
                    doc_id = top.doc_id
                    page = top.page
                    hl_lines = list(range(top.line_no, min(top.line_end, top.line_no + _MAX_HIGHLIGHT_LINES - 1) + 1))
                    banner_title = f"已定位 {top.citation}" if zh else f"Located {top.citation}"
                    banner_sub = top.text
            elif args.get("line_start"):
                ls = max(1, int(args["line_start"]))
                le = max(ls, min(ls + _MAX_HIGHLIGHT_LINES - 1, int(args.get("line_end") or ls)))
                hl_lines = list(range(ls, le + 1))
            elif zh and not doc_id:
                # Prefer Chinese excerpt when opening default viewer in Chinese mode
                docs = self._doc_summaries()
                zh_doc = next((d["doc_id"] for d in docs if "ZH" in d["doc_id"].upper()), None)
                if zh_doc:
                    doc_id = zh_doc

            viewer = self._build_viewer_state(
                doc_id=doc_id,
                page=page,
                highlight_lines=hl_lines,
                hits=hits_data,
                banner_title=banner_title,
                banner_subtitle=banner_sub,
                query=query,
                lang=eff_lang,
                budget_for_model=True,
            )
            if viewer is None:
                msg = "尚未索引任何 PDF 手册，请先调用 index_pdf_manual。" if zh else "No PDF manuals indexed yet. Call index_pdf_manual first."
                return {
                    "content": [{"type": "text", "text": msg}],
                    "structuredContent": {"docs": [], "empty": True, "lang": eff_lang},
                }
            text_summary = (
                (f"已打开 {viewer['doc_id']} 第 {viewer['page']}/{viewer['page_count']} 页。" + (f" 已高亮行 {hl_lines}。" if hl_lines else ""))
                if zh
                else (f"Opened {viewer['doc_id']} Page {viewer['page']}/{viewer['page_count']}." + (f" Highlighted lines {hl_lines}." if hl_lines else ""))
            )
            return {"content": [{"type": "text", "text": text_summary}], "structuredContent": {"viewer_state": viewer}}

        if name == "search_manual":
            query = str(args.get("query") or "").strip()
            doc_id = args.get("doc_id")
            limit = int(args.get("limit") or 5)
            hits = self.registry.index.search(query, doc_id=doc_id, limit=limit)
            hits_data = [h.to_dict() for h in hits]
            if not hits:
                msg = f"未在手册中找到与 '{query}' 匹配的内容。" if zh else f"No manual matches found for '{query}'."
                return {
                    "content": [{"type": "text", "text": msg}],
                    "structuredContent": {"hits": [], "docs": self._doc_summaries(), "empty": True, "lang": eff_lang},
                }

            top = hits[0]
            viewer = self._build_viewer_state(
                doc_id=top.doc_id,
                page=top.page,
                highlight_lines=list(range(top.line_no, min(top.line_end, top.line_no + _MAX_HIGHLIGHT_LINES - 1) + 1)),
                hits=hits_data,
                banner_title=f"最佳匹配 {top.citation}" if zh else f"Top Hit {top.citation}",
                banner_subtitle=top.text,
                query=query,
                lang=eff_lang,
                budget_for_model=True,
            )
            header = f"共找到 {len(hits)} 条与 `{query}` 匹配的手册原文：" if zh else f"Found {len(hits)} hit(s) for `{query}`:"
            lines_out = [header]
            for idx, h in enumerate(hits, start=1):
                ctx = " | ".join(f"L{c['line_no']}: {c['text']}" for c in h.context_lines)
                ctx_lbl = "上下文" if zh else "Context"
                lines_out.append(f"{idx}. {h.citation} {h.text}\n   {ctx_lbl}: {ctx}")
            return {
                "content": [{"type": "text", "text": "\n".join(lines_out)}],
                "structuredContent": {"hits": hits_data, "viewer_state": viewer},
            }

        if name == "index_pdf_manual":
            res = self.registry.import_path(
                raw_path=args["path"],
                doc_id=args.get("doc_id"),
                title=args.get("title"),
                force=True,
            )
            if res["mode"] == "directory":
                msg = (
                    f"已扫描目录 `{res['path']}`：新索引 {len(res['imported'])} 本、命中缓存 {len(res['cached'])} 本、失败 {len(res['errors'])} 本。"
                    if zh
                    else f"Scanned '{res['path']}': indexed {len(res['imported'])}, cached {len(res['cached'])}, errors {len(res['errors'])}."
                )
            else:
                msg = (
                    f"已索引 `{res['doc_id']}`（{res['page_count']} 页，{res['line_count']} 行，状态={res['status']}）。"
                    if zh
                    else f"Indexed '{res['doc_id']}' ({res['page_count']} pages, {res['line_count']} lines, status={res['status']})."
                )
            return {
                "content": [{"type": "text", "text": msg}],
                "structuredContent": res,
            }

        if name == "lookup_register":
            if self.registry.svd_db is None:
                msg = (
                    "工作区尚未加载 CMSIS-SVD 文件。请先调用 `fetch_stm32_data(part=\"STM32F103C8Tx\")` 拉取官方 SVD，或传入本地 `svd_path`。"
                    if zh
                    else "No CMSIS-SVD file loaded in workspace. Call `fetch_stm32_data(part='STM32F103C8Tx')` or pass a local `svd_path` first."
                )
                return {"content": [{"type": "text", "text": msg}], "isError": True}
            query = str(args["query"])
            periph = args.get("peripheral")
            decode_hex = args.get("decode_hex")
            regs = self.registry.svd_db.lookup_register(query, peripheral=periph, limit=5)
            decoded = None
            if decode_hex and regs:
                decoded = self.registry.svd_db.decode_register_value(regs[0]["peripheral"], regs[0]["register"], decode_hex)

            # Jump manual viewer to matching register section if found in PDFs
            viewer = None
            manual_hits = self.registry.index.search(query.replace("->", "_"), limit=3)
            if manual_hits:
                top = manual_hits[0]
                viewer = self._build_viewer_state(
                    doc_id=top.doc_id,
                    page=top.page,
                    highlight_lines=[top.line_no],
                    hits=[h.to_dict() for h in manual_hits],
                    banner_title=f"Register {regs[0]['full_name']} @ {regs[0]['absolute_address']}" if regs else top.citation,
                    banner_subtitle=top.citation,
                    query=query,
                    lang=eff_lang,
                    budget_for_model=True,
                )

            payload = {"registers": regs, "decoded": decoded, "manual_citations": [h.citation for h in manual_hits]}
            if viewer is not None:
                payload["viewer_state"] = viewer
            return {
                "content": [{"type": "text", "text": json.dumps({"registers": regs, "decoded": decoded, "manual_citations": [h.citation for h in manual_hits]}, indent=2)}],
                "structuredContent": payload,
            }

        if name == "lookup_pin_af":
            if self.registry.pin_db is None:
                msg = (
                    "工作区尚未加载 STM32 引脚复用 XML 数据库。请先调用 `fetch_stm32_data(part=\"STM32F103C8Tx\")` 拉取，或传入本地 `pin_xml_path`。"
                    if zh
                    else "No STM32 Pin XML database loaded. Call `fetch_stm32_data(part='STM32F103C8Tx')` or pass a local `pin_xml_path` first."
                )
                return {"content": [{"type": "text", "text": msg}], "isError": True}
            res = self.registry.pin_db.lookup(str(args["query"]))
            return {"content": [{"type": "text", "text": json.dumps(res, indent=2)}], "structuredContent": res}

        if name == "calc_peripheral_timing":
            mode = args["mode"]
            clk_mhz = float(args["clk_mhz"])
            if mode == "tim_deadtime":
                if "target_ns" not in args:
                    raise KeyError("target_ns")
                res = calc_tim_deadtime(clk_mhz, float(args["target_ns"]), int(args.get("ckd_div") or 1))
            elif mode == "tim_pwm":
                if "target_freq_hz" not in args:
                    raise KeyError("target_freq_hz")
                res = calc_tim_pwm(clk_mhz, float(args["target_freq_hz"]), float(args.get("duty_percent") or 50.0))
            elif mode == "uart_baud":
                if "baudrate" not in args:
                    raise KeyError("baudrate")
                res = calc_uart_baud(clk_mhz, int(args["baudrate"]), int(args.get("oversampling") or 16))
            elif mode == "can_bittiming":
                res = calc_can_bittiming(
                    clk_mhz,
                    float(args.get("bitrate_kbps") or 500.0),
                    float(args.get("sample_point_pct") or 87.5),
                    int(args.get("sjw") or 1),
                )
            elif mode == "fdcan_bittiming":
                res = calc_fdcan_bittiming(
                    clk_mhz,
                    float(args.get("bitrate_kbps") or 500.0),
                    float(args.get("data_kbps") or 2000.0),
                    float(args.get("sample_point_pct") or 87.5),
                )
            else:
                return {"content": [{"type": "text", "text": f"Unsupported mode: {mode}"}], "isError": True}
            return {"content": [{"type": "text", "text": json.dumps(res, indent=2, ensure_ascii=False)}], "structuredContent": res}

        if name == "decode_fault_registers":
            svd_db = self.registry.get_svd_for_mcu(args.get("mcu"))
            res = decode_cortex_m_fault(
                cfsr=args.get("cfsr") or 0,
                hfsr=args.get("hfsr") or 0,
                mmfar=args.get("mmfar"),
                bfar=args.get("bfar"),
                svd_db=svd_db,
                lang=eff_lang,
            )
            return {"content": [{"type": "text", "text": json.dumps(res, indent=2, ensure_ascii=False)}], "structuredContent": res}

        if name == "diff_project_configs":
            ioc_before = args.get("ioc_before")
            ioc_after = args.get("ioc_after")
            uv_before = args.get("uvprojx_before")
            uv_after = args.get("uvprojx_after")

            if bool(ioc_before) != bool(ioc_after):
                msg = (
                    "请同时提供 ioc_before 与 ioc_after 两个 .ioc 文件路径。"
                    if zh
                    else "Both 'ioc_before' and 'ioc_after' must be provided together."
                )
                return {"content": [{"type": "text", "text": msg}], "isError": True}
            if bool(uv_before) != bool(uv_after):
                msg = (
                    "请同时提供 uvprojx_before 与 uvprojx_after 两个 .uvprojx 文件路径。"
                    if zh
                    else "Both 'uvprojx_before' and 'uvprojx_after' must be provided together."
                )
                return {"content": [{"type": "text", "text": msg}], "isError": True}
            if not (ioc_before and ioc_after) and not (uv_before and uv_after):
                msg = (
                    "请至少提供一组配置对比文件：(ioc_before + ioc_after) 或 (uvprojx_before + uvprojx_after)。"
                    if zh
                    else "Provide at least one complete pair: (ioc_before + ioc_after) or (uvprojx_before + uvprojx_after)."
                )
                return {"content": [{"type": "text", "text": msg}], "isError": True}

            def _validate_cfg_file(raw_p: str, allowed_exts: tuple[str, ...], label: str) -> Path:
                p = Path(raw_p).expanduser().resolve()
                if not p.exists() or not p.is_file():
                    raise FileNotFoundError(f"{label} file not found: {raw_p}")
                if p.suffix.lower() not in allowed_exts:
                    raise ValueError(f"Invalid {label} file '{p.name}': expected {'/'.join(allowed_exts)} file.")
                return p

            ioc_d = None
            uv_d = None
            after_ioc = None
            if ioc_before and ioc_after:
                p_b = _validate_cfg_file(ioc_before, (".ioc",), "ioc_before")
                p_a = _validate_cfg_file(ioc_after, (".ioc",), "ioc_after")
                b_ioc = parse_ioc_file(p_b)
                after_ioc = parse_ioc_file(p_a)
                for label_p, parsed_obj in (("ioc_before", b_ioc), ("ioc_after", after_ioc)):
                    raw_keys = parsed_obj.get("raw") or {}
                    has_cubemx = bool(parsed_obj.get("mcu", {}).get("name")) or any(
                        str(k).startswith(("Mcu.", "MxCube.", "ProjectManager.", "RCC.", "NVIC."))
                        for k in raw_keys
                    )
                    if not has_cubemx:
                        raise ValueError(f"'{label_p}' does not appear to be a valid STM32CubeMX .ioc file.")
                ioc_d = diff_ioc(b_ioc, after_ioc, lang=eff_lang)
            if uv_before and uv_after:
                p_ub = _validate_cfg_file(uv_before, (".uvprojx", ".uvproj"), "uvprojx_before")
                p_ua = _validate_cfg_file(uv_after, (".uvprojx", ".uvproj"), "uvprojx_after")
                b_uv = parse_uvprojx_file(p_ub)
                a_uv = parse_uvprojx_file(p_ua)
                uv_d = diff_uvprojx(b_uv, a_uv, after_ioc=after_ioc, lang=eff_lang)
            md = format_diff_markdown(ioc_d, uv_d, lang=eff_lang)
            return {"content": [{"type": "text", "text": md}], "structuredContent": {"ioc_diff": ioc_d, "uvprojx_diff": uv_d, "markdown": md}}

        if name == "audit_project":
            try:
                report = audit_project(
                    ioc_path=args.get("ioc_path"),
                    uvprojx_path=args.get("uvprojx_path"),
                    path=args.get("path"),
                    target_name=args.get("target_name"),
                    include_backups=bool(args.get("include_backups", False)),
                    svd_resolver=self.registry.get_svd_for_mcu,
                    pin_db_resolver=self.registry.get_pin_db_for_mcu,
                    manual_index=self.registry.index,
                    lang=eff_lang,
                )
            except AmbiguousProjectError as amb:
                amb_dict = amb.to_dict()
                cand_lines = []
                if zh:
                    cand_lines.append(
                        f"目录 `{amb.directory}` 下发现多个工程文件，请指定具体路径重新调用 `audit_project`："
                    )
                    for entry in amb.candidate_entries:
                        cand_lines.append(f"- [{entry['kind']}] {entry['rel_path']}")
                    if amb.ignored_count:
                        cand_lines.append(f"（已自动忽略 {amb.ignored_count} 个副本/备份文件；如需包含请传 include_backups=true）")
                else:
                    cand_lines.append(
                        f"Multiple MCU project files found under `{amb.directory}`. Re-run `audit_project` with an explicit file or subdirectory:"
                    )
                    for entry in amb.candidate_entries:
                        cand_lines.append(f"- [{entry['kind']}] {entry['rel_path']}")
                    if amb.ignored_count:
                        cand_lines.append(f"({amb.ignored_count} backup/copy file(s) ignored; pass include_backups=true to include)")
                return {
                    "content": [{"type": "text", "text": "\n".join(cand_lines)}],
                    "structuredContent": amb_dict,
                    "isError": False,
                }

            viewer = None
            cite = report.get("primary_citation")
            if isinstance(cite, dict) and cite.get("doc_id") and cite.get("page"):
                cited_finding = next(
                    (f for f in report.get("findings", []) if f.get("citation") is not None),
                    report["findings"][0] if report.get("findings") else None,
                )
                f_title = (
                    cited_finding.get("title", "Audit")
                    if isinstance(cited_finding, dict)
                    else cite.get("citation", "Audit")
                )
                f_sev = cited_finding.get("severity", "WARN") if isinstance(cited_finding, dict) else "WARN"
                line_no = int(cite.get("line_no", 1) or 1)
                line_end = int(cite.get("line_end", line_no) or line_no)
                viewer = self._build_viewer_state(
                    doc_id=cite["doc_id"],
                    page=int(cite["page"]),
                    highlight_lines=list(range(line_no, min(max(line_no, line_end), line_no + _MAX_HIGHLIGHT_LINES - 1) + 1)),
                    banner_title=(f"审计命中: {f_title}" if zh else f"Audit Finding: {f_title}"),
                    banner_subtitle=cite.get("citation", ""),
                    banner_severity=f_sev,
                    lang=eff_lang,
                    budget_for_model=True,
                )
            proj_label = (
                report.get("mcu", {}).get("user_name")
                or report.get("mcu", {}).get("name")
                or report.get("ioc_file")
                or report.get("uvprojx_file")
                or "MCU Project"
            )
            mode_tag = report.get("mode", "dual")
            hdr = (
                f"{proj_label} [{mode_tag}] 硬件审计报告：共 {report['finding_count']} 项告警（严重 CRITICAL：{report['critical_count']} 项）"
                if zh
                else f"Hardware Audit for {proj_label} [{mode_tag}]: {report['finding_count']} finding(s) ({report['critical_count']} CRITICAL)"
            )
            lines_txt = [hdr]
            for idx, f in enumerate(report["findings"], start=1):
                c_str = f" {f['citation']['citation']}" if f.get("citation") else ""
                lines_txt.append(f"{idx}. [{f['severity']}] {f['title']}{c_str}\n   {f['detail']}")
            if report.get("skipped"):
                skip_str = ", ".join(f"{s['reason']}({s['count']})" for s in report["skipped"])
                lines_txt.append(f"跳过规则组：{skip_str}" if zh else f"Skipped rule groups: {skip_str}")
            payload = dict(report)
            if viewer is not None:
                payload["viewer_state"] = viewer
            return {"content": [{"type": "text", "text": "\n".join(lines_txt)}], "structuredContent": payload}

        if name == "analyze_project":
            try:
                analysis = analyze_project(
                    ioc_path=args.get("ioc_path"),
                    uvprojx_path=args.get("uvprojx_path"),
                    path=args.get("path"),
                    target_name=args.get("target_name"),
                    goal=args.get("goal"),
                    include_backups=bool(args.get("include_backups", False)),
                    include_map=bool(args.get("include_map", True)),
                    svd_resolver=self.registry.get_svd_for_mcu,
                    pin_db_resolver=self.registry.get_pin_db_for_mcu,
                    manual_index=self.registry.index,
                    lang=eff_lang,
                )
            except AmbiguousProjectError as amb:
                amb_dict = amb.to_dict()
                cand_lines = [
                    (
                        f"目录 `{amb.directory}` 下发现多个工程文件，请指定具体路径重新调用 `analyze_project`："
                        if zh
                        else f"Multiple MCU project files found under `{amb.directory}`. Re-run `analyze_project` with an explicit path:"
                    )
                ]
                for entry in amb.candidate_entries:
                    cand_lines.append(f"- [{entry['kind']}] {entry['rel_path']}")
                return {
                    "content": [{"type": "text", "text": "\n".join(cand_lines)}],
                    "structuredContent": amb_dict,
                    "isError": False,
                }

            hp = analysis["architecture"]["hardware_profile"]
            er = analysis["errors_and_readiness"]
            opts = analysis["optimizations"]
            kit = analysis["github_search_kit"]
            mem = hp.get("memory_usage", {})
            mem_str = (
                f"Flash {mem['flash_pct']}% ({mem['flash_used_bytes']}B), RAM {mem['ram_pct']}% ({mem['ram_used_bytes']}B)"
                if mem.get("map_available")
                else ("未发现 .map 文件" if zh else "no .map file")
            )
            summary_lines = [
                (
                    f"全景项目分析 [{analysis['mode']}] — MCU: {hp['mcu']} ({hp['series']}, {hp['core']}) | 测试就绪度: {er['test_readiness']}"
                    if zh
                    else f"Panoramic Project Analysis [{analysis['mode']}] — MCU: {hp['mcu']} ({hp['series']}, {hp['core']}) | Readiness: {er['test_readiness']}"
                ),
                f"- {er['readiness_reason']}",
                (
                    f"- 告警: {er['finding_count']} 项（CRITICAL {er['summary_by_severity']['CRITICAL']}, HIGH {er['summary_by_severity']['HIGH']}, WARN {er['summary_by_severity']['WARN']}） | 可优化项: {len(opts)} 项 | 内存占用: {mem_str}"
                    if zh
                    else f"- Findings: {er['finding_count']} (CRITICAL {er['summary_by_severity']['CRITICAL']}, HIGH {er['summary_by_severity']['HIGH']}, WARN {er['summary_by_severity']['WARN']}) | Optimizations: {len(opts)} | Memory: {mem_str}"
                ),
                (
                    f"- 脱敏 GitHub 推荐检索词: {kit['queries'][0]['query']}"
                    if zh
                    else f"- Sanitized GitHub reference query: {kit['queries'][0]['query']}"
                ),
            ]
            if er.get("goal_focus") and er["goal_focus"].get("matched_findings"):
                summary_lines.append(
                    (
                        f"- 目标聚焦（{er['goal_focus']['goal']}）命中 {len(er['goal_focus']['matched_findings'])} 项直接相关问题"
                        if zh
                        else f"- Goal focus ({er['goal_focus']['goal']}): {len(er['goal_focus']['matched_findings'])} directly related finding(s)"
                    )
                )
            return {
                "content": [{"type": "text", "text": "\n".join(summary_lines)}],
                "structuredContent": analysis,
            }

        if name == "search_similar_github_projects":
            kit_from_proj = None
            if args.get("path") or args.get("ioc_path") or args.get("uvprojx_path"):
                try:
                    analysis = analyze_project(
                        ioc_path=args.get("ioc_path"),
                        uvprojx_path=args.get("uvprojx_path"),
                        path=args.get("path"),
                        include_map=False,
                        lang=eff_lang,
                    )
                    kit_from_proj = analysis["github_search_kit"]
                except AmbiguousProjectError as amb:
                    return {
                        "content": [{"type": "text", "text": str(amb)}],
                        "structuredContent": amb.to_dict(),
                        "isError": False,
                    }

            res = search_similar_github_projects(
                query=args.get("query"),
                mcu=args.get("mcu"),
                peripherals=args.get("peripherals"),
                modules=args.get("modules"),
                github_search_kit=kit_from_proj,
                min_stars=int(args.get("min_stars", 10)),
                limit=int(args.get("limit", 5)),
                cache_dir=self.registry.data_dir,
                lang=eff_lang,
            )
            if res.get("degraded"):
                txt = (
                    f"GitHub API 暂不可用（已优雅降级）：{res['degrade_reason']}\n"
                    f"请宿主 AI Agent 直接使用脱敏查询词检索：{res['github_search_kit']['queries'][0]['query']}"
                    if zh
                    else f"GitHub API unavailable (gracefully degraded): {res['degrade_reason']}\n"
                    f"Host AI Agent can search directly with sanitized query: {res['github_search_kit']['queries'][0]['query']}"
                )
            else:
                lines = [
                    (
                        f"GitHub 同类参考工程检索（query: `{res['query']}`，命中 {len(res['repositories'])} 个{'，命中本地缓存' if res['cached'] else ''}）："
                        if zh
                        else f"Similar GitHub MCU Projects (query: `{res['query']}`, {len(res['repositories'])} result(s){' [cached]' if res['cached'] else ''}):"
                    )
                ]
                for i, repo in enumerate(res["repositories"], start=1):
                    lines.append(
                        f"{i}. {repo['full_name']} (★{repo['stars']}, {repo['language'] or 'C'}) — {repo['html_url']}\n   {repo['description']}"
                    )
                txt = "\n".join(lines)
            return {"content": [{"type": "text", "text": txt}], "structuredContent": res, "isError": False}

        if name == "fetch_stm32_data":
            res = fetch_stm32_open_data(
                str(args["part"]),
                self.registry.data_dir,
                pin_xml_path=args.get("pin_xml_path"),
                svd_path=args.get("svd_path"),
            )
            res["svd_loaded"] = False
            res["pin_db_loaded"] = False
            if res.get("svd_file"):
                try:
                    svd_db = self.registry.register_svd(res["svd_file"])
                    res["svd_loaded"] = True
                    res["svd_peripherals"] = len(svd_db.peripherals)
                    if svd_db.warnings:
                        res["svd_warnings"] = svd_db.warnings[:10]
                except Exception as exc:
                    res["errors"].append(f"SVD parse failed: {exc}")
            if res.get("pin_xml"):
                try:
                    pin_db = self.registry.register_pin_xml(res["pin_xml"])
                    res["pin_db_loaded"] = True
                    res["pin_count"] = len(pin_db.pins)
                    if pin_db.warnings:
                        res["pin_warnings"] = pin_db.warnings[:10]
                except Exception as exc:
                    res["errors"].append(f"Pin XML parse failed: {exc}")
            return {
                "content": [{"type": "text", "text": json.dumps(res, indent=2, ensure_ascii=False)}],
                "structuredContent": res,
            }

        if name == "app_list_docs":
            docs = self._doc_summaries()
            return {"content": [{"type": "text", "text": json.dumps(docs)}], "structuredContent": {"docs": docs}}

        if name == "app_render_page":
            target_doc_id = str(args["doc_id"]).strip()
            existing_doc = self.registry.index.get_document(target_doc_id)
            if existing_doc is None:
                avail = [d["doc_id"] for d in self._doc_summaries()]
                hint = ", ".join(avail[:8]) if avail else ("无" if zh else "none")
                msg = (
                    f"未找到已索引手册 '{target_doc_id}'（当前可用手册：{hint}）。"
                    if zh
                    else f"Indexed manual '{target_doc_id}' not found (available: {hint})."
                )
                return {"content": [{"type": "text", "text": msg}], "isError": True}
            viewer = self._build_viewer_state(
                doc_id=target_doc_id,
                page=int(args["page"]),
                highlight_lines=[int(x) for x in (args.get("highlight_lines") or [])],
                lang=eff_lang,
                include_toc=bool(args.get("include_toc", False)),
                dpi=int(args.get("dpi") or 125),
            )
            return {
                "content": [{"type": "text", "text": f"Rendered {target_doc_id} page {viewer['page']}"}],
                "structuredContent": {"viewer_state": viewer},
            }

        if name == "app_search_in_doc":
            query = str(args["query"])
            scope_doc = args.get("doc_id") or None
            limit = max(1, min(30, int(args.get("limit") or 12)))
            hits = self.registry.index.search(query, doc_id=scope_doc, limit=limit)
            hits_data = [h.to_dict() for h in hits]
            if hits:
                top = hits[0]
                viewer = self._build_viewer_state(
                    doc_id=top.doc_id,
                    page=top.page,
                    highlight_lines=list(range(top.line_no, top.line_end + 1)),
                    hits=hits_data,
                    banner_title=f"已定位 {top.citation}" if zh else f"Located {top.citation}",
                    banner_subtitle=top.text,
                    query=query,
                    lang=eff_lang,
                )
            else:
                fallback_doc = scope_doc or args.get("fallback_doc_id")
                viewer = self._build_viewer_state(
                    doc_id=fallback_doc,
                    page=1,
                    hits=[],
                    banner_title=f"未找到 '{query}'" if zh else f"No hits for '{query}'",
                    banner_subtitle=(
                        "可点击工具栏「+ 导入」添加更多本地芯片手册 PDF"
                        if zh
                        else "Click '+ Import' in the toolbar to add more local PDF manuals"
                    ),
                    query=query,
                    lang=eff_lang,
                )
            return {
                "content": [{"type": "text", "text": f"Found {len(hits_data)} hits"}],
                "structuredContent": {"viewer_state": viewer},
            }

        if name == "app_import_pdf_chunk":
            res = self.registry.import_pdf_chunk(
                filename=str(args["filename"]),
                chunk_b64=str(args["chunk_b64"]),
                chunk_index=int(args.get("chunk_index") or 0),
                total_chunks=int(args.get("total_chunks") or 1),
                upload_id=args.get("upload_id"),
                doc_id=args.get("doc_id"),
                title=args.get("title"),
            )
            payload: dict[str, Any] = {"import_result": res}
            if res.get("status") == "indexed":
                viewer = self._build_viewer_state(
                    doc_id=res["doc_id"],
                    page=1,
                    banner_title=(
                        f"已导入并索引 {res['doc_id']}（{res['page_count']} 页）"
                        if zh
                        else f"Imported & indexed {res['doc_id']} ({res['page_count']} pages)"
                    ),
                    banner_subtitle=res.get("title") or res["doc_id"],
                    lang=eff_lang,
                    include_toc=True,
                )
                payload["viewer_state"] = viewer
            return {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                "structuredContent": payload,
            }

        if name == "app_import_path":
            res = self.registry.import_path(raw_path=args["path"], force=False)
            docs = self._doc_summaries()
            primary = res.get("primary_doc_id")
            viewer = None
            if primary:
                if res["mode"] == "directory":
                    b_title = (
                        f"已导入目录：{len(res['imported'])} 本新索引，{len(res['cached'])} 本已存在"
                        if zh
                        else f"Imported folder: {len(res['imported'])} indexed, {len(res['cached'])} cached"
                    )
                else:
                    b_title = (
                        f"已导入 {primary}（{res.get('page_count', '?')} 页）"
                        if zh
                        else f"Imported {primary} ({res.get('page_count', '?')} pages)"
                    )
                viewer = self._build_viewer_state(
                    doc_id=primary,
                    page=1,
                    banner_title=b_title,
                    banner_subtitle=res["path"],
                    lang=eff_lang,
                    include_toc=True,
                )
            return {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                "structuredContent": {"import_result": res, "docs": docs, "viewer_state": viewer},
            }

        if name == "app_rescan_workspace":
            res = self.registry.rescan_manuals()
            docs = self._doc_summaries()
            return {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                "structuredContent": {"rescan_result": res, "docs": docs},
            }

        if name == "app_delete_doc":
            doc_id = str(args["doc_id"])
            active_doc_id = str(args.get("active_doc_id") or "").strip() or None
            active_page = max(1, int(args.get("active_page") or 1))
            removed = self.registry.remove_document(doc_id, delete_managed_file=False)
            docs = self._doc_summaries()
            doc_ids = {d["doc_id"] for d in docs}
            if docs:
                if active_doc_id and active_doc_id != doc_id and active_doc_id in doc_ids:
                    viewer = self._build_viewer_state(
                        doc_id=active_doc_id,
                        page=active_page,
                        lang=eff_lang,
                        include_toc=False,
                    )
                else:
                    viewer = self._build_viewer_state(lang=eff_lang, include_toc=True)
            else:
                viewer = None
            sc_payload: dict[str, Any] = {
                "removed": removed,
                "doc_id": doc_id,
                "docs": docs,
                "viewer_state": viewer,
            }
            if not docs:
                sc_payload["empty"] = True
                sc_payload["lang"] = eff_lang
            return {
                "content": [{"type": "text", "text": f"Removed '{doc_id}': {removed}"}],
                "structuredContent": sc_payload,
            }

        if name == "app_copy_to_clipboard":
            text = str(args["text"])
            ok, backend = copy_to_os_clipboard(text)
            return {
                "content": [{"type": "text", "text": f"Clipboard copy ({backend}): {'ok' if ok else 'failed'}"}],
                "structuredContent": {"ok": ok, "backend": backend, "length": len(text)},
            }

        if name == "app_workspace_status":
            status_payload = self._build_workspace_status(args.get("workspace"))
            return {
                "content": [{"type": "text", "text": json.dumps(status_payload, ensure_ascii=False)}],
                "structuredContent": status_payload,
            }

        if name == "app_manual_catalog":
            cat = search_manual_catalog(query=str(args.get("query") or ""), vendor=str(args.get("vendor") or ""))
            return {
                "content": [{"type": "text", "text": json.dumps(cat, ensure_ascii=False)}],
                "structuredContent": cat,
            }

        if name == "app_load_starter_pack":
            res = self.registry.load_starter_pack()
            docs = self._doc_summaries()
            preferred_doc = next((d["doc_id"] for d in docs if "RM0440" in d["doc_id"].upper()), docs[0]["doc_id"] if docs else None)
            viewer = None
            if preferred_doc:
                target_page = 2 if "RM0440" in preferred_doc.upper() else 1
                hl = [11] if "RM0440" in preferred_doc.upper() else []
                viewer = self._build_viewer_state(
                    doc_id=preferred_doc,
                    page=target_page,
                    highlight_lines=hl,
                    banner_title=(
                        "已加载内置开箱体验手册（STM32G4 RM0440 + STM32F407 中文节选）"
                        if zh
                        else "Loaded built-in starter manuals (STM32G4 RM0440 + STM32F407 ZH)"
                    ),
                    banner_subtitle="26.4.18 TIM1/TIM8/TIM20 break and dead-time register (TIMx_BDTR)",
                    lang=eff_lang,
                    include_toc=True,
                )
            return {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                "structuredContent": {"starter_result": res, "docs": docs, "viewer_state": viewer},
            }

        if name == "app_import_url":
            res = self.registry.import_url(
                url=str(args["url"]),
                filename=args.get("filename"),
                doc_id=args.get("doc_id"),
            )
            docs = self._doc_summaries()
            viewer = self._build_viewer_state(
                doc_id=res["doc_id"],
                page=1,
                banner_title=(
                    f"已在线下载并索引 {res['doc_id']}（{res.get('page_count', '?')} 页）"
                    if zh
                    else f"Downloaded & indexed {res['doc_id']} ({res.get('page_count', '?')} pages)"
                ),
                banner_subtitle=res["url"],
                lang=eff_lang,
                include_toc=True,
            )
            return {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                "structuredContent": {"import_result": res, "docs": docs, "viewer_state": viewer},
            }

        return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}

    def _build_workspace_status(self, workspace_override: str | None = None) -> dict[str, Any]:
        docs = self._doc_summaries()
        ws_raw = workspace_override or (str(self.registry.workspace_dir) if self.registry.workspace_dir else None)
        ws_path = Path(ws_raw).expanduser().resolve() if ws_raw else None
        discovered_ioc: list[dict[str, Any]] = []
        discovered_uv: list[str] = []
        discovered_pdfs: list[str] = []
        skip_dirs = {".git", "node_modules", ".venv", "venv", "__pycache__", "build", "dist", ".mcu-docs", "Debug", "Release", "Objects", "Listings"}

        if ws_path and ws_path.is_dir():
            visited = 0
            for root, dirs, files in os.walk(ws_path):
                rel_depth = len(Path(root).relative_to(ws_path).parts)
                dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
                if rel_depth >= 3:
                    dirs[:] = []
                visited += 1
                if visited > 120:
                    break
                for fname in sorted(files):
                    low = fname.lower()
                    full = Path(root) / fname
                    if low.endswith(".ioc") and len(discovered_ioc) < 8:
                        mcu_part = ""
                        try:
                            parsed = parse_ioc_file(full)
                            mcu_part = str(parsed.get("mcu", {}).get("user_name") or parsed.get("mcu", {}).get("name") or "")
                        except Exception:
                            mcu_part = ""
                        discovered_ioc.append({"path": str(full), "name": fname, "mcu": mcu_part})
                    elif low.endswith(".uvprojx") and len(discovered_uv) < 8:
                        discovered_uv.append(str(full))
                    elif low.endswith(".pdf") and len(discovered_pdfs) < 12:
                        discovered_pdfs.append(str(full))

        unique_mcus = list(dict.fromkeys(f["mcu"] for f in discovered_ioc if f.get("mcu")))
        return {
            "version": __version__,
            "workspace": str(ws_path) if ws_path else None,
            "data_dir": str(self.registry.data_dir),
            "docs_dir": str(self.registry.docs_dir) if self.registry.docs_dir else None,
            "docs": docs,
            "svds": [p.name for p in self.registry.svd_files],
            "pin_files": [p.name for p in self.registry.pin_files],
            "discovered": {
                "ioc_files": discovered_ioc,
                "unique_mcus": unique_mcus,
                "uvprojx_files": discovered_uv,
                "pdf_files": discovered_pdfs,
            },
        }


def run_stdio_server(server: McpDocsServer) -> None:
    """Run newline-delimited JSON-RPC 2.0 loop over binary stdin/stdout streams."""
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer
    while True:
        raw_line = stdin_buf.readline(_MAX_STDIO_LINE_BYTES + 1)
        if not raw_line:
            break
        if len(raw_line) > _MAX_STDIO_LINE_BYTES and not raw_line.endswith(b"\n"):
            while True:
                discard = stdin_buf.readline(65536)
                if not discard or discard.endswith(b"\n"):
                    break
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Request exceeds maximum line size limit."},
            }
            stdout_buf.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            stdout_buf.flush()
            continue
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            stdout_buf.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            stdout_buf.flush()
            continue

        resp = server.handle_request(req)
        if resp is not None:
            stdout_buf.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            stdout_buf.flush()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="mcu-docs-mcp stdio MCP server")
    parser.add_argument("--data-dir", default=None, help="Directory for SQLite manual index")
    parser.add_argument("--workspace", default=None, help="Workspace directory to auto-scan PDFs/SVD/Pins")
    parser.add_argument("--docs-dir", default=None, help="Explicit manual PDF directory")
    parser.add_argument("--demo-dir", default=None, help="Optional demo dataset directory")
    parser.add_argument("--viewer-html", default=None, help="Override path to viewer.html for live UI dev")
    parser.add_argument("--lang", choices=["auto", "zh", "en"], default=None, help="Default UI/output language")
    args = parser.parse_args(argv)

    registry = WorkspaceRegistry(
        data_dir=args.data_dir,
        workspace_dir=args.workspace,
        docs_dir=args.docs_dir,
        demo_dir=args.demo_dir,
    )
    server = McpDocsServer(registry=registry, viewer_html_path=args.viewer_html, default_lang=args.lang)
    try:
        run_stdio_server(server)
    finally:
        registry.close()


def main_zh(argv: list[str] | None = None) -> None:
    """Zero-config Simplified Chinese entrypoint (`mcu-docs-mcp-zh`)."""
    os.environ.setdefault("MCU_DOCS_LANG", "zh")
    main(argv)


if __name__ == "__main__":
    main()
