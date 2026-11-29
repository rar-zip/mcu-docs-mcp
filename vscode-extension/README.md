# MCU Docs & CubeMX Manual Viewer — VS Code Extension

Native VS Code integration for `mcu-docs-mcp` — works **with or without** an AI subscription!

## Features
- **Interactive MCU Manual Viewer inside VS Code (`Ctrl+Shift+P` → `MCU Docs: Open Interactive Manual Viewer`)**:
  - Hosts the exact SEP-1865 `viewer.html` with `Ctrl + Scroll` smooth cursor-anchored zoom (auto HD DPI), drag-and-drop PDF import, folder batch import, cross-document search (`All Docs` / `This Doc`), clickable `L1..LN` ruler, and diagram box-select (`Region`).
- **Right-Click C/C++ Register Lookup**: Select `TIM1->BDTR` or `SPI_SR_BSY` in `main.c` → right-click → **Lookup Selected Register / Symbol in Manual** to jump directly to the exact PDF chapter, page, and highlighted line.
- **CubeMX `.ioc` & Keil `.uvprojx` Hardware Audit → Native VS Code Problems Panel**: Right-click any `.ioc` file → **Audit CubeMX .ioc & Keil .uvprojx Project** to get inline diagnostics in the Problems tab + automatic highlighted Errata/Reference Manual opening.
- **Cortex-M HardFault Decoder**: Decode `SCB->CFSR`/`HFSR`/`BFAR` and resolve faulting peripheral addresses directly against CMSIS-SVD.
- **One-Click Copilot / Agent Mode MCP Config**: Run `MCU Docs: Write Workspace .vscode/mcp.json` (or `mcu-docs install vscode`).

## Development & Packaging
```bash
# 1. Install the Python backend
pip install -e ..

# 2. Build extension bundle (uses repo's esbuild, zero extra install)
node build.mjs

# 3. Press F5 in VS Code (open vscode-extension/ folder) to launch Extension Development Host,
#    or package a .vsix with: npx @vscode/vsce package
```
