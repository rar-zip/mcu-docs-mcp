# `dsh-mcu-docs` — MCU Docs & Hardware Auditor for DeepSeek Harness

> [简体中文说明](./README.zh-CN.md)

Native **DeepSeek Harness (`dsh`)** plugin for STM32 / MCU embedded engineers: monochrome pure-SVG **left-sidebar MCU Workbench**, **native right-sidebar docked PDF highlight viewer** (with right-docked TOC, `Ctrl+Wheel` zoom, and drag-to-pan), automatic background Python engine setup, and 10 strict JSON-Schema hardware tools.

## Highlights

- **Native Right-Sidebar Docked PDF Viewer (`mcu-viewer`)**: Open the PDF viewer right beside your chat session from the right sidebar (`+`) or via the 1-click **Open in Right Sidebar** button. Syncs live whenever the AI cites a manual.
- **Monochrome Left-Sidebar MCU Workbench (`MCU Docs` / `MCU 助手`)**: Overview & prompts, full-page viewer, PDF/chip library manager (with deduplicated `.ioc` MCU auto-detection), and instant quick lookup.
- **Automatic Python Engine Setup**: Detects missing local `mcu-docs-mcp` on activation and installs it automatically in the background via `pip --user` or `uv tool install`.

## Installation

Install **`dsh-mcu-docs`** from `dsh-market` or run:

```bash
dsh plugin add https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.7.0/dsh-mcu-docs-0.7.0.tgz
```
