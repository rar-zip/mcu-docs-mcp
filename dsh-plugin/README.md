# `dsh-mcu-docs` — MCU Docs & Hardware Auditor for DeepSeek Harness

> [简体中文说明](./README.zh-CN.md)

Native **DeepSeek Harness (`dsh`)** plugin for STM32 / MCU embedded engineers: adds a prominent **MCU Docs (`MCU 助手`)** workbench directly to DSH's left sidebar (with an embedded high-res line-level PDF highlight viewer, library/chip manager, and instant lookup) while registering 10 deterministic hardware tools for the AI agent.

## What You Get Out of the Box

After enabling the plugin, click **MCU Docs / MCU 助手** in the DSH left sidebar:

1. **🧭 Overview & Guide**: Clear breakdown of all 6 hardware workflows with 1-click copyable prompts.
2. **📖 Manual Viewer**: Embedded high-res PDF manual viewer with cross-doc search, `Ctrl+Wheel` zoom, drag-and-drop PDF import, and live highlight sync whenever the AI searches a manual in chat.
3. **📂 Library & Chips**: Import local PDF manuals or folders, inspect indexed manuals, auto-detect `.ioc` MCU parts, and fetch official ST CMSIS-SVD + Pin AF XML files.
4. **⚡ Quick Lookup**: Instant manual, SVD register / hex address, and GPIO AF queries right inside the panel.

## Installation

1. Install **`dsh-mcu-docs`** from DSH's `dsh-market` (or via `dsh plugin add dsh-mcu-docs`).
2. Install the local Python hardware engine once:

```bash
pip install git+https://github.com/rar-zip/mcu-docs-mcp.git
```

Click **Refresh** in the **MCU Docs** sidebar panel and you are ready to go.

## Registered Tools (10)

- `mcu_search_manual` · `mcu_open_manual_viewer` · `mcu_index_pdf_manual`
- `mcu_lookup_register` · `mcu_lookup_pin_af` · `mcu_calc_peripheral_timing`
- `mcu_decode_fault_registers` · `mcu_diff_project_configs` · `mcu_audit_project` · `mcu_fetch_stm32_data`
