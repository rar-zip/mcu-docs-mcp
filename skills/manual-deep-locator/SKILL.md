---
name: manual-deep-locator
description: Search MCU Reference Manuals, Datasheets, and Sensor PDFs down to exact chapter, page, and visual line numbers, opening the interactive MCP App Manual Viewer with line-level bounding-box highlights.
---

# Manual Deep Locator

Use this skill when the user asks where a timing requirement, register formula, electrical limit, or erratum appears in an MCU or sensor PDF manual.

## Workflow
1. If the user provides a new PDF path, call `index_pdf_manual` once (results are cached by SHA-256 in local SQLite FTS5).
2. Call `search_manual` with targeted hardware tokens (e.g. `TIMx_BDTR DTG`, `TXE BSY NSS`, `I2C_CR1 SWRST`).
3. Report exact citations formatted as `[DocID §Section, P.Page, L.Line]`, and let the user inspect the original PDF page, timing waveforms, and yellow line highlights directly in the **MCU Manual Viewer** pane.
