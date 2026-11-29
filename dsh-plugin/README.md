# dsh-mcu-docs — DeepSeek Harness Plugin

Native [DeepSeek Harness (`dsh`)](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin) plugin for [`mcu-docs-mcp`](https://github.com/rar-zip/mcu-docs-mcp).

Registers **10 deterministic embedded hardware tools** directly in DeepSeek Harness:
- `mcu_search_manual` / `mcu_open_manual_viewer` / `mcu_index_pdf_manual` — English & Chinese PDF manual search down to `[DocID §Section, P.Page, L.Line]`
- `mcu_lookup_register` / `mcu_lookup_pin_af` — CMSIS-SVD register lookup (`derivedFrom`, `<dim>`, `<cluster>`, hex address reverse lookup `0x40010044`) & STM32 Pin AF verification
- `mcu_calc_peripheral_timing` — Deterministic 4-range `TIMx_BDTR.DTG[7:0]` dead-time, PWM `PSC/ARR/CCR`, `USART_BRR`, `bxCAN`, and `FDCAN` timing solver
- `mcu_decode_fault_registers` — ARM Cortex-M `CFSR`/`HFSR`/`BFAR`/`MMFAR` HardFault decoder with SVD cross-resolution
- `mcu_diff_project_configs` / `mcu_audit_project` — Semantic CubeMX `.ioc` & Keil `.uvprojx` diff and multi-family (`F0..H7/U5`) hardware auditor
- `mcu_fetch_stm32_data` — Official `STM32_open_pin_data` XML & CMSIS-SVD fetcher

## Install in DeepSeek Harness (`dsh`)

Search **`rar-zip/mcu-docs-mcp#dsh-plugin`** in `dsh-market`, or install via CLI:
```bash
# Requires Python 3.10+ with mcu-docs-mcp installed (or uvx on PATH)
pip install git+https://github.com/rar-zip/mcu-docs-mcp.git
dsh plugin add https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.5.0/dsh-mcu-docs-0.5.0.tgz
```
