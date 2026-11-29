"""DeepSeek Agent Harness (V3 deepseek-chat / R1 deepseek-reasoner) wired directly to mcu-docs-mcp tools."""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Callable
import urllib.error
import urllib.request

from .i18n import resolve_lang
from .mcp_server import McpDocsServer
from .web_viewer import LocalViewerServer

DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"

SYSTEM_PROMPT_ZH = (
    "你是一名严谨的嵌入式 MCU/STM32 固件与硬件专家，挂载了 mcu-docs-mcp 确定性工具集。\n"
    "必须严格遵守以下工程规范：\n"
    "1. 绝不凭记忆猜测寄存器地址、位域偏移或芯片勘误，必须调用 `lookup_register`、`search_manual`、`audit_project`。\n"
    "2. 绝不心算 `TIMx_BDTR.DTG[7:0]` 四段非线性死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`CAN_BTR` 或 `FDCAN` 时序，必须调用 `calc_peripheral_timing`。\n"
    "3. 遇到 Cortex-M HardFault 寄存器转储（CFSR/HFSR/BFAR/MMFAR），必须调用 `decode_fault_registers` 并交叉反查 SVD 地址。\n"
    "4. 凡是手册检索或审计返回了引用，必须在回答中保留精确的 `[DocID §Section, P.Page, L.Line]` 引用编号。\n"
)

SYSTEM_PROMPT_EN = (
    "You are a rigorous embedded MCU/STM32 firmware and hardware engineer connected to the mcu-docs-mcp deterministic tool suite.\n"
    "Follow these strict rules:\n"
    "1. Never guess register addresses, bitfield offsets, or silicon errata from memory; always call `lookup_register`, `search_manual`, or `audit_project`.\n"
    "2. Never hand-compute nonlinear `TIMx_BDTR.DTG[7:0]` dead-time, PWM `PSC/ARR/CCR`, `USART_BRR`, `CAN_BTR`, or `FDCAN` timing; always call `calc_peripheral_timing`.\n"
    "3. For Cortex-M HardFault dumps (CFSR/HFSR/BFAR/MMFAR), always call `decode_fault_registers` to cross-resolve faulting addresses against SVD.\n"
    "4. Always include exact `[DocID §Section, P.Page, L.Line]` citations returned by manual search or audit tools.\n"
)


def build_deepseek_tools() -> list[dict[str, Any]]:
    """Convert all model-facing mcu-docs-mcp tool definitions into DeepSeek/OpenAI function-calling schema."""
    tools: list[dict[str, Any]] = []
    for t in McpDocsServer._tool_definitions():
        vis = t.get("_meta", {}).get("ui", {}).get("visibility")
        if vis == ["app"]:
            continue
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description") or t.get("title") or t["name"],
                    "parameters": t.get("inputSchema") or {"type": "object", "properties": {}},
                },
            }
        )
    return tools


def _default_http_post(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"DeepSeek API HTTP {exc.code}: {err_body}") from exc


