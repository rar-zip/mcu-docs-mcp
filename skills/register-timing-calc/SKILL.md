---
name: register-timing-calc
description: Compute exact STM32 register values (TIMx_BDTR.DTG dead-time, PWM PSC/ARR/CCR, USART_BRR, bxCAN CAN_BTR) using deterministic calculators and SVD definitions instead of mental math.
---

# Register & Peripheral Timing Calculator

Never compute STM32 nonlinear register encodings (especially `TIMx_BDTR.DTG[7:0]` or `CAN_BTR`) by hand.

## Workflow
1. Call `lookup_register` to retrieve the exact peripheral base address, offset, reset value, and bitfield masks from CMSIS-SVD (and verify in the manual viewer).
2. Call `calc_peripheral_timing` with the exact clock domain (`APB1` vs `APB2` vs `2x Timer Clock`!):
   - `tim_deadtime`: solves all 4 nonlinear `DTG[7:0]` ranges and provides both nearest and conservative ceiling (`>= target_ns`) values.
   - `tim_pwm`: maximizes `ARR` duty resolution while minimizing frequency error.
   - `uart_baud`: outputs `USART_BRR` hex and flags `>1.5%` baud drift.
   - `can_bittiming`: solves `BRP/TS1/TS2` targeting CiA 87.5% sample point.
3. Always verify the timer x2 clock multiplier rule (`APBx prescaler != 1 -> TIMxCLK = 2 * PCLKx`) before passing `clk_mhz`.
