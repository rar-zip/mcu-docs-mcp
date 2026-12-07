"""Rich/JSON CLI for mcu-docs-mcp: index, search, calc, fault, ioc2json, uvprojx2json, diff, audit, fetch, norm, git-install, install, viewer, serve."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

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
from .fetcher import fetch_stm32_open_data
from .i18n import resolve_lang
from .installers import install_codex, install_deepseek_harness, install_vscode
from .ioc_parser import parse_ioc_file
from .semantic_diff import diff_ioc, diff_uvprojx, format_diff_markdown
from .uvprojx_parser import parse_uvprojx_file
from .workspace_state import WorkspaceRegistry


def _ensure_utf8_stdio() -> None:
    """Force UTF-8 stdout/stderr on Windows consoles (prevents cp1252/gbk UnicodeEncodeError)."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _format_norm_text(path: Path) -> str:
    """Produce deterministically sorted text for `git diff` textconv on .ioc or .uvprojx."""
    suf = path.suffix.lower()
    if suf == ".ioc":
        data = parse_ioc_file(path)
        lines = [
            f"# MCU: {data['mcu'].get('user_name') or data['mcu'].get('name')} ({data['mcu'].get('package')})",
            f"# Toolchain: {data['mcu'].get('toolchain')}",
            "",
            "[Clocks]",
        ]
        for k, v in sorted(data.get("clocks", {}).items()):
            lines.append(f"  {k} = {v}")
        lines.append("")
        lines.append("[Pins]")
        for pin, info in sorted(data.get("pins", {}).items()):
            lbl = f" [{info['label']}]" if info.get("label") else ""
            lines.append(f"  {pin}: {info.get('signal')}{lbl}")
        lines.append("")
        lines.append("[Peripherals]")
        for pname, params in sorted(data.get("peripherals", {}).items()):
            for pk, pv in sorted(params.items()):
                lines.append(f"  {pname}.{pk} = {pv}")
        lines.append("")
        lines.append("[DMA]")
        for dk, dv in sorted(data.get("dma", {}).items()):
            lines.append(f"  {dk} = {json.dumps(dv, sort_keys=True)}")
        return "\n".join(lines) + "\n"

    if suf == ".uvprojx":
        data = parse_uvprojx_file(path)
        lines = []
        for tgt in data.get("targets", []):
            lines.append(f"[Target: {tgt['target_name']}]")
            lines.append(f"  device = {tgt['device']}")
            lines.append(f"  optimization = {tgt['optimization']}")
            lines.append(f"  scatter_file = {tgt['scatter_file']}")
            lines.append("  [Defines]")
            for d in tgt.get("defines", []):
                lines.append(f"    {d}")
            lines.append("  [IncludePaths]")
            for inc in tgt.get("include_paths", []):
                lines.append(f"    {inc}")
            lines.append("  [Files]")
            for fp in tgt.get("files", []):
                lines.append(f"    {fp}")
        return "\n".join(lines) + "\n"

    return path.read_text(encoding="utf-8", errors="replace")


def install_git_textconv(repo_dir: Path) -> dict:
    """Install mcu-docs norm as git diff textconv driver for .ioc and .uvprojx in `repo_dir`."""
    git_dir = repo_dir / ".git"
    if not git_dir.exists():
        raise FileNotFoundError(f"Not a git repository: {repo_dir}")

    attr_path = repo_dir / ".gitattributes"
    existing = attr_path.read_text(encoding="utf-8") if attr_path.exists() else ""
    rules = ["*.ioc diff=mcu-ioc", "*.uvprojx diff=mcu-uvprojx"]
    new_lines = [ln for ln in existing.splitlines() if ln.strip()]
    for rule in rules:
        if rule not in new_lines:
            new_lines.append(rule)
    attr_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    subprocess.run(["git", "-C", str(repo_dir), "config", "diff.mcu-ioc.textconv", "mcu-docs norm"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "diff.mcu-uvprojx.textconv", "mcu-docs norm"], check=True)
    return {"gitattributes": str(attr_path), "drivers": ["mcu-ioc", "mcu-uvprojx"]}


