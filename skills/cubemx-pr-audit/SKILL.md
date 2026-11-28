---
name: cubemx-pr-audit
description: Audit STM32CubeMX .ioc and Keil .uvprojx changes or project configurations against silicon clock limits, alternate functions, dead-time shoot-through hazards, and errata sheets.
---

# CubeMX & Keil Hardware PR Audit

Use this workflow whenever reviewing `.ioc` or `.uvprojx` changes or inspecting an embedded firmware project's hardware setup.

## Workflow
1. Run `diff_project_configs` when comparing baseline vs updated `.ioc`/`.uvprojx` files to detect:
   - Pinout reassignments and label mismatches.
   - Derived CAN/USART bitrate drift caused by `APB1`/`APB2` clock tree changes.
   - Keil `.uvprojx` source files accidentally dropped by CubeMX regeneration or `HSE_VALUE` macro mismatches.
2. Run `audit_project` on the target `.ioc` (and `.uvprojx` if present) to cross-check clock limits, complementary timer dead-time (`TIM1`/`TIM8`), and silicon Errata hits.
3. Review the automatically opened **MCU Manual Viewer** page and quote exact `[Doc §Section, P.x, L.y]` citations in your report.
