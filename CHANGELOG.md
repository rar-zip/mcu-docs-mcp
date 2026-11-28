# Changelog

All notable changes to `mcu-docs-mcp` are documented in this file.

## [0.1.0] - 2026-11-28

### Added
- **PDF Line-Level Locator (`pdf_index.py`)**: PyMuPDF + SQLite FTS5 indexing tracking `(doc_id, section_num, page, line_no, x0, y0, x1, y1)` bounding boxes with SHA-256 caching and fast single-page PNG slice rendering.
- **Interactive MCP App Manual Viewer (`ui://mcu-docs/viewer.html`)**: Single-file `@modelcontextprotocol/ext-apps` (SEP-1865) UI featuring translucent yellow SVG line highlights, clickable `L1..LN` margin ruler, chapter TOC tree, search, and **Attach Context / Ask AI**.
- **CMSIS-SVD & Pin AF Engine (`svd_index.py`, `pin_af.py`)**: Peripheral register lookup with `derivedFrom` inheritance, 32-bit hex snapshot bitfield decoder, and `STM32_open_pin_data` XML alternate-function lookup.
- **Deterministic Silicon Calculators (`calculators.py`)**: 4-range nonlinear `TIMx_BDTR.DTG[7:0]` dead-time solver, `TIM` PWM `PSC/ARR/CCR`, `USART_BRR`, and `bxCAN` `CAN_BTR` bit timing.
- **CubeMX `.ioc` & Keil `.uvprojx` Diff & Auditor (`ioc_parser.py`, `uvprojx_parser.py`, `semantic_diff.py`, `auditor.py`)**: PR-ready semantic diffs, derived CAN/UART bitrate drift warnings, Keil dropped-file detection, `HSE_VALUE` mismatch checks, multi-family STM32 clock profiles (`silicon_profiles.py`), and Errata PDF cross-referencing.
- **Open-Data Fetcher & Git `textconv` (`fetcher.py`, `cli.py`)**: `mcu-docs fetch <PART>` for official `STM32_open_pin_data` & `cmsis-svd-data`, plus `mcu-docs norm` / `mcu-docs git-install`.
- **Portable Agent Skills (`skills/`) & Showcase (`examples/stm32f407_motor_drive/`)**: 4 ready-to-use `SKILL.md` workflows and a runnable STM32F407 motor drive dataset.