def _main_impl(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="mcu-docs", description="STM32/MCU Docs Locator, Calculators & CubeMX/Keil Diff CLI")
    parser.add_argument("--data-dir", default=None, help="SQLite index data directory")
    parser.add_argument("--demo-dir", default=None, help="Demo dataset directory")
    parser.add_argument("--lang", choices=["auto", "zh", "en"], default=None, help="Output language (zh/en/auto)")
    parser.add_argument("--debug", action="store_true", help="Print full Python traceback on unexpected errors")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_idx = sub.add_parser("index", help="Index a PDF manual into SQLite FTS5 line-bbox index")
    p_idx.add_argument("pdf_path")
    p_idx.add_argument("--doc-id", default=None)
    p_idx.add_argument("--title", default=None)

    p_search = sub.add_parser("search", help="Search indexed PDF manuals down to [Doc §Sec, P.x, L.y]")
    p_search.add_argument("query")
    p_search.add_argument("--doc-id", default=None)
    p_search.add_argument("--limit", type=int, default=5)

    p_calc = sub.add_parser("calc", help="Run silicon timing calculators")
    p_calc.add_argument("mode", choices=["tim_deadtime", "tim_pwm", "uart_baud", "can_bittiming", "fdcan_bittiming"])
    p_calc.add_argument("--clk-mhz", type=float, required=True)
    p_calc.add_argument("--target-ns", type=float, default=200.0)
    p_calc.add_argument("--ckd-div", type=int, default=1)
    p_calc.add_argument("--freq-hz", type=float, default=20000.0)
    p_calc.add_argument("--duty", type=float, default=50.0)
    p_calc.add_argument("--baud", type=int, default=115200)
    p_calc.add_argument("--kbps", type=float, default=500.0)
    p_calc.add_argument("--sjw", type=int, default=1)
    p_calc.add_argument("--data-kbps", type=float, default=2000.0)

    p_fault = sub.add_parser("fault", help="Decode Cortex-M SCB->CFSR/HFSR/BFAR/MMFAR fault registers")
    p_fault.add_argument("--cfsr", default="0x0", help="SCB->CFSR hex value (e.g. 0x00008200)")
    p_fault.add_argument("--hfsr", default="0x0", help="SCB->HFSR hex value (e.g. 0x40000000)")
    p_fault.add_argument("--bfar", default=None, help="SCB->BFAR hex address (e.g. 0x40010044)")
    p_fault.add_argument("--mmfar", default=None, help="SCB->MMFAR hex address")

    p_ioc = sub.add_parser("ioc2json", help="Convert CubeMX .ioc to structured JSON")
    p_ioc.add_argument("ioc_path")

    p_uv = sub.add_parser("uvprojx2json", help="Convert Keil .uvprojx to structured JSON")
    p_uv.add_argument("uvprojx_path")

    p_norm = sub.add_parser("norm", help="Normalize .ioc or .uvprojx into sorted text (for git diff textconv)")
    p_norm.add_argument("file_path")

    p_gi = sub.add_parser("git-install", help="Configure .gitattributes and git diff textconv for .ioc/.uvprojx")
    p_gi.add_argument("--repo", default=".", help="Path to target git repository")

    p_fetch = sub.add_parser("fetch", help="Fetch official STM32_open_pin_data XML and CMSIS-SVD for an MCU part")
    p_fetch.add_argument("part")
    p_fetch.add_argument("--out-dir", default=None)

    p_diff = sub.add_parser("diff", help="Semantic diff of .ioc and/or .uvprojx files")
    p_diff.add_argument("--ioc-before", default=None)
    p_diff.add_argument("--ioc-after", default=None)
    p_diff.add_argument("--uvprojx-before", default=None)
    p_diff.add_argument("--uvprojx-after", default=None)
    p_diff.add_argument("--json", action="store_true", help="Output JSON instead of Markdown")

    p_audit = sub.add_parser("audit", help="Cross-audit project directory, .ioc, and/or .uvprojx against SVD, Pins & Errata")
    p_audit.add_argument("path", nargs="?", default=None, help="Project directory, .ioc file, or .uvprojx file")
    p_audit.add_argument("--ioc", dest="ioc_path", default=None, help="Explicit CubeMX .ioc file path")
    p_audit.add_argument("--uvprojx", dest="uvprojx_path", default=None, help="Explicit Keil .uvprojx file path")
    p_audit.add_argument("--target", dest="target_name", default=None, help="Optional Keil target name filter")
    p_audit.add_argument("--include-backups", action="store_true", help="Include backup/copy files during directory discovery")
    p_audit.add_argument("--json", action="store_true")

    p_an = sub.add_parser("analyze", help="Panoramic MCU project analysis: architecture, readiness, optimizations & GitHub reference kit")
    p_an.add_argument("path", nargs="?", default=None, help="Project directory, .ioc file, or .uvprojx file")
    p_an.add_argument("--ioc", dest="ioc_path", default=None, help="Explicit CubeMX .ioc file path")
    p_an.add_argument("--uvprojx", dest="uvprojx_path", default=None, help="Explicit Keil .uvprojx file path")
    p_an.add_argument("--target", dest="target_name", default=None, help="Optional Keil target name filter")
    p_an.add_argument("--goal", default=None, help="Optional user debugging/testing goal to focus findings")
    p_an.add_argument("--include-backups", action="store_true", help="Include backup/copy files during directory discovery")
    p_an.add_argument("--no-map", action="store_true", help="Skip reading linker .map file")
    p_an.add_argument("--search-github", action="store_true", help="Also query GitHub API for similar reference repositories")
    p_an.add_argument("--json", action="store_true")

    sub.add_parser("serve", help="Run MCP stdio server")

    p_view = sub.add_parser("viewer", help="Launch standalone local browser PDF Manual Viewer (127.0.0.1)")
    p_view.add_argument("--port", type=int, default=0, help="Local port (0 = auto-pick)")
    p_view.add_argument("--no-browser", action="store_true", help="Do not automatically open browser tab")
    p_view.add_argument("--workspace", default=None, help="Workspace directory to auto-scan PDFs")

    p_inst = sub.add_parser("install", help="Install mcu-docs-mcp MCP config & skills for DeepSeek Harness (dsh), Codex CLI, or VS Code")
    p_inst.add_argument("target", choices=["dsh", "deepseek-harness", "codex", "vscode"])
    p_inst.add_argument("--workspace", default=".", help="Workspace directory")
    p_inst.add_argument("--codex-home", default=None, help="Override Codex config dir (default ~/.codex)")
    p_inst.add_argument("--dsh-home", default=None, help="Override DeepSeek Harness dir (default ~/.dsh)")
    p_inst.add_argument("--profile", default=None, help="DeepSeek Harness profile name under ~/.dsh/profiles/")
    p_inst.add_argument("--uvx", action="store_true", help="Configure uvx command instead of local Python")
    p_inst.add_argument("--dry-run", action="store_true", help="Preview generated config without writing files")

    p_cat = sub.add_parser("catalog", help="Search built-in mainstream MCU & sensor official manual directory")
    p_cat.add_argument("query", nargs="?", default="", help="Optional chip/manual filter (e.g. RM0440, G474, GD32, ESP32, RP2040)")
    p_cat.add_argument("--vendor", default="", help="Filter by vendor (ST, Espressif, GigaDevice, WCH, NXP, TI, Nordic, Raspberry Pi)")
    p_cat.add_argument("--json", action="store_true", help="Output JSON")

    p_upd = sub.add_parser("update", help="Check GitHub Releases for newer mcu-docs-mcp and upgrade automatically")
    p_upd.add_argument("--check", action="store_true", help="Only check for newer version without upgrading")

    # Allow passing --lang zh|en either before OR after subcommands (e.g. `mcu-docs install dsh --lang zh`)
    for sp in (p_search, p_fault, p_diff, p_audit, p_view, p_inst):
        sp.add_argument("--lang", choices=["auto", "zh", "en"], default=argparse.SUPPRESS, help="Output language (zh/en/auto)")

    args = parser.parse_args(argv)

    if args.cmd == "serve":
        from .mcp_server import main as serve_main

        serve_args = []
        if args.data_dir:
            serve_args.extend(["--data-dir", args.data_dir])
        if args.demo_dir:
            serve_args.extend(["--demo-dir", args.demo_dir])
        if args.lang:
            serve_args.extend(["--lang", args.lang])
        serve_main(serve_args)
        return 0

    if args.cmd == "ioc2json":
        print(json.dumps(parse_ioc_file(args.ioc_path), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "uvprojx2json":
        print(json.dumps(parse_uvprojx_file(args.uvprojx_path), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "norm":
        sys.stdout.write(_format_norm_text(Path(args.file_path)))
        return 0

    if args.cmd == "git-install":
        res = install_git_textconv(Path(args.repo).resolve())
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "calc":
        if args.mode == "tim_deadtime":
            res = calc_tim_deadtime(args.clk_mhz, args.target_ns, args.ckd_div)
        elif args.mode == "tim_pwm":
            res = calc_tim_pwm(args.clk_mhz, args.freq_hz, args.duty)
        elif args.mode == "uart_baud":
            res = calc_uart_baud(args.clk_mhz, args.baud)
        elif args.mode == "can_bittiming":
            res = calc_can_bittiming(args.clk_mhz, args.kbps, sjw=args.sjw)
        else:
            res = calc_fdcan_bittiming(args.clk_mhz, args.kbps, args.data_kbps)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "diff":
        ioc_d = None
        uv_d = None
        after_ioc = None
        if args.ioc_before and args.ioc_after:
            after_ioc = parse_ioc_file(args.ioc_after)
            ioc_d = diff_ioc(parse_ioc_file(args.ioc_before), after_ioc, lang=args.lang)
        if args.uvprojx_before and args.uvprojx_after:
            uv_d = diff_uvprojx(
                parse_uvprojx_file(args.uvprojx_before),
                parse_uvprojx_file(args.uvprojx_after),
                after_ioc=after_ioc,
                lang=args.lang,
            )
        if args.json:
            print(json.dumps({"ioc_diff": ioc_d, "uvprojx_diff": uv_d}, indent=2, ensure_ascii=False))
        else:
            print(format_diff_markdown(ioc_d, uv_d, lang=args.lang))
        return 0

    if args.cmd == "catalog":
        from .manual_catalog import search_manual_catalog

        cat = search_manual_catalog(query=args.query, vendor=args.vendor)
        if args.json:
            print(json.dumps(cat, indent=2, ensure_ascii=False))
        else:
            print(f"Found {cat['total']} manuals:")
            for item in cat["items"]:
                tag = "[1-click URL import]" if item.get("direct_import") else "[official web]"
                print(f"  - {item['id']} ({item['vendor']} {item['family']}) {tag}")
                print(f"    {item['title_zh']}")
                print(f"    {item['official_url']}")
        return 0

    if args.cmd == "update":
        import re
        import urllib.error
        import urllib.request
        from . import __version__

        latest = ""
        # Tier 1 (zero API rate limit): web redirect github.com/.../releases/latest -> .../releases/tag/vX.Y.Z
        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        try:
            opener = urllib.request.build_opener(_NoRedirect)
            req_web = urllib.request.Request(
                "https://github.com/rar-zip/mcu-docs-mcp/releases/latest",
                method="HEAD",
                headers={"User-Agent": f"mcu-docs-mcp/{__version__}"},
            )
            try:
                with opener.open(req_web, timeout=8) as resp:
                    loc = resp.headers.get("Location") or resp.geturl() or ""
            except urllib.error.HTTPError as he:
                loc = he.headers.get("Location", "") if he.headers else ""
            m_tag = re.search(r"/releases/tag/(v?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)", loc, re.IGNORECASE)
            if m_tag:
                latest = m_tag.group(1).lstrip("vV")
        except Exception:
            pass

        # Tier 2 (zero API rate limit): raw.githubusercontent.com/.../pyproject.toml
        if not latest:
            try:
                req_raw = urllib.request.Request(
                    "https://raw.githubusercontent.com/rar-zip/mcu-docs-mcp/main/pyproject.toml",
                    headers={"User-Agent": f"mcu-docs-mcp/{__version__}"},
                )
                with urllib.request.urlopen(req_raw, timeout=8) as resp:
                    txt = resp.read().decode("utf-8", errors="replace")
                m_ver = re.search(r'^\s*version\s*=\s*"(\d+\.\d+\.\d+[^"]*)"', txt, re.MULTILINE)
                if m_ver:
                    latest = m_ver.group(1)
            except Exception:
                pass

        # Tier 3 (fallback): GitHub API with optional GITHUB_TOKEN / GH_TOKEN
        if not latest:
            api_headers = {"Accept": "application/vnd.github+json", "User-Agent": f"mcu-docs-mcp/{__version__}"}
            token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
            if token:
                api_headers["Authorization"] = f"Bearer {token}"
            req = urllib.request.Request(
                "https://api.github.com/repos/rar-zip/mcu-docs-mcp/releases/latest",
                headers=api_headers,
            )
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    rel = json.loads(resp.read().decode("utf-8"))
                latest = str(rel.get("tag_name") or "").lstrip("vV")
            except Exception as exc:
                sys.stderr.write(f"Failed to check GitHub Releases: {exc}\n")
                return 1

        print(f"Current version: v{__version__} | Latest release: v{latest or '?'}")
        if args.check:
            return 0
        if latest == __version__:
            print("Already up to date!")
            return 0
        print("Upgrading mcu-docs-mcp from PyPI...")
        proc = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "mcu-docs-mcp"])
        if proc.returncode != 0:
            print("PyPI upgrade unavailable; falling back to GitHub source...")
            proc = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "git+https://github.com/rar-zip/mcu-docs-mcp.git"])
        return proc.returncode

    if args.cmd == "install":
        eff_lang = resolve_lang(args.lang)
        if args.target in {"dsh", "deepseek-harness"}:
            res = install_deepseek_harness(
                workspace=args.workspace,
                dsh_home=args.dsh_home,
                profile=args.profile,
                lang=eff_lang,
                use_uvx=args.uvx,
                dry_run=args.dry_run,
            )
        elif args.target == "codex":
            res = install_codex(
                workspace=args.workspace,
                codex_home=args.codex_home,
                lang=eff_lang,
                use_uvx=args.uvx,
                dry_run=args.dry_run,
            )
        else:
            res = install_vscode(
                workspace=args.workspace,
                lang=eff_lang,
                use_uvx=args.uvx,
                dry_run=args.dry_run,
            )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    reg = WorkspaceRegistry(
        data_dir=args.data_dir,
        workspace_dir=getattr(args, "workspace", None),
        demo_dir=args.demo_dir,
    )
    try:
        if args.cmd == "viewer":
            from .mcp_server import McpDocsServer
            from .web_viewer import LocalViewerServer

            reg.ensure_bootstrapped()
            srv = McpDocsServer(registry=reg, default_lang=args.lang)
            bridge = LocalViewerServer(srv, port=args.port, lang=args.lang)
            url = bridge.start(open_browser=not args.no_browser)
            print(f"MCU Manual Viewer running at: {url} (Press Ctrl+C to stop)")
            try:
                import time
                while True:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
            finally:
                bridge.stop()
            return 0

        if args.cmd == "fetch":
            dest = Path(args.out_dir) if args.out_dir else reg.data_dir
            res = fetch_stm32_open_data(args.part, dest)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0

        reg.ensure_bootstrapped()
        if args.cmd == "fault":
            res = decode_cortex_m_fault(
                cfsr=args.cfsr,
                hfsr=args.hfsr,
                mmfar=args.mmfar,
                bfar=args.bfar,
                svd_db=reg.svd_db,
                lang=args.lang,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0

        if args.cmd == "index":
            res = reg.import_path(args.pdf_path, doc_id=args.doc_id, title=args.title, force=True)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0

        if args.cmd == "search":
            hits = reg.index.search(args.query, doc_id=args.doc_id, limit=args.limit)
            for idx, h in enumerate(hits, start=1):
                print(f"{idx}. {h.citation} {h.text}")
            return 0

        if args.cmd == "audit":
            eff_lang = resolve_lang(args.lang)
            pos_path = args.path
            eff_ioc = args.ioc_path
            eff_uv = args.uvprojx_path
            eff_path = None
            if pos_path:
                p_obj = Path(pos_path)
                if p_obj.suffix.lower() == ".ioc" and eff_ioc is None:
                    eff_ioc = pos_path
                elif p_obj.suffix.lower() == ".uvprojx" and eff_uv is None:
                    eff_uv = pos_path
                else:
                    eff_path = pos_path
            try:
                report = audit_project(
                    ioc_path=eff_ioc,
                    uvprojx_path=eff_uv,
                    path=eff_path,
                    target_name=args.target_name,
                    include_backups=bool(args.include_backups),
                    svd_resolver=reg.get_svd_for_mcu,
                    pin_db_resolver=reg.get_pin_db_for_mcu,
                    manual_index=reg.index,
                    lang=eff_lang,
                )
            except AmbiguousProjectError as amb:
                if args.json:
                    print(json.dumps(amb.to_dict(), indent=2, ensure_ascii=False))
                else:
                    print(str(amb))
                return 2
            if args.json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            else:
                mcu_label = report["mcu"].get("user_name") or report["mcu"].get("name") or "Unknown"
                if eff_lang == "zh":
                    print(
                        f"芯片型号: {mcu_label} [{report.get('mode', 'dual')}] | 审计告警: {report['finding_count']} 项"
                        f" (严重 CRITICAL: {report['critical_count']} 项)"
                    )
                else:
                    print(
                        f"MCU: {mcu_label} [{report.get('mode', 'dual')}] | Findings: {report['finding_count']} "
                        f"(CRITICAL: {report['critical_count']})"
                    )
                for idx, f in enumerate(report["findings"], start=1):
                    c_str = f" {f['citation']['citation']}" if f.get("citation") else ""
                    print(f"  {idx}. [{f['severity']}] {f['title']}{c_str}")
                    print(f"     {f['detail']}")
                if report.get("skipped"):
                    skip_str = ", ".join(f"{s['reason']}({s['count']})" for s in report["skipped"])
                    print(f"跳过规则组: {skip_str}" if eff_lang == "zh" else f"Skipped rule groups: {skip_str}")
            return 0

        if args.cmd == "analyze":
            eff_lang = resolve_lang(args.lang)
            pos_path = args.path
            eff_ioc = args.ioc_path
            eff_uv = args.uvprojx_path
            eff_path = None
            if pos_path:
                p_obj = Path(pos_path)
                if p_obj.suffix.lower() == ".ioc" and eff_ioc is None:
                    eff_ioc = pos_path
                elif p_obj.suffix.lower() == ".uvprojx" and eff_uv is None:
                    eff_uv = pos_path
                else:
                    eff_path = pos_path
            try:
                analysis = analyze_project(
                    ioc_path=eff_ioc,
                    uvprojx_path=eff_uv,
                    path=eff_path,
                    target_name=args.target_name,
                    goal=args.goal,
                    include_backups=bool(args.include_backups),
                    include_map=not bool(args.no_map),
                    svd_resolver=reg.get_svd_for_mcu,
                    pin_db_resolver=reg.get_pin_db_for_mcu,
                    manual_index=reg.index,
                    lang=eff_lang,
                )
            except AmbiguousProjectError as amb:
                if args.json:
                    print(json.dumps(amb.to_dict(), indent=2, ensure_ascii=False))
                else:
                    print(str(amb))
                return 2

            if args.search_github:
                analysis["github_search_results"] = search_similar_github_projects(
                    github_search_kit=analysis["github_search_kit"],
                    cache_dir=reg.data_dir,
                    lang=eff_lang,
                )

            if args.json:
                print(json.dumps(analysis, indent=2, ensure_ascii=False))
            else:
                hp = analysis["architecture"]["hardware_profile"]
                er = analysis["errors_and_readiness"]
                print(
                    f"MCU: {hp['mcu']} ({hp['series']}) [{analysis['mode']}] | Readiness: {er['test_readiness']} | "
                    f"Findings: {er['finding_count']} | Optimizations: {len(analysis['optimizations'])}"
                )
                print(f"  {er['readiness_reason']}")
                for opt in analysis["optimizations"]:
                    print(f"  [OPT:{opt['impact']}] {opt['id']}: {opt['title']}")
                print(f"  GitHub Query: {analysis['github_search_kit']['queries'][0]['query']}")
            return 0
    finally:
        reg.close()

    return 1


def main(argv: list[str] | None = None) -> int:
    """CLI top-level entrypoint with user-friendly error formatting."""
    effective_argv = argv if argv is not None else sys.argv[1:]
    is_debug = os.environ.get("MCU_DOCS_DEBUG") == "1" or ("--debug" in effective_argv)

    try:
        return _main_impl(argv)
    except (ValueError, KeyError, FileNotFoundError, IsADirectoryError) as err:
        if is_debug:
            import traceback

            traceback.print_exc()
        else:
            sys.stderr.write(f"Error: {err}\n")
        return 1
    except KeyboardInterrupt:
        sys.stderr.write("\nInterrupted.\n")
        return 130


def main_zh(argv: list[str] | None = None) -> int:
    """Zero-config Simplified Chinese CLI entrypoint (`mcu-docs-zh`)."""
    os.environ.setdefault("MCU_DOCS_LANG", "zh")
    return main(argv)


if __name__ == "__main__":
    sys.exit(main())
