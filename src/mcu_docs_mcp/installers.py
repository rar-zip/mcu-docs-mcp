"""Idempotent host installers for OpenAI Codex CLI, VS Code MCP, and DeepSeek Harness."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any

from .deepseek_harness import build_deepseek_tools


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _default_server_command(use_uvx: bool, lang: str, workspace: Path | None) -> tuple[str, list[str], dict[str, str]]:
    env = {"MCU_DOCS_LANG": lang} if lang in {"zh", "en"} else {}
    if use_uvx:
        cmd = "uvx"
        entry = "mcu-docs-mcp-zh" if lang == "zh" else "mcu-docs-mcp"
        args = ["--from", "git+https://github.com/rar-zip/mcu-docs-mcp", entry]
    else:
        cmd = sys.executable
        args = ["-m", "mcu_docs_mcp.mcp_server"]
        if lang in {"zh", "en"}:
            args.extend(["--lang", lang])
    if workspace is not None:
        args.extend(["--workspace", str(workspace.resolve())])
    return cmd, args, env


def _toml_str(s: str) -> str:
    escaped = s.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _render_codex_toml_block(cmd: str, args: list[str], env: dict[str, str]) -> str:
    lines = [
        "[mcp_servers.mcu_docs_mcp]",
        f"command = {_toml_str(cmd)}",
        "args = [" + ", ".join(_toml_str(a) for a in args) + "]",
    ]
    if env:
        lines.append("")
        lines.append("[mcp_servers.mcu_docs_mcp.env]")
        for k, v in sorted(env.items()):
            lines.append(f"{k} = {_toml_str(v)}")
    return "\n".join(lines) + "\n"


def _upsert_codex_toml(existing_text: str, new_block: str) -> str:
    """Safely replace existing [mcp_servers.mcu_docs_mcp] (and .env) blocks without disturbing other TOML sections."""
    lines = existing_text.splitlines()
    out: list[str] = []
    skipping = False
    section_re = re.compile(r"^\s*\[([^\]]+)\]\s*$")
    for ln in lines:
        m = section_re.match(ln)
        if m:
            sec = m.group(1).strip()
            if sec == "mcp_servers.mcu_docs_mcp" or sec.startswith("mcp_servers.mcu_docs_mcp."):
                skipping = True
                continue
            skipping = False
        if not skipping:
            out.append(ln)
    base = "\n".join(out).rstrip()
    if base:
        return base + "\n\n" + new_block
    return new_block


def install_codex(
    workspace: str | Path | None = None,
    codex_home: str | Path | None = None,
    lang: str = "zh",
    use_uvx: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Install mcu-docs-mcp into OpenAI Codex CLI (~/.codex/config.toml) and ~/.codex/skills/."""
    home = Path(codex_home).expanduser().resolve() if codex_home else (Path.home() / ".codex")
    ws = Path(workspace).resolve() if workspace else None
    cmd, args, env = _default_server_command(use_uvx=use_uvx, lang=lang, workspace=ws)
    block = _render_codex_toml_block(cmd, args, env)

    config_path = home / "config.toml"
    existing = config_path.read_text(encoding="utf-8") if config_path.exists() else ""
    updated = _upsert_codex_toml(existing, block)

    skills_src = _repo_root() / "skills"
    installed_skills: list[str] = []
    if not dry_run:
        home.mkdir(parents=True, exist_ok=True)
        if config_path.exists():
            backup = home / "config.toml.bak"
            shutil.copy2(config_path, backup)
        config_path.write_text(updated, encoding="utf-8")

        if skills_src.exists():
            dest_skills = home / "skills"
            dest_skills.mkdir(parents=True, exist_ok=True)
            for skill_dir in sorted(p for p in skills_src.iterdir() if p.is_dir() and (p / "SKILL.md").exists()):
                target_dir = dest_skills / skill_dir.name
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(skill_dir / "SKILL.md", target_dir / "SKILL.md")
                installed_skills.append(skill_dir.name)
    elif skills_src.exists():
        installed_skills = sorted(p.name for p in skills_src.iterdir() if p.is_dir() and (p / "SKILL.md").exists())

    return {
        "target": "codex",
        "config_path": str(config_path),
        "skills_installed": installed_skills,
        "dry_run": dry_run,
        "toml_block": block,
    }


def install_vscode(
    workspace: str | Path = ".",
    lang: str = "zh",
    use_uvx: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Configure native VS Code MCP (.vscode/mcp.json) and Copilot grounding instructions in `workspace`."""
    ws = Path(workspace).resolve()
    vscode_dir = ws / ".vscode"
    mcp_json_path = vscode_dir / "mcp.json"

    cmd, args, env = _default_server_command(use_uvx=use_uvx, lang=lang, workspace=ws)
    server_entry: dict[str, Any] = {"type": "stdio", "command": cmd, "args": args}
    if env:
        server_entry["env"] = env

    data: dict[str, Any] = {}
    if mcp_json_path.exists():
        try:
            loaded = json.loads(mcp_json_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except json.JSONDecodeError:
            data = {}
    servers = data.setdefault("servers", {})
    if not isinstance(servers, dict):
        servers = {}
        data["servers"] = servers
    servers["mcu_docs_mcp"] = server_entry

    copilot_path = ws / ".github" / "copilot-instructions.md"
    copilot_created = False
    if not dry_run:
        vscode_dir.mkdir(parents=True, exist_ok=True)
        mcp_json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if not copilot_path.exists():
            copilot_path.parent.mkdir(parents=True, exist_ok=True)
            copilot_path.write_text(
                "# MCU & STM32 Engineering Grounding Rules\n\n"
                "- Always verify STM32/MCU register addresses, bitfields, pin AF, and silicon errata via `mcu_docs_mcp` tools.\n"
                "- Never hand-compute `TIMx_BDTR.DTG[7:0]` dead-time or `CAN_BTR`/`FDCAN` bit timing; always call `calc_peripheral_timing`.\n"
                "- Include exact `[DocID §Section, P.Page, L.Line]` citations whenever manual search or audit returns one.\n",
                encoding="utf-8",
            )
            copilot_created = True

    return {
        "target": "vscode",
        "mcp_json_path": str(mcp_json_path),
        "copilot_instructions_created": copilot_created,
        "extension_dir": str(_repo_root() / "vscode-extension"),
        "dry_run": dry_run,
        "server_entry": server_entry,
    }


def export_deepseek_config() -> dict[str, Any]:
    """Return DeepSeek function-calling tool definitions and CLI quick-start metadata."""
    return {
        "target": "deepseek",
        "env_vars": {
            "DEEPSEEK_API_KEY": "<your-deepseek-api-key>",
            "DEEPSEEK_BASE_URL": "https://api.deepseek.com",
            "DEEPSEEK_MODEL": "deepseek-chat",
        },
        "cli_command": "mcu-docs deepseek --viewer --lang zh",
        "tools_count": len(build_deepseek_tools()),
        "tools": build_deepseek_tools(),
    }
