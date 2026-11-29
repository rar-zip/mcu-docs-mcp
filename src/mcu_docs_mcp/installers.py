"""Idempotent host installers for DeepSeek Harness (dsh), OpenAI Codex CLI, and VS Code."""

from __future__ import annotations

import json
import os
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


def _yaml_str(s: str) -> str:
    escaped = s.replace("'", "''")
    return f"'{escaped}'"


def _copy_skills(dest_skills: Path, dry_run: bool) -> list[str]:
    skills_src = _repo_root() / "skills"
    if not skills_src.exists():
        return []
    installed: list[str] = []
    for skill_dir in sorted(p for p in skills_src.iterdir() if p.is_dir() and (p / "SKILL.md").exists()):
        if not dry_run:
            target_dir = dest_skills / skill_dir.name
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(skill_dir / "SKILL.md", target_dir / "SKILL.md")
        installed.append(skill_dir.name)
    return installed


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


def _render_dsh_plugin_item(cmd: str, args: list[str], env: dict[str, str]) -> str:
    lines = [
        "  - id: mcp-mcu-docs",
        "    name: '@deepseek-ai/dsh-mcp-client'",
        "    config:",
        "      serverName: mcu_docs_mcp",
        "      transport: stdio",
        f"      command: {_yaml_str(cmd)}",
        "      args:",
    ]
    for a in args:
        lines.append(f"        - {_yaml_str(a)}")
    if env:
        lines.append("      env:")
        for k, v in sorted(env.items()):
            lines.append(f"        {k}: {_yaml_str(v)}")
    return "\n".join(lines) + "\n"


def _upsert_dsh_patch_yaml(existing_text: str, item_block: str) -> str:
    """Idempotently upsert the `- id: mcp-mcu-docs` plugin block in a DeepSeek Harness cordis.patch.yml."""
    marker_begin = "  # >>> mcu-docs-mcp start >>>"
    marker_end = "  # <<< mcu-docs-mcp end <<<"
    wrapped = f"{marker_begin}\n{item_block.rstrip()}\n{marker_end}\n"

    if not existing_text.strip():
        return f"- insert:\n{wrapped}"

    # Remove previously managed block if present
    pattern = re.compile(
        r"^[ \t]*# >>> mcu-docs-mcp start >>>.*?^[ \t]*# <<< mcu-docs-mcp end <<<[ \t]*\r?\n?",
        re.MULTILINE | re.DOTALL,
    )
    cleaned = pattern.sub("", existing_text)

    # Also remove any hand-written `- id: mcp-mcu-docs` block if present
    raw_item_re = re.compile(
        r"^([ \t]*)-[ \t]+id:[ \t]+mcp-mcu-docs[ \t]*\r?\n(?:^\1[ \t]+.*\r?\n?)*",
        re.MULTILINE,
    )
    cleaned = raw_item_re.sub("", cleaned)

    # If a `- insert:` block exists, append cleanly under it; otherwise append a new `- insert:` block
    insert_m = re.search(r"^- insert:[ \t]*\r?\n", cleaned, re.MULTILINE)
    if insert_m:
        pos = insert_m.end()
        return cleaned[:pos] + wrapped + cleaned[pos:]
    return cleaned.rstrip() + "\n\n- insert:\n" + wrapped


def install_deepseek_harness(
    workspace: str | Path | None = None,
    dsh_home: str | Path | None = None,
    profile: str | None = None,
    lang: str = "zh",
    use_uvx: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Install mcu-docs-mcp into DeepSeek Harness (dsh) Desktop/CLI via @deepseek-ai/dsh-mcp-client + skills."""
    if dsh_home:
        home = Path(dsh_home).expanduser().resolve()
    elif os.environ.get("DSH_HOME"):
        home = Path(os.environ["DSH_HOME"]).expanduser().resolve()
    else:
        home = Path.home() / ".dsh"

    ws = Path(workspace).resolve() if workspace else None
    cmd, args, env = _default_server_command(use_uvx=use_uvx, lang=lang, workspace=ws)
    item_block = _render_dsh_plugin_item(cmd, args, env)

    # Pick target cordis.patch.yml: explicit profile > real profile dirs (skip node_modules/hidden) > root ~/.dsh/cordis.patch.yml
    patch_paths: list[Path] = []
    profiles_dir = home / "profiles"
    if profile:
        patch_paths.append(profiles_dir / profile / "cordis.patch.yml")
    elif profiles_dir.exists():
        real_profiles = sorted(
            p
            for p in profiles_dir.iterdir()
            if p.is_dir()
            and p.name not in {"node_modules", "__pycache__", ".git"}
            and not p.name.startswith(".")
            and ((p / "cordis.patch.yml").exists() or (p / "package.json").exists())
        )
        if real_profiles:
            for p_dir in real_profiles:
                patch_paths.append(p_dir / "cordis.patch.yml")
        else:
            patch_paths.append(home / "cordis.patch.yml")
    else:
        patch_paths.append(home / "cordis.patch.yml")

    written_configs: list[str] = []
    preview_yaml = ""
    for cfg_path in patch_paths:
        existing = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
        updated = _upsert_dsh_patch_yaml(existing, item_block)
        if not preview_yaml:
            preview_yaml = updated
        if not dry_run:
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            if cfg_path.exists():
                shutil.copy2(cfg_path, cfg_path.with_suffix(".yml.bak"))
            cfg_path.write_text(updated, encoding="utf-8")
        written_configs.append(str(cfg_path))

    installed_skills = _copy_skills(home / "skills", dry_run=dry_run)

    return {
        "target": "dsh",
        "dsh_home": str(home),
        "config_paths": written_configs,
        "skills_installed": installed_skills,
        "tool_namespace": "mcp__mcu_docs_mcp__*",
        "dry_run": dry_run,
        "yaml_patch": preview_yaml,
    }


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

    if not dry_run:
        home.mkdir(parents=True, exist_ok=True)
        if config_path.exists():
            shutil.copy2(config_path, home / "config.toml.bak")
        config_path.write_text(updated, encoding="utf-8")

    installed_skills = _copy_skills(home / "skills", dry_run=dry_run)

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
    """Return DeepSeek Harness (dsh) YAML plugin snippet + OpenAI-compatible function-calling tool schemas."""
    return {
        "target": "dsh",
        "install_command": "mcu-docs install dsh --lang zh --workspace .",
        "dsh_plugin": "@deepseek-ai/dsh-mcp-client",
        "tools_count": len(build_deepseek_tools()),
        "tools": build_deepseek_tools(),
    }
