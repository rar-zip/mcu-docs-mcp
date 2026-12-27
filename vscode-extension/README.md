# MCU Docs — STM32 / Keil / CubeMX Manual Viewer & Auditor

<p align="center">
  <b>Line-level STM32 / GD32 / ESP32 PDF Manual Viewer, CMSIS-SVD Register Lookup, Cortex-M HardFault Decoder, and CubeMX <code>.ioc</code> / Keil <code>.uvprojx</code> Hardware Auditor &amp; Panoramic Project Analyzer inside VS Code.</b><br/>
  Works <b>with or without</b> an AI subscription!
</p>

<p align="center">
  <a href="https://marketplace.visualstudio.com/items?itemName=rar-zip.mcu-docs-vscode"><img src="https://vsmarketplacebadges.dev/version-short/rar-zip.mcu-docs-vscode.svg" alt="VS Code Marketplace" /></a>
  <a href="https://open-vsx.org/extension/rar-zip/mcu-docs-vscode"><img src="https://img.shields.io/open-vsx/v/rar-zip/mcu-docs-vscode?color=A855F7&label=Open%20VSX&cacheSeconds=300" alt="Open VSX" /></a>
  <a href="https://pypi.org/project/mcu-docs-mcp/"><img src="https://img.shields.io/pypi/v/mcu-docs-mcp?color=3776AB&label=PyPI%20Engine&cacheSeconds=300" alt="PyPI" /></a>
  <a href="https://github.com/rar-zip/mcu-docs-mcp/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/rar-zip/mcu-docs-mcp/main/docs/assets/hero-demo.gif" alt="MCU Docs live demo inside IDE: exact TIM1_BDTR dead-time math, hardware audit, and RM0090 line-level PDF highlight" width="900" />
</p>

## Quick Start (2 Steps)

1. **Install this extension** from VS Code Marketplace / Open VSX (`code --install-extension rar-zip.mcu-docs-vscode`).
2. **Install the local Python hardware engine** (once):
   ```bash
   pip install -U mcu-docs-mcp
   ```
3. Press `Ctrl+Shift+P` → **`MCU Docs: Open Interactive Manual Viewer`** (or right-click any `.ioc`, `.uvprojx`, or C register symbol!).

---

## Key Features

- **Right-Click Keil `.uvprojx` & CubeMX `.ioc` Hardware Audit (`Problems` Panel)**:
  - Right-click any **`.uvprojx`** or **`.ioc`** file in Explorer or Editor → **`MCU Docs: Audit CubeMX .ioc / Keil .uvprojx Project`**.
  - Works **even without a `.ioc` file** (pure Keil MDK projects with single-pass C source scanning!): catches zero-deadtime complementary PWM shoot-through, STM32 `F0..H7/U5` bus overclocking, CAN/FDCAN `SJW<=TS2`, `HSE_VALUE` mismatches, missing Keil `.c` files, startup/C99/AC6/MicroLIB traps, and family-gated Errata—displayed directly in VS Code's native **Problems** tab + auto-opening the highlighted Errata/Reference Manual page.
- **Right-Click Panoramic Project Analysis (Architecture, `.map` Memory & 8-Rule Optimizer)**:
  - Right-click any **`.uvprojx`** or **`.ioc`** file → **`MCU Docs: Analyze Keil / CubeMX Project`**.
  - Generates hardware/toolchain profile, test readiness verdict, ArmLink `.map` Flash/RAM usage %, Mermaid module dependency graph, and 8 evidence-backed optimization diagnostics (blocking ISR calls, unused FPU, `-O0` optimization, missing DMA, untracked C files).
- **Right-Click C/C++ Register → Exact PDF Line**:
  - Highlight `TIM1->BDTR`, `SPI_SR_BSY`, or `0x40010044` in `main.c` → right-click → **`MCU Docs: Lookup Selected Register / Symbol in Manual`** to decode CMSIS-SVD bitfields and jump directly to the highlighted Reference Manual page.
- **Interactive High-Res PDF Manual Viewer**:
  - Zero-flicker persistent DOM viewer running under a strict nonce CSP & allowlisted `app_*` bridge: **direct page-jump input**, **instant chapter TOC filter**, `↑`/`↓` keyboard line stepping, bottom-left floating zoom pill (`Ctrl + Scroll` auto-HD up to 225 DPI), click-and-drag panning (`Space`-pan in box-select mode), responsive narrow-pane TOC drawer, live VS Code theme sync (including High Contrast Light), cross-document search (`All Docs` / `This Doc`), clickable `L1..LN` line ruler, diagram box-select (`Region`), and drag-and-drop import for **any** MCU/sensor PDF (STM32, GD32, CH32V, ESP32, RP2040, NXP, TI, Nordic, MPU6050, W25Q128...).
- **Cortex-M HardFault Decoder**:
  - Run **`MCU Docs: Decode Cortex-M HardFault`** to decode `SCB->CFSR`/`HFSR`/`BFAR` and reverse-resolve faulting peripheral addresses via SVD.
- **One-Click Copilot / Agent Mode MCP Wiring**:
  - Run **`MCU Docs: Write Workspace .vscode/mcp.json`** to expose all **12 deterministic MCP tools** to GitHub Copilot Agent Mode, Cline, Roo Code, or Cursor.

---

## Screenshots

<p align="center">
  <img src="https://raw.githubusercontent.com/rar-zip/mcu-docs-mcp/main/dsh-plugin/assets/screenshots/02-right-viewer-highlight.png" alt="Side-by-side PDF manual highlight viewer" width="880" />
</p>

## Extension Settings

| Setting | Default | Description |
| :--- | :--- | :--- |
| `mcuDocs.pythonPath` | `"python"` | Python executable with `mcu-docs-mcp` installed. |
| `mcuDocs.language` | `"auto"` | Output language for the viewer and audit reports (`auto`, `zh`, `en`). |
| `mcuDocs.docsDir` | `""` | Optional extra local folder containing MCU/sensor PDF manuals to auto-index. |

## Links

- **GitHub Repository & Issues**: https://github.com/rar-zip/mcu-docs-mcp
- **PyPI Package**: https://pypi.org/project/mcu-docs-mcp/
- **License**: MIT
