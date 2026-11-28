---
name: hardfault-silicon-triage
description: Triage STM32 HardFault, peripheral lockups (I2C BUSY stuck, SPI DMA last-byte corruption, CAN Bus-Off), and raw 32-bit hex register dumps using SVD bitfield decoding and Errata manuals.
---

# HardFault & Silicon Errata Triage

Follow this structured checklist when debugging live STM32 hardware failures or register snapshots.

## Workflow
1. **Decode Captured Registers**: Pass raw 32-bit hex register snapshots (e.g. `TIM1_BDTR`, `SPI1_SR`, `I2C1_SR2`, `CAN1_BTR`) to `lookup_register` with `decode_hex` so every bitfield is decoded without bit-shift errors.
2. **Check Known Silicon Errata**: Call `search_manual` against the indexed Errata Sheet (e.g. `I2C1 BUSY SWRST`, `SPI TXE BSY NSS`, `CAN1 APB1 prescaler`).
3. **Inspect Live Config**: Run `audit_project` on the project's `.ioc` + `.uvprojx` to catch `HSE_VALUE` preprocessor mismatches or zero dead-time configurations.
4. **Cite Primary Source**: Reference exact `[Doc §Section, P.x, L.y]` lines and display the relevant errata workaround in the **MCU Manual Viewer**.
