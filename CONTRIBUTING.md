# Contributing to `mcu-docs-mcp`

Contributions are welcome — especially new silicon family profiles, peripheral timing calculators, Errata audit rules, and MCP App viewer enhancements.

## Local Development Setup

```bash
git clone https://github.com/rar-zip/mcu-docs-mcp.git
cd mcu-docs-mcp
pip install -e ".[dev]"
pytest -v
```

### Rebuilding the MCP App Viewer UI

If you modify files under `ui/src/`:

```bash
cd ui
npm install
npm run build
```

This bundles `ui/src/viewer.ts` and `ui/src/styles.css` into the single-file `src/mcu_docs_mcp/static/viewer.html` embedded by the MCP server.

### Guidelines
- Keep runtime dependencies minimal (`pymupdf` + Python stdlib) so `uvx` launches instantaneously.
- Never hardcode vendor-copyrighted PDF binaries into the repository; add deterministic generators under `scripts/` or fetch from official open-data repos.
- Add `pytest` coverage for every new parser rule, calculator edge case, or MCP tool.
