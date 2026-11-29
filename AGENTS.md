# AGENTS.md — Embedded MCU / STM32 Grounding Rules (Codex, Antigravity, Claude, VS Code)

When working on STM32 / ARM Cortex-M / MCU firmware repositories with `mcu-docs-mcp`:

1. **Ground every register, bitfield, pin AF, and silicon errata via tools**:
   - Call `lookup_register` (supports `TIM1_BDTR`, `0x40010044`, `<dim>` arrays, `<cluster>`, and 32-bit hex decoding).
   - Call `lookup_pin_af` to verify GPIO alternate functions against official `STM32_open_pin_data` XML.
   - Call `search_manual` / `open_manual_viewer` and always cite exact `[DocID §Section, P.Page, L.Line]` references.
2. **Never hand-compute nonlinear hardware timing**:
   - Always call `calc_peripheral_timing` for `TIMx_BDTR.DTG[7:0]` 4-range dead-time, PWM `PSC/ARR/CCR`, `USART_BRR`, `bxCAN` `CAN_BTR`, and `FDCAN` `NBTP/DBTP`.
3. **HardFault triage**:
   - Always call `decode_fault_registers` on `SCB->CFSR` / `HFSR` / `BFAR` / `MMFAR` dumps to cross-resolve faulting peripheral addresses via SVD.
4. **CubeMX `.ioc` & Keil `.uvprojx` changes**:
   - Call `diff_project_configs` and `audit_project` before merging hardware configuration changes.