class DeepSeekHarness:
    """Multi-turn DeepSeek V3/R1 tool-calling harness with reasoning_content preservation and live PDF viewer sync."""

    def __init__(
        self,
        mcp_server: McpDocsServer,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        lang: str | None = None,
        max_turns: int = 10,
        viewer_bridge: LocalViewerServer | None = None,
        http_post: Callable[[str, dict[str, str], dict[str, Any]], dict[str, Any]] | None = None,
        on_tool_call: Callable[[str, dict[str, Any], dict[str, Any]], None] | None = None,
    ) -> None:
        self.mcp_server = mcp_server
        self.api_key = api_key if api_key is not None else os.environ.get("DEEPSEEK_API_KEY", "")
        self.base_url = (base_url or os.environ.get("DEEPSEEK_BASE_URL") or DEFAULT_DEEPSEEK_BASE_URL).rstrip("/")
        self.model = model or os.environ.get("DEEPSEEK_MODEL") or DEFAULT_DEEPSEEK_MODEL
        self.lang = resolve_lang(lang or mcp_server.default_lang)
        self.max_turns = max(1, int(max_turns))
        self.viewer_bridge = viewer_bridge
        self._http_post = http_post or _default_http_post
        self._on_tool_call = on_tool_call
        self.tools = build_deepseek_tools()
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT_ZH if self.lang == "zh" else SYSTEM_PROMPT_EN}
        ]

    def reset(self) -> None:
        self.messages = [self.messages[0]]

    def _endpoint_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def _execute_mcp_tool(self, name: str, raw_args: str | dict[str, Any]) -> str:
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args) if raw_args.strip() else {}
            except json.JSONDecodeError as exc:
                return json.dumps({"error": f"Invalid JSON arguments for {name}: {exc}"}, ensure_ascii=False)
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            args = {}

        res = self.mcp_server._call_tool(name, args)
        sc = res.get("structuredContent")
        if isinstance(sc, dict) and isinstance(sc.get("viewer_state"), dict) and self.viewer_bridge is not None:
            self.viewer_bridge.push_viewer_state(sc["viewer_state"])

        if self._on_tool_call is not None:
            self._on_tool_call(name, args, res)

        # Return concise text content to the LLM (never bloat tokens with base64 PNGs!)
        parts = [c.get("text", "") for c in res.get("content", []) if isinstance(c, dict) and c.get("type") == "text"]
        text_out = "\n".join(p for p in parts if p).strip()
        if not text_out:
            text_out = json.dumps({"isError": bool(res.get("isError"))}, ensure_ascii=False)
        return text_out

    def run_turn(self, user_prompt: str) -> dict[str, Any]:
        """Execute one user prompt through DeepSeek with full multi-turn MCP tool calling."""
        if not self.api_key and self._http_post is _default_http_post:
            raise ValueError(
                "DEEPSEEK_API_KEY is not set. Export DEEPSEEK_API_KEY or pass --api-key."
            )

        self.messages.append({"role": "user", "content": user_prompt})
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        tool_trace: list[dict[str, Any]] = []
        reasoning_chunks: list[str] = []

        for _ in range(self.max_turns):
            payload: dict[str, Any] = {
                "model": self.model,
                "messages": self.messages,
                "tools": self.tools,
                "tool_choice": "auto",
            }
            resp = self._http_post(self._endpoint_url(), headers, payload)
            choices = resp.get("choices") or []
            if not choices:
                raise RuntimeError(f"Unexpected DeepSeek response (no choices): {resp}")
            msg = choices[0].get("message") or {}
            content = msg.get("content") or ""
            reasoning = msg.get("reasoning_content")
            tool_calls = msg.get("tool_calls") or []

            if reasoning:
                reasoning_chunks.append(str(reasoning))

            # Preserve reasoning_content for DeepSeek-R1 / V3.2 thinking compatibility!
            assistant_record: dict[str, Any] = {"role": "assistant", "content": content}
            if reasoning is not None:
                assistant_record["reasoning_content"] = reasoning
            if tool_calls:
                assistant_record["tool_calls"] = tool_calls
            self.messages.append(assistant_record)

            if not tool_calls:
                return {
                    "answer": content,
                    "reasoning": "\n".join(reasoning_chunks),
                    "tool_calls": tool_trace,
                    "model": self.model,
                    "usage": resp.get("usage") or {},
                }

            for tc in tool_calls:
                tc_id = tc.get("id") or "call_0"
                fn = tc.get("function") or {}
                fn_name = str(fn.get("name") or "")
                fn_args = fn.get("arguments") or "{}"
                tool_output = self._execute_mcp_tool(fn_name, fn_args)
                tool_trace.append({"tool": fn_name, "arguments": fn_args, "output_preview": tool_output[:300]})
                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "name": fn_name,
                        "content": tool_output,
                    }
                )

        raise RuntimeError(f"DeepSeek harness reached max_turns={self.max_turns} without final answer.")


def run_deepseek_repl(harness: DeepSeekHarness) -> int:
    zh = harness.lang == "zh"
    banner = (
        f"mcu-docs DeepSeek Harness ({harness.model}) 已启动。输入问题开始排查，支持 /docs /clear /exit。"
        if zh
        else f"mcu-docs DeepSeek Harness ({harness.model}) ready. Commands: /docs, /clear, /exit."
    )
    print(banner)
    if harness.viewer_bridge is not None:
        lbl = "本地 PDF 实时高亮阅读器：" if zh else "Live PDF Manual Viewer: "
        print(f"{lbl}{harness.viewer_bridge.url}")

    while True:
        try:
            prompt = input("\n[MCU/DeepSeek]> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not prompt:
            continue
        if prompt in {"/exit", "/quit"}:
            return 0
        if prompt == "/clear":
            harness.reset()
            print("已清空上下文。" if zh else "Conversation cleared.")
            continue
        if prompt == "/docs":
            docs = harness.mcp_server._doc_summaries()
            for d in docs:
                print(f"  - {d['doc_id']} ({d['page_count']}p): {d['title']}")
            continue

        try:
            result = harness.run_turn(prompt)
            if result["reasoning"]:
                print(f"\n--- Thinking ---\n{result['reasoning']}\n----------------")
            print(f"\n{result['answer']}")
        except Exception as exc:
            print(f"[Error] {exc}", file=sys.stderr)
