"""Deterministic generator for realistic STM32F407 reference manual PDFs, Errata PDF, SVD, Pin XML, .ioc, and .uvprojx assets."""

from __future__ import annotations

from pathlib import Path
import pymupdf


ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "examples" / "stm32f407_motor_drive"


def _header_footer(page: pymupdf.Page, doc_code: str, title: str, page_num: int, total: int) -> None:
    w, h = page.rect.width, page.rect.height
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(48, 42), pymupdf.Point(w - 48, 42))
    shape.finish(color=(0.75, 0.78, 0.84), width=0.8)
    shape.draw_line(pymupdf.Point(48, h - 40), pymupdf.Point(w - 48, h - 40))
    shape.finish(color=(0.75, 0.78, 0.84), width=0.8)
    shape.commit()
    page.insert_text((48, 34), f"{doc_code} — {title}", fontsize=8.5, fontname="helv", color=(0.35, 0.40, 0.50))
    page.insert_text((w - 110, h - 26), f"Page {page_num} / {total}", fontsize=8.5, fontname="helv", color=(0.35, 0.40, 0.50))


def _draw_register_grid(
    page: pymupdf.Page,
    x: float,
    y: float,
    w: float,
    bits: list[tuple[int, int, str, str]],
) -> float:
    """Draw a 16-bit register diagram (bits 15..0). Returns bottom y."""
    col_w = w / 16.0
    shape = page.new_shape()
    # Bit number row
    for b in range(16):
        bx = x + b * col_w
        bit_idx = 15 - b
        shape.draw_rect(pymupdf.Rect(bx, y, bx + col_w, y + 16))
        shape.finish(color=(0.55, 0.60, 0.68), fill=(0.93, 0.95, 0.98), width=0.6)
    shape.commit()
    for b in range(16):
        bx = x + b * col_w
        page.insert_text((bx + col_w * 0.28, y + 11.5), str(15 - b), fontsize=7.5, fontname="helv", color=(0.15, 0.2, 0.3))

    # Field boxes row
    fy = y + 16
    fh = 26
    shape2 = page.new_shape()
    for msb, lsb, label, acc in bits:
        left_idx = 15 - msb
        span = msb - lsb + 1
        rx = x + left_idx * col_w
        rw = span * col_w
        fill = (0.98, 0.96, 0.86) if "DTG" in label else (0.98, 0.99, 1.0)
        shape2.draw_rect(pymupdf.Rect(rx, fy, rx + rw, fy + fh))
        shape2.finish(color=(0.25, 0.32, 0.45), fill=fill, width=0.8)
        shape2.draw_rect(pymupdf.Rect(rx, fy + fh, rx + rw, fy + fh + 14))
        shape2.finish(color=(0.55, 0.60, 0.68), fill=(0.96, 0.97, 0.99), width=0.5)
    shape2.commit()

    for msb, lsb, label, acc in bits:
        left_idx = 15 - msb
        span = msb - lsb + 1
        rx = x + left_idx * col_w
        rw = span * col_w
        page.insert_text((rx + 4, fy + 16), label, fontsize=7.5 if span == 1 else 8.5, fontname="helv", color=(0.05, 0.1, 0.2))
        page.insert_text((rx + 4, fy + fh + 10), acc, fontsize=7.0, fontname="cour", color=(0.35, 0.40, 0.50))

    return fy + fh + 22


def _draw_deadtime_waveform(page: pymupdf.Page, x: float, y: float, w: float) -> float:
    """Draw vector timing diagram for OC1REF, OC1, OC1N with t_DTG dead-time."""
    shape = page.new_shape()
    box = pymupdf.Rect(x, y, x + w, y + 138)
    shape.draw_rect(box)
    shape.finish(color=(0.75, 0.80, 0.88), fill=(0.985, 0.99, 1.0), width=0.8)

    lx = x + 76
    rx = x + w - 24
    mid1 = lx + 95
    dtg = 28
    mid2 = rx - 105

    # OC1REF: low -> high at mid1 -> low at mid2
    y_ref_hi, y_ref_lo = y + 22, y + 40
    pts_ref = [(lx, y_ref_lo), (mid1, y_ref_lo), (mid1, y_ref_hi), (mid2, y_ref_hi), (mid2, y_ref_lo), (rx, y_ref_lo)]
    for a, b in zip(pts_ref, pts_ref[1:]):
        shape.draw_line(pymupdf.Point(*a), pymupdf.Point(*b))
    shape.finish(color=(0.15, 0.35, 0.78), width=1.4)

    # OC1: delayed rising edge by dtg, falls at mid2
    y_oc_hi, y_oc_lo = y + 58, y + 76
    pts_oc = [(lx, y_oc_lo), (mid1 + dtg, y_oc_lo), (mid1 + dtg, y_oc_hi), (mid2, y_oc_hi), (mid2, y_oc_lo), (rx, y_oc_lo)]
    for a, b in zip(pts_oc, pts_oc[1:]):
        shape.draw_line(pymupdf.Point(*a), pymupdf.Point(*b))
    shape.finish(color=(0.05, 0.55, 0.32), width=1.5)

    # OC1N: high -> falls at mid1, delayed rising edge at mid2 + dtg
    y_ocn_hi, y_ocn_lo = y + 94, y + 112
    pts_ocn = [(lx, y_ocn_hi), (mid1, y_ocn_hi), (mid1, y_ocn_lo), (mid2 + dtg, y_ocn_lo), (mid2 + dtg, y_ocn_hi), (rx, y_ocn_hi)]
    for a, b in zip(pts_ocn, pts_ocn[1:]):
        shape.draw_line(pymupdf.Point(*a), pymupdf.Point(*b))
    shape.finish(color=(0.78, 0.25, 0.15), width=1.5)

    # Dead-time vertical dashed guides + shaded bands
    shape.draw_rect(pymupdf.Rect(mid1, y + 16, mid1 + dtg, y + 118))
    shape.finish(color=None, fill=(1.0, 0.93, 0.45), fill_opacity=0.35)
    shape.draw_rect(pymupdf.Rect(mid2, y + 16, mid2 + dtg, y + 118))
    shape.finish(color=None, fill=(1.0, 0.93, 0.45), fill_opacity=0.35)
    shape.commit()

    page.insert_text((x + 12, y + 35), "OC1REF", fontsize=8.5, fontname="cour", color=(0.15, 0.35, 0.78))
    page.insert_text((x + 12, y + 71), "OC1 (High)", fontsize=8.5, fontname="cour", color=(0.05, 0.55, 0.32))
    page.insert_text((x + 12, y + 107), "OC1N (Low)", fontsize=8.5, fontname="cour", color=(0.78, 0.25, 0.15))
    page.insert_text((mid1 + 2, y + 129), "t_DTG", fontsize=8, fontname="cour", color=(0.55, 0.35, 0.0))
    page.insert_text((mid2 + 2, y + 129), "t_DTG", fontsize=8, fontname="cour", color=(0.55, 0.35, 0.0))
    page.insert_text((x + 12, y + 131), "Both OC1 & OC1N stay LOW during dead-time t_DTG (prevents MOSFET shoot-through)", fontsize=7.5, fontname="helv", color=(0.3, 0.35, 0.42))
    return y + 148


def _draw_spi_waveform(page: pymupdf.Page, x: float, y: float, w: float) -> float:
    """Draw vector timing diagram for SPI NSS closing sequence."""
    shape = page.new_shape()
    shape.draw_rect(pymupdf.Rect(x, y, x + w, y + 118))
    shape.finish(color=(0.75, 0.80, 0.88), fill=(0.985, 0.99, 1.0), width=0.8)

    lx = x + 76
    rx = x + w - 24
    # SCK burst
    sck_y_hi, sck_y_lo = y + 20, y + 34
    cur_x = lx + 20
    for i in range(16):
        nx = cur_x + 12
        shape.draw_line(pymupdf.Point(cur_x, sck_y_lo), pymupdf.Point(cur_x, sck_y_hi))
        shape.draw_line(pymupdf.Point(cur_x, sck_y_hi), pymupdf.Point(cur_x + 6, sck_y_hi))
        shape.draw_line(pymupdf.Point(cur_x + 6, sck_y_hi), pymupdf.Point(cur_x + 6, sck_y_lo))
        shape.draw_line(pymupdf.Point(cur_x + 6, sck_y_lo), pymupdf.Point(nx, sck_y_lo))
        cur_x = nx
    shape.finish(color=(0.15, 0.35, 0.78), width=1.2)

    # BSY flag stays high until last SCK finishes at cur_x
    bsy_hi, bsy_lo = y + 52, y + 66
    pts_bsy = [(lx, bsy_lo), (lx + 20, bsy_lo), (lx + 20, bsy_hi), (cur_x, bsy_hi), (cur_x, bsy_lo), (rx, bsy_lo)]
    for a, b in zip(pts_bsy, pts_bsy[1:]):
        shape.draw_line(pymupdf.Point(*a), pymupdf.Point(*b))
    shape.finish(color=(0.78, 0.25, 0.15), width=1.4)

    # NSS goes high only AFTER BSY == 0
    nss_hi, nss_lo = y + 82, y + 96
    pts_nss = [(lx, nss_hi), (lx + 12, nss_hi), (lx + 12, nss_lo), (cur_x + 18, nss_lo), (cur_x + 18, nss_hi), (rx, nss_hi)]
    for a, b in zip(pts_nss, pts_nss[1:]):
        shape.draw_line(pymupdf.Point(*a), pymupdf.Point(*b))
    shape.finish(color=(0.05, 0.55, 0.32), width=1.4)
    shape.commit()

    page.insert_text((x + 12, y + 31), "SCK", fontsize=8.5, fontname="cour", color=(0.15, 0.35, 0.78))
    page.insert_text((x + 12, y + 63), "SPI_SR.BSY", fontsize=8.5, fontname="cour", color=(0.78, 0.25, 0.15))
    page.insert_text((x + 12, y + 93), "NSS (CS)", fontsize=8.5, fontname="cour", color=(0.05, 0.55, 0.32))
    page.insert_text((cur_x - 2, y + 109), "Wait TXE=1 then BSY=0 before raising NSS!", fontsize=8.0, fontname="helv", color=(0.55, 0.25, 0.05))
    return y + 126


def build_rm0090_pdf(out_path: Path) -> None:
    doc = pymupdf.open()
    total = 6
    toc = []

    # Page 1: Clock Tree & Timer x2 rule
    p1 = doc.new_page(width=595, height=842)
    _header_footer(p1, "RM0090", "STM32F407 Reference Manual (Excerpt)", 1, total)
    toc.append([1, "6 Reset and clock control (RCC)", 1, 68])
    toc.append([2, "6.2 Clocks and APB bus limits", 1, 118])
    p1.insert_text((48, 82), "6 Reset and clock control (RCC)", fontsize=15, fontname="helv", color=(0.08, 0.14, 0.28))
    p1.insert_text((48, 120), "6.2 Clocks and APB bus limits", fontsize=12, fontname="helv", color=(0.12, 0.22, 0.42))
    lines_p1 = [
        "SYSCLK max frequency: 168 MHz (when VOS = 1, Over-drive / Scale 1).",
        "HCLK (AHB bus) max frequency: 168 MHz.",
        "PCLK1 (APB1 low-speed peripheral bus) max frequency: 42 MHz (do NOT exceed 42 MHz).",
        "PCLK2 (APB2 high-speed peripheral bus) max frequency: 84 MHz.",
        "Timer clock multiplier rule: if APBx prescaler == 1, TIMxCLK = PCLKx; otherwise TIMxCLK = 2 * PCLKx.",
        "Therefore at SYSCLK=168 MHz with APB1=/4 (42 MHz) and APB2=/2 (84 MHz):",
        "  - APB1 Timers (TIM2..TIM7, TIM12..TIM14) receive 84 MHz.",
        "  - APB2 Timers (TIM1, TIM8, TIM9..TIM11) receive 168 MHz (t_DTS = 5.952 ns at CKD=00).",
        "Always keep HSE_VALUE preprocessor define in IDE (Keil/GCC) identical to RCC.HSE_VALUE in CubeMX.",
    ]
    y = 148
    for ln in lines_p1:
        p1.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 18

    # Page 2: 17.3.11 Complementary outputs & dead-time waveform
    p2 = doc.new_page(width=595, height=842)
    _header_footer(p2, "RM0090", "Advanced-control timers (TIM1/TIM8)", 2, total)
    toc.append([1, "17 Advanced-control timers (TIM1 and TIM8)", 2, 68])
    toc.append([2, "17.3.11 Complementary outputs and dead-time insertion", 2, 108])
    p2.insert_text((48, 82), "17 Advanced-control timers (TIM1 and TIM8)", fontsize=15, fontname="helv", color=(0.08, 0.14, 0.28))
    p2.insert_text((48, 112), "17.3.11 Complementary outputs and dead-time insertion", fontsize=12, fontname="helv", color=(0.12, 0.22, 0.42))
    lines_p2 = [
        "TIM1 and TIM8 can drive complementary outputs OCx and OCxN for half-bridge or 3-phase inverters.",
        "To prevent cross-conduction (shoot-through) between high-side and low-side MOSFETs during switching,",
        "hardware dead-time insertion delays the rising edge of both OCx and OCxN by duration t_DTG.",
        "Warning: Leaving TIM1_BDTR.DTG[7:0] = 0 when CHx and CHxN are enabled causes simultaneous turn-on!",
        "The dead-time clock period t_DTS is derived from internal timer clock f_CK_INT via TIMx_CR1.CKD[1:0]:",
        "  - CKD[1:0] = 00 -> t_DTS = t_CK_INT (1 / 168 MHz = 5.9524 ns)",
        "  - CKD[1:0] = 01 -> t_DTS = 2 * t_CK_INT",
        "  - CKD[1:0] = 10 -> t_DTS = 4 * t_CK_INT",
    ]
    y = 138
    for ln in lines_p2:
        p2.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 17
    _draw_deadtime_waveform(p2, 48, y + 10, 499)

    # Page 3: 17.4.18 TIMx_BDTR bitfield & DTG[7:0] 4-range formula
    p3 = doc.new_page(width=595, height=842)
    _header_footer(p3, "RM0090", "TIM1/TIM8 Registers", 3, total)
    toc.append([2, "17.4.18 TIM1 and TIM8 break and dead-time register (TIMx_BDTR)", 3, 68])
    p3.insert_text((48, 82), "17.4.18 TIM1 and TIM8 break and dead-time register (TIMx_BDTR)", fontsize=13.5, fontname="helv", color=(0.08, 0.14, 0.28))
    p3.insert_text((48, 102), "Address offset: 0x44   |   TIM1 Base: 0x40010000 (Abs: 0x40010044)   |   Reset value: 0x00000000", fontsize=9.0, fontname="cour", color=(0.25, 0.30, 0.40))
    y = _draw_register_grid(
        p3,
        48,
        118,
        499,
        [
            (15, 15, "MOE", "rw"),
            (14, 14, "AOE", "rw"),
            (13, 13, "BKP", "rw"),
            (12, 12, "BKE", "rw"),
            (11, 11, "OSSR", "rw"),
            (10, 10, "OSSI", "rw"),
            (9, 8, "LOCK[1:0]", "rw"),
            (7, 0, "DTG[7:0]", "rw"),
        ],
    )
    lines_p3 = [
        "Bits 15 MOE: Main output enable (1: OC and OCN outputs are enabled if CCxE/CCxNE are set).",
        "Bits 12 BKE: Break enable (1: Break inputs BRK enabled to force safe idle state on fault).",
        "Bits 7:0 DTG[7:0]: Dead-time generator setup. Four nonlinear ranges determine actual duration DT:",
        "  Range 0: DTG[7:5] = 0xx (0x00..0x7F) -> DT = DTG[6:0] * t_DTS, step = 1 * t_DTS.",
        "  Range 1: DTG[7:6] = 10  (0x80..0xBF) -> DT = (64 + DTG[5:0]) * 2 * t_DTS, step = 2 * t_DTS.",
        "  Range 2: DTG[7:5] = 110 (0xC0..0xDF) -> DT = (32 + DTG[4:0]) * 8 * t_DTS, step = 8 * t_DTS.",
        "  Range 3: DTG[7:5] = 111 (0xE0..0xFF) -> DT = (32 + DTG[4:0]) * 16 * t_DTS, step = 16 * t_DTS.",
        "Example (168 MHz, CKD=00, t_DTS=5.9524 ns, target 200 ns): DTG = 34 (0x22) -> 34 * 5.9524 = 202.38 ns.",
        "Example (168 MHz, target 1000 ns): DTG = 0x94 (148) -> (64 + 20) * 2 * 5.9524 = 1000.0 ns.",
    ]
    y += 8
    for ln in lines_p3:
        font = "cour" if ln.startswith("  Range") else "helv"
        p3.insert_text((48, y), ln, fontsize=9.2 if font == "cour" else 9.6, fontname=font, color=(0.10, 0.14, 0.20))
        y += 18

    # Page 4: 28.3.9 SPI DMA & NSS closing
    p4 = doc.new_page(width=595, height=842)
    _header_footer(p4, "RM0090", "Serial peripheral interface (SPI)", 4, total)
    toc.append([1, "28 Serial peripheral interface (SPI)", 4, 68])
    toc.append([2, "28.3.9 SPI communication using DMA and NSS closing procedure", 4, 108])
    p4.insert_text((48, 82), "28 Serial peripheral interface (SPI)", fontsize=15, fontname="helv", color=(0.08, 0.14, 0.28))
    p4.insert_text((48, 112), "28.3.9 SPI communication using DMA and NSS closing procedure", fontsize=12, fontname="helv", color=(0.12, 0.22, 0.42))
    lines_p4 = [
        "When transferring frames over SPI1 with DMA, DMA completion IRQ fires as soon as the last byte",
        "is copied into SPI_DR (transmit buffer), BEFORE the shift register finishes clocking bits out on MOSI.",
        "Critical procedure to disable SPI or pull NSS (Chip Select) high cleanly:",
        "  1. Wait until SPI_SR.TXE = 1 (transmit buffer is empty).",
        "  2. Wait until SPI_SR.BSY = 0 (last byte shift transfer has physically completed on SCK).",
        "  3. Only then raise NSS high and clear SPI_CR1.SPE = 0.",
        "Prematurely raising NSS inside the DMA TC interrupt truncates the final SPI clock cycles.",
    ]
    y = 140
    for ln in lines_p4:
        p4.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 18
    _draw_spi_waveform(p4, 48, y + 10, 499)

    # Page 5: 30.3.4 USART_BRR
    p5 = doc.new_page(width=595, height=842)
    _header_footer(p5, "RM0090", "Universal synchronous asynchronous receiver transmitter (USART)", 5, total)
    toc.append([1, "30 Universal synchronous asynchronous receiver transmitter (USART)", 5, 68])
    toc.append([2, "30.3.4 Fractional baud rate generation (USART_BRR)", 5, 108])
    p5.insert_text((48, 82), "30 Universal synchronous asynchronous receiver transmitter (USART)", fontsize=14, fontname="helv", color=(0.08, 0.14, 0.28))
    p5.insert_text((48, 112), "30.3.4 Fractional baud rate generation (USART_BRR)", fontsize=12, fontname="helv", color=(0.12, 0.22, 0.42))
    lines_p5 = [
        "USART1 and USART6 are clocked from PCLK2 (max 84 MHz); USART2/3/UART4/5 use PCLK1 (max 42 MHz).",
        "Baud rate formula (OVER8 = 0, oversampling by 16):",
        "  Tx/Rx baud = f_PCLK / (16 * USARTDIV)",
        "  USART_BRR[15:4] = DIV_Mantissa, USART_BRR[3:0] = DIV_Fraction (in 1/16ths).",
        "Example: PCLK2 = 84 MHz, Baud = 115200 -> USARTDIV = 45.5729 -> Mantissa = 45 (0x2D), Frac = 9 -> BRR = 0x02D9.",
        "Keep total clock + divider baudrate error within +/- 2.0% to avoid framing errors across temperature drift.",
    ]
    y = 142
    for ln in lines_p5:
        p5.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 18

    # Page 6: 32.7.7 bxCAN CAN_BTR
    p6 = doc.new_page(width=595, height=842)
    _header_footer(p6, "RM0090", "Controller area network (bxCAN)", 6, total)
    toc.append([1, "32 Controller area network (bxCAN)", 6, 68])
    toc.append([2, "32.7.7 CAN bit timing register (CAN_BTR)", 6, 108])
    p6.insert_text((48, 82), "32 Controller area network (bxCAN)", fontsize=15, fontname="helv", color=(0.08, 0.14, 0.28))
    p6.insert_text((48, 112), "32.7.7 CAN bit timing register (CAN_BTR)", fontsize=12, fontname="helv", color=(0.12, 0.22, 0.42))
    lines_p6 = [
        "CAN1 and CAN2 are clocked by PCLK1 (APB1). Nominal bit time consists of:",
        "  Total Time Quanta (Tq) = 1 (SYNC_SEG) + (TS1[3:0] + 1) + (TS2[2:0] + 1).",
        "  Bitrate = f_PCLK1 / ((BRP[9:0] + 1) * Total_Tq).",
        "  Sample Point (%) = (1 + BS1) / (1 + BS1 + BS2) * 100 (CiA recommends 87.5% for 500 kbps / 1 Mbps).",
        "Example at APB1 = 42 MHz for 500 kbps @ 87.5% SP: BRP=6, BS1=11 Tq, BS2=2 Tq (Total 14 Tq -> 500.0 kbps).",
        "Warning: Changing APB1CLKDivider in CubeMX shifts CAN1 bitrate immediately unless BRP/BS1/BS2 are recalculated!",
    ]
    y = 142
    for ln in lines_p6:
        p6.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 18

    doc.set_toc(toc)
    doc.save(str(out_path))
    doc.close()


def build_es0182_pdf(out_path: Path) -> None:
    doc = pymupdf.open()
    total = 3
    toc = []

    p1 = doc.new_page(width=595, height=842)
    _header_footer(p1, "ES0182", "STM32F405xx/407xx Silicon Errata Sheet", 1, total)
    toc.append([1, "2 Silicon limitations", 1, 68])
    toc.append([2, "2.1.13 I2C1 analog noise filter may lock BUSY flag high upon spurious glitch", 1, 108])
    p1.insert_text((48, 82), "2 Silicon limitations", fontsize=15, fontname="helv", color=(0.08, 0.14, 0.28))
    p1.insert_text((48, 112), "2.1.13 I2C1 analog noise filter may lock BUSY flag high upon spurious glitch", fontsize=11.5, fontname="helv", color=(0.72, 0.18, 0.12))
    lines_e1 = [
        "Description:",
        "After a spurious glitch or incomplete slave transaction on SDA/SCL during power-up or hot-plug,",
        "the I2C1 analog filter can latch I2C_SR2.BUSY = 1 permanently before the first START condition.",
        "Once BUSY is stuck high, HAL_I2C_Master_Transmit and I2C1 DMA transfers immediately return HAL_BUSY.",
        "Workaround:",
        "1. Configure SCL/SDA pins as GPIO open-drain outputs and toggle SCL 9+ clock pulses until SDA releases.",
        "2. Assert and release software reset I2C_CR1.SWRST = 1 -> 0 after enabling peripheral clock.",
        "3. Re-initialize I2C1 registers before starting I2C1_TX / I2C1_RX DMA streams.",
    ]
    y = 142
    for ln in lines_e1:
        p1.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 18

    p2 = doc.new_page(width=595, height=842)
    _header_footer(p2, "ES0182", "STM32F405xx/407xx Silicon Errata Sheet", 2, total)
    toc.append([2, "2.5.2 SPI master NSS pulse and premature BSY deassertion", 2, 72])
    p2.insert_text((48, 86), "2.5.2 SPI master NSS pulse and premature BSY deassertion", fontsize=12, fontname="helv", color=(0.72, 0.18, 0.12))
    lines_e2 = [
        "Description:",
        "Under high APB2 prescalers, disabling SPI1 or asserting hardware NSS immediately after DMA TX",
        "complete interrupt can corrupt the final clock edge of the transmitted frame.",
        "Workaround:",
        "Poll SPI_SR.TXE == 1 and SPI_SR.BSY == 0 before deasserting software NSS (GPIO CS) or clearing SPE.",
    ]
    y = 120
    for ln in lines_e2:
        p2.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 18

    p3 = doc.new_page(width=595, height=842)
    _header_footer(p3, "ES0182", "STM32F405xx/407xx Silicon Errata Sheet", 3, total)
    toc.append([2, "2.8.1 CAN1 bxCAN clock drift when APB1 prescaler changes", 3, 72])
    p3.insert_text((48, 86), "2.8.1 CAN1 bxCAN clock drift when APB1 prescaler changes", fontsize=12, fontname="helv", color=(0.72, 0.18, 0.12))
    lines_e3 = [
        "Description:",
        "bxCAN bit timing depends strictly on APB1 peripheral clock PCLK1 (not 2x timer clock).",
        "If CubeMX APB1 prescaler changes (for example from /4 = 42 MHz to /8 = 21 MHz or HSE shifts to 25 MHz),",
        "existing BRP/TS1/TS2 values produce an off-spec bus bitrate and cause CAN Bus-Off / ACK errors.",
        "Workaround:",
        "Recompute CAN_BTR (BRP, BS1, BS2) whenever APB1 or HSE_VALUE is modified.",
    ]
    y = 120
    for ln in lines_e3:
        p3.insert_text((48, y), ln, fontsize=9.8, fontname="helv", color=(0.12, 0.14, 0.18))
        y += 18

    doc.set_toc(toc)
    doc.save(str(out_path))
    doc.close()


def build_svd(out_path: Path) -> None:
    svd_xml = """<?xml version="1.0" encoding="utf-8"?>
<device schemaVersion="1.1">
  <name>STM32F407</name>
  <version>1.0</version>
  <description>STM32F407VG Cortex-M4 Motor Drive Reference Subset SVD</description>
  <size>32</size>
  <access>read-write</access>
  <resetValue>0x00000000</resetValue>
  <peripherals>
    <peripheral>
      <name>TIM1</name>
      <groupName>TIM</groupName>
      <description>Advanced-control timer 1</description>
      <baseAddress>0x40010000</baseAddress>
      <registers>
        <register>
          <name>CR1</name>
          <description>Control register 1</description>
          <addressOffset>0x00</addressOffset>
          <size>32</size>
          <resetValue>0x00000000</resetValue>
          <fields>
            <field><name>CKD</name><bitOffset>8</bitOffset><bitWidth>2</bitWidth><description>Clock division for dead-time and digital filters</description>
              <enumeratedValues>
                <enumeratedValue><name>Div1</name><value>0</value></enumeratedValue>
                <enumeratedValue><name>Div2</name><value>1</value></enumeratedValue>
                <enumeratedValue><name>Div4</name><value>2</value></enumeratedValue>
              </enumeratedValues>
            </field>
            <field><name>ARPE</name><bitOffset>7</bitOffset><bitWidth>1</bitWidth><description>Auto-reload preload enable</description></field>
            <field><name>CEN</name><bitOffset>0</bitOffset><bitWidth>1</bitWidth><description>Counter enable</description></field>
          </fields>
        </register>
        <register>
          <name>PSC</name>
          <description>Prescaler</description>
          <addressOffset>0x28</addressOffset>
          <fields><field><name>PSC</name><bitOffset>0</bitOffset><bitWidth>16</bitWidth><description>Prescaler value (CK_CNT = f_CK_PSC / (PSC + 1))</description></field></fields>
        </register>
        <register>
          <name>ARR</name>
          <description>Auto-reload register</description>
          <addressOffset>0x2C</addressOffset>
          <resetValue>0x0000FFFF</resetValue>
          <fields><field><name>ARR</name><bitOffset>0</bitOffset><bitWidth>16</bitWidth><description>Auto-reload value</description></field></fields>
        </register>
        <register>
          <name>BDTR</name>
          <description>Break and dead-time register</description>
          <addressOffset>0x44</addressOffset>
          <size>32</size>
          <resetValue>0x00000000</resetValue>
          <fields>
            <field><name>MOE</name><bitOffset>15</bitOffset><bitWidth>1</bitWidth><description>Main output enable</description></field>
            <field><name>AOE</name><bitOffset>14</bitOffset><bitWidth>1</bitWidth><description>Automatic output enable</description></field>
            <field><name>BKP</name><bitOffset>13</bitOffset><bitWidth>1</bitWidth><description>Break polarity</description></field>
            <field><name>BKE</name><bitOffset>12</bitOffset><bitWidth>1</bitWidth><description>Break enable</description></field>
            <field><name>OSSR</name><bitOffset>11</bitOffset><bitWidth>1</bitWidth><description>Off-state selection for Run mode</description></field>
            <field><name>OSSI</name><bitOffset>10</bitOffset><bitWidth>1</bitWidth><description>Off-state selection for Idle mode</description></field>
            <field><name>LOCK</name><bitOffset>8</bitOffset><bitWidth>2</bitWidth><description>Lock configuration</description></field>
            <field><name>DTG</name><bitRange>[7:0]</bitRange><description>Dead-time generator setup (4 nonlinear ranges)</description></field>
          </fields>
        </register>
      </registers>
    </peripheral>
    <peripheral derivedFrom="TIM1">
      <name>TIM8</name>
      <description>Advanced-control timer 8</description>
      <baseAddress>0x40010400</baseAddress>
    </peripheral>
    <peripheral>
      <name>USART1</name>
      <groupName>USART</groupName>
      <description>Universal synchronous asynchronous receiver transmitter 1</description>
      <baseAddress>0x40011000</baseAddress>
      <registers>
        <register>
          <name>SR</name>
          <description>Status register</description>
          <addressOffset>0x00</addressOffset>
          <resetValue>0x00C00000</resetValue>
          <fields>
            <field><name>TXE</name><bitOffset>7</bitOffset><bitWidth>1</bitWidth><description>Transmit data register empty</description></field>
            <field><name>TC</name><bitOffset>6</bitOffset><bitWidth>1</bitWidth><description>Transmission complete</description></field>
            <field><name>RXNE</name><bitOffset>5</bitOffset><bitWidth>1</bitWidth><description>Read data register not empty</description></field>
            <field><name>ORE</name><bitOffset>3</bitOffset><bitWidth>1</bitWidth><description>Overrun error</description></field>
          </fields>
        </register>
        <register>
          <name>BRR</name>
          <description>Baud rate register</description>
          <addressOffset>0x08</addressOffset>
          <fields>
            <field><name>DIV_Mantissa</name><bitOffset>4</bitOffset><bitWidth>12</bitWidth><description>Mantissa of USARTDIV</description></field>
            <field><name>DIV_Fraction</name><bitOffset>0</bitOffset><bitWidth>4</bitWidth><description>Fraction of USARTDIV (1/16ths when OVER8=0)</description></field>
          </fields>
        </register>
      </registers>
    </peripheral>
    <peripheral>
      <name>SPI1</name>
      <groupName>SPI</groupName>
      <description>Serial peripheral interface 1</description>
      <baseAddress>0x40013000</baseAddress>
      <registers>
        <register>
          <name>CR1</name>
          <description>Control register 1</description>
          <addressOffset>0x00</addressOffset>
          <fields>
            <field><name>SSM</name><bitOffset>9</bitOffset><bitWidth>1</bitWidth><description>Software slave management</description></field>
            <field><name>SPE</name><bitOffset>6</bitOffset><bitWidth>1</bitWidth><description>SPI enable</description></field>
            <field><name>BR</name><bitOffset>3</bitOffset><bitWidth>3</bitWidth><description>Baud rate control</description></field>
            <field><name>MSTR</name><bitOffset>2</bitOffset><bitWidth>1</bitWidth><description>Master selection</description></field>
          </fields>
        </register>
        <register>
          <name>SR</name>
          <description>Status register</description>
          <addressOffset>0x08</addressOffset>
          <resetValue>0x00000002</resetValue>
          <fields>
            <field><name>BSY</name><bitOffset>7</bitOffset><bitWidth>1</bitWidth><description>Busy flag (do not raise NSS while BSY=1)</description></field>
            <field><name>TXE</name><bitOffset>1</bitOffset><bitWidth>1</bitWidth><description>Transmit buffer empty</description></field>
            <field><name>RXNE</name><bitOffset>0</bitOffset><bitWidth>1</bitWidth><description>Receive buffer not empty</description></field>
          </fields>
        </register>
      </registers>
    </peripheral>
    <peripheral>
      <name>I2C1</name>
      <groupName>I2C</groupName>
      <description>Inter-integrated circuit 1</description>
      <baseAddress>0x40005400</baseAddress>
      <registers>
        <register>
          <name>CR1</name>
          <description>Control register 1</description>
          <addressOffset>0x00</addressOffset>
          <fields>
            <field><name>SWRST</name><bitOffset>15</bitOffset><bitWidth>1</bitWidth><description>Software reset (used in ES0182 2.1.13 BUSY recovery)</description></field>
            <field><name>PE</name><bitOffset>0</bitOffset><bitWidth>1</bitWidth><description>Peripheral enable</description></field>
          </fields>
        </register>
        <register>
          <name>SR2</name>
          <description>Status register 2</description>
          <addressOffset>0x18</addressOffset>
          <fields>
            <field><name>BUSY</name><bitOffset>1</bitOffset><bitWidth>1</bitWidth><description>Bus busy flag</description></field>
          </fields>
        </register>
      </registers>
    </peripheral>
    <peripheral>
      <name>CAN1</name>
      <groupName>CAN</groupName>
      <description>Controller area network 1</description>
      <baseAddress>0x40006400</baseAddress>
      <registers>
        <register>
          <name>BTR</name>
          <description>Bit timing register</description>
          <addressOffset>0x1C</addressOffset>
          <resetValue>0x01230000</resetValue>
          <fields>
            <field><name>SJW</name><bitOffset>24</bitOffset><bitWidth>2</bitWidth><description>Resynchronization jump width - 1</description></field>
            <field><name>TS2</name><bitOffset>20</bitOffset><bitWidth>3</bitWidth><description>Time segment 2 - 1</description></field>
            <field><name>TS1</name><bitOffset>16</bitOffset><bitWidth>4</bitWidth><description>Time segment 1 - 1</description></field>
            <field><name>BRP</name><bitOffset>0</bitOffset><bitWidth>10</bitWidth><description>Baud rate prescaler - 1</description></field>
          </fields>
        </register>
      </registers>
    </peripheral>
  </peripherals>
</device>
"""
    out_path.write_text(svd_xml, encoding="utf-8")


def build_pin_xml(out_path: Path) -> None:
    pin_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Mcu Family="STM32F4" Package="LQFP100" RefName="STM32F407VGTx">
  <Pin Name="PA5" Position="30" Type="I/O">
    <Signal Name="SPI1_SCK"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF5_SPI1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="TIM2_CH1"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF1_TIM2</PossibleValue></SpecificParameter></Signal>
    <Signal Name="ADC1_IN5"/>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PA6" Position="31" Type="I/O">
    <Signal Name="SPI1_MISO"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF5_SPI1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="TIM3_CH1"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF2_TIM3</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PA7" Position="32" Type="I/O">
    <Signal Name="SPI1_MOSI"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF5_SPI1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="TIM1_CH1N"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF1_TIM1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PA8" Position="67" Type="I/O">
    <Signal Name="TIM1_CH1"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF1_TIM1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="RCC_MCO_1"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF0_MCO</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PA9" Position="68" Type="I/O">
    <Signal Name="USART1_TX"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF7_USART1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="TIM1_CH2"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF1_TIM1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="I2C3_SMBA"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF4_I2C3</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PA10" Position="69" Type="I/O">
    <Signal Name="USART1_RX"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF7_USART1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="TIM1_CH3"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF1_TIM1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PB6" Position="92" Type="I/O">
    <Signal Name="I2C1_SCL"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF4_I2C1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="USART1_TX"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF7_USART1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PB7" Position="93" Type="I/O">
    <Signal Name="I2C1_SDA"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF4_I2C1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="USART1_RX"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF7_USART1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PB13" Position="52" Type="I/O">
    <Signal Name="TIM1_CH1N"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF1_TIM1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="SPI2_SCK"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF5_SPI2</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PD0" Position="81" Type="I/O">
    <Signal Name="CAN1_RX"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF9_CAN1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
  <Pin Name="PD1" Position="82" Type="I/O">
    <Signal Name="CAN1_TX"><SpecificParameter Name="GPIO_AF"><PossibleValue>GPIO_AF9_CAN1</PossibleValue></SpecificParameter></Signal>
    <Signal Name="GPIO"/>
  </Pin>
</Mcu>
"""
    out_path.write_text(pin_xml, encoding="utf-8")


def build_ioc_and_uvprojx(base_dir: Path) -> None:
    ioc_v1 = """#MicroXplorer Configuration settings - do not modify
Mcu.Family=STM32F4
Mcu.Name=STM32F407V(E-G)Tx
Mcu.Package=LQFP100
Mcu.UserName=STM32F407VGTx
MxCube.Version=6.11.0
ProjectManager.ProjectName=motor_ctrl
ProjectManager.TargetToolchain=MDK-ARM V5.32
RCC.HSE_VALUE=8000000
RCC.HSI_VALUE=16000000
RCC.PLLM=4
RCC.PLLN=168
RCC.PLLP=RCC_PLLP_DIV2
RCC.SYSCLKFreq_VALUE=168000000
RCC.HCLKFreq_VALUE=168000000
RCC.PCLK1Freq_VALUE=42000000
RCC.PCLK2Freq_VALUE=84000000
RCC.APB1TimFreq_Value=84000000
RCC.APB2TimFreq_Value=168000000
RCC.AHBCLKDivider=RCC_SYSCLK_DIV1
RCC.APB1CLKDivider=RCC_HCLK_DIV4
RCC.APB2CLKDivider=RCC_HCLK_DIV2
PA8.Signal=TIM1_CH1
PA8.GPIO_Label=PWM_UH
PB13.Signal=TIM1_CH1N
PB13.GPIO_Label=PWM_UL
PA9.Signal=USART1_TX
PA9.GPIO_Label=DBG_TX
PA10.Signal=USART1_RX
PA10.GPIO_Label=DBG_RX
PA5.Signal=SPI1_SCK
PA6.Signal=SPI1_MISO
PA7.Signal=SPI1_MOSI
PA4.Signal=GPIO_Output
PA4.GPIO_Label=ENC_NSS
PD0.Signal=CAN1_RX
PD1.Signal=CAN1_TX
TIM1.DeadTime=34
TIM1.Period=4199
TIM1.Prescaler=0
USART1.BaudRate=115200
CAN1.Prescaler=6
CAN1.BS1=CAN_BS1_11TQ
CAN1.BS2=CAN_BS2_2TQ
CAN1.TargetBitrateKbps=500
SPI1.Mode=SPI_MODE_MASTER
Dma.SPI1_TX.0.Request=SPI1_TX
Dma.SPI1_TX.0.Direction=DMA_MEMORY_TO_PERIPH
Dma.SPI1_TX.0.Mode=DMA_NORMAL
NVIC.TIM1_UP_TIM10_IRQn=true:1:0
"""

    ioc_v2 = """#MicroXplorer Configuration settings - do not modify
Mcu.Family=STM32F4
Mcu.Name=STM32F407V(E-G)Tx
Mcu.Package=LQFP100
Mcu.UserName=STM32F407VGTx
MxCube.Version=6.11.0
ProjectManager.ProjectName=motor_ctrl
ProjectManager.TargetToolchain=MDK-ARM V5.32
RCC.HSE_VALUE=25000000
RCC.HSI_VALUE=16000000
RCC.PLLM=25
RCC.PLLN=336
RCC.PLLP=RCC_PLLP_DIV2
RCC.SYSCLKFreq_VALUE=168000000
RCC.HCLKFreq_VALUE=168000000
RCC.PCLK1Freq_VALUE=24000000
RCC.PCLK2Freq_VALUE=84000000
RCC.APB1TimFreq_Value=48000000
RCC.APB2TimFreq_Value=168000000
RCC.AHBCLKDivider=RCC_SYSCLK_DIV1
RCC.APB1CLKDivider=RCC_HCLK_DIV8
RCC.APB2CLKDivider=RCC_HCLK_DIV2
PA8.Signal=TIM1_CH1
PA8.GPIO_Label=PWM_UH
PB13.Signal=TIM1_CH1N
PB13.GPIO_Label=PWM_UL
PA9.Signal=GPIO_Output
PA9.GPIO_Label=STATUS_LED
PA10.Signal=USART1_RX
PA10.GPIO_Label=DBG_RX
PA5.Signal=SPI1_SCK
PA6.Signal=SPI1_MISO
PA7.Signal=SPI1_MOSI
PA4.Signal=GPIO_Output
PA4.GPIO_Label=ENC_NSS
PB6.Signal=I2C1_SCL
PB7.Signal=I2C1_SDA
PD0.Signal=CAN1_RX
PD1.Signal=CAN1_TX
TIM1.DeadTime=0
TIM1.Period=4199
TIM1.Prescaler=0
USART1.BaudRate=115200
CAN1.Prescaler=6
CAN1.BS1=CAN_BS1_11TQ
CAN1.BS2=CAN_BS2_2TQ
CAN1.TargetBitrateKbps=500
SPI1.Mode=SPI_MODE_MASTER
I2C1.ClockSpeed=400000
Dma.SPI1_TX.0.Request=SPI1_TX
Dma.SPI1_TX.0.Direction=DMA_MEMORY_TO_PERIPH
Dma.SPI1_TX.0.Mode=DMA_NORMAL
NVIC.TIM1_UP_TIM10_IRQn=true:1:0
"""

    uv_template = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<Project xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Targets>
    <Target>
      <TargetName>motor_ctrl</TargetName>
      <TargetOption>
        <TargetCommonOption>
          <Device>STM32F407VGTx</Device>
          <Vendor>STMicroelectronics</Vendor>
          <OutputName>motor_ctrl</OutputName>
        </TargetCommonOption>
        <TargetArmAds>
          <Cads>
            <Optim>{optim}</Optim>
            <VariousControls>
              <Define>{defines}</Define>
              <IncludePath>../Core/Inc;../Drivers/STM32F4xx_HAL_Driver/Inc;../App/Inc</IncludePath>
            </VariousControls>
          </Cads>
          <LDads>
            <ScatterFile>motor_ctrl/motor_ctrl.sct</ScatterFile>
          </LDads>
        </TargetArmAds>
      </TargetOption>
      <Groups>
        <Group>
          <GroupName>Application/User</GroupName>
          <Files>
            <File><FilePath>../Core/Src/main.c</FilePath></File>
            <File><FilePath>../Core/Src/stm32f4xx_it.c</FilePath></File>{extra_files}
          </Files>
        </Group>
        <Group>
          <GroupName>Drivers/HAL</GroupName>
          <Files>
            <File><FilePath>../Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal_tim.c</FilePath></File>
            <File><FilePath>../Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal_can.c</FilePath></File>
          </Files>
        </Group>
      </Groups>
    </Target>
  </Targets>
</Project>
"""
    (base_dir / "motor_ctrl_v1.ioc").write_text(ioc_v1, encoding="utf-8")
    (base_dir / "motor_ctrl_v2.ioc").write_text(ioc_v2, encoding="utf-8")
    (base_dir / "motor_ctrl_v1.uvprojx").write_text(
        uv_template.format(
            optim="2",
            defines="USE_HAL_DRIVER,STM32F407xx,HSE_VALUE=8000000U",
            extra_files="\n            <File><FilePath>../App/Src/drv_gate_driver.c</FilePath></File>",
        ),
        encoding="utf-8",
    )
    (base_dir / "motor_ctrl_v2.uvprojx").write_text(
        uv_template.format(
            optim="1",
            defines="USE_HAL_DRIVER,STM32F407xx,HSE_VALUE=8000000U,ENABLE_I2C_SENSOR",
            extra_files="",
        ),
        encoding="utf-8",
    )


def build_rm0090_zh_pdf(out_path: Path) -> None:
    """Generate a crisp 4-page Chinese STM32F407 Reference Manual excerpt using PyMuPDF built-in CJK font."""
    doc = pymupdf.open()
    total = 4
    toc = []

    # Page 1: 第 6 章 复位和时钟控制 (RCC)
    p1 = doc.new_page(width=595, height=842)
    _header_footer(p1, "RM0090 中文节选", "STM32F407 参考手册", 1, total)
    toc.append([1, "6 复位和时钟控制 (RCC)", 1, 68])
    toc.append([2, "6.2 总线时钟频率上限与定时器倍频规则", 1, 114])
    p1.insert_text((48, 82), "6 复位和时钟控制 (RCC)", fontsize=15, fontname="china-ss", color=(0.08, 0.14, 0.28))
    p1.insert_text((48, 118), "6.2 总线时钟频率上限与定时器倍频规则", fontsize=12, fontname="china-ss", color=(0.12, 0.22, 0.42))
    lines_p1 = [
        "系统主频 SYSCLK 最大频率：168 MHz（VOS = 1 模式下）。",
        "AHB 总线 (HCLK) 最大频率：168 MHz。",
        "APB1 低速外设总线 (PCLK1) 最大频率：42 MHz（严禁超过 42 MHz）。",
        "APB2 高速外设总线 (PCLK2) 最大频率：84 MHz。",
        "定时器时钟倍频规则：若 APBx 分频系数为 1，则 TIMxCLK = PCLKx；否则 TIMxCLK = 2 * PCLKx。",
        "因此在 SYSCLK=168 MHz、APB1=/4 (42 MHz)、APB2=/2 (84 MHz) 时：",
        "  - APB1 定时器 (TIM2..TIM7) 实际输入时钟为 84 MHz。",
        "  - APB2 高级定时器 (TIM1, TIM8) 实际输入时钟为 168 MHz（CKD=00 时 t_DTS = 5.9524 ns）。",
        "警告：Keil 工程预处理宏 HSE_VALUE 必须与 CubeMX 中的 RCC.HSE_VALUE 严格保持一致！",
    ]
    y = 148
    for ln in lines_p1:
        p1.insert_text((48, y), ln, fontsize=9.8, fontname="china-ss", color=(0.12, 0.14, 0.18))
        y += 19

    # Page 2: 17.3.11 互补输出与死区时间插入
    p2 = doc.new_page(width=595, height=842)
    _header_footer(p2, "RM0090 中文节选", "高级控制定时器 (TIM1/TIM8)", 2, total)
    toc.append([1, "17 高级控制定时器 (TIM1 和 TIM8)", 2, 68])
    toc.append([2, "17.3.11 互补输出与死区时间插入", 2, 108])
    p2.insert_text((48, 82), "17 高级控制定时器 (TIM1 和 TIM8)", fontsize=15, fontname="china-ss", color=(0.08, 0.14, 0.28))
    p2.insert_text((48, 112), "17.3.11 互补输出与死区时间插入", fontsize=12, fontname="china-ss", color=(0.12, 0.22, 0.42))
    lines_p2 = [
        "TIM1 和 TIM8 可输出带硬件死区的互补通道 OCx 与 OCxN，用于驱动半桥或三相电机逆变器。",
        "为防止高侧与低侧 MOSFET 开关瞬间同时导通造成直通炸管，硬件死区生成器会延迟上升沿 t_DTG。",
        "安全警告：启用 CHx 与 CHxN 互补输出时若将 TIM1_BDTR.DTG[7:0] 设为 0，极易引发直通短路！",
        "死区时间基准周期 t_DTS 由内部定时器时钟 f_CK_INT 与 TIMx_CR1.CKD[1:0] 共同决定：",
        "  - CKD[1:0] = 00 -> t_DTS = t_CK_INT（168 MHz 下约为 5.9524 ns）",
        "  - CKD[1:0] = 01 -> t_DTS = 2 * t_CK_INT",
        "  - CKD[1:0] = 10 -> t_DTS = 4 * t_CK_INT",
    ]
    y = 140
    for ln in lines_p2:
        p2.insert_text((48, y), ln, fontsize=9.8, fontname="china-ss", color=(0.12, 0.14, 0.18))
        y += 18
    _draw_deadtime_waveform(p2, 48, y + 10, 499)

    # Page 3: 17.4.18 刹车和死区寄存器 (TIMx_BDTR)
    p3 = doc.new_page(width=595, height=842)
    _header_footer(p3, "RM0090 中文节选", "TIM1/TIM8 寄存器定义", 3, total)
    toc.append([2, "17.4.18 刹车和死区寄存器 (TIMx_BDTR)", 3, 68])
    p3.insert_text((48, 82), "17.4.18 刹车和死区寄存器 (TIMx_BDTR)", fontsize=13.5, fontname="china-ss", color=(0.08, 0.14, 0.28))
    p3.insert_text((48, 102), "偏移地址: 0x44   |   TIM1 基址: 0x40010000 (绝对地址: 0x40010044)   |   复位值: 0x00000000", fontsize=8.8, fontname="china-ss", color=(0.25, 0.30, 0.40))
    y = _draw_register_grid(
        p3,
        48,
        118,
        499,
        [
            (15, 15, "MOE", "rw"),
            (14, 14, "AOE", "rw"),
            (13, 13, "BKP", "rw"),
            (12, 12, "BKE", "rw"),
            (11, 11, "OSSR", "rw"),
            (10, 10, "OSSI", "rw"),
            (9, 8, "LOCK[1:0]", "rw"),
            (7, 0, "DTG[7:0]", "rw"),
        ],
    )
    lines_p3 = [
        "位 15 MOE：主输出使能（置 1 后，已使能 CCxE/CCxNE 的通道方可输出 PWM）。",
        "位 12 BKE：刹车使能（置 1 允许外部 BRK 故障引脚硬件强制封锁输出）。",
        "位 7:0 DTG[7:0]：死区发生器配置。按高 3 位划分四段非线性编码公式：",
        "  区间 0: DTG[7:5] = 0xx (0x00..0x7F) -> DT = DTG[6:0] * t_DTS，步长 1 * t_DTS。",
        "  区间 1: DTG[7:6] = 10  (0x80..0xBF) -> DT = (64 + DTG[5:0]) * 2 * t_DTS，步长 2 * t_DTS。",
        "  区间 2: DTG[7:5] = 110 (0xC0..0xDF) -> DT = (32 + DTG[4:0]) * 8 * t_DTS，步长 8 * t_DTS。",
        "  区间 3: DTG[7:5] = 111 (0xE0..0xFF) -> DT = (32 + DTG[4:0]) * 16 * t_DTS，步长 16 * t_DTS。",
        "示例（168 MHz, CKD=00, 目标 200 ns 死区）：DTG = 34 (0x22) -> 实际死区 = 202.38 ns。",
        "示例（168 MHz, 目标 1000 ns 死区）：DTG = 0x94 (148) -> 实际死区 = 1000.0 ns。",
    ]
    y += 8
    for ln in lines_p3:
        p3.insert_text((48, y), ln, fontsize=9.4, fontname="china-ss", color=(0.10, 0.14, 0.20))
        y += 19

    # Page 4: 28.3.9 SPI DMA 传输结束与 NSS 片选关闭时序要求
    p4 = doc.new_page(width=595, height=842)
    _header_footer(p4, "RM0090 中文节选", "串行外设接口 (SPI)", 4, total)
    toc.append([1, "28 串行外设接口 (SPI)", 4, 68])
    toc.append([2, "28.3.9 SPI DMA 传输结束与 NSS 片选关闭时序要求", 4, 108])
    p4.insert_text((48, 82), "28 串行外设接口 (SPI)", fontsize=15, fontname="china-ss", color=(0.08, 0.14, 0.28))
    p4.insert_text((48, 112), "28.3.9 SPI DMA 传输结束与 NSS 片选关闭时序要求", fontsize=12, fontname="china-ss", color=(0.12, 0.22, 0.42))
    lines_p4 = [
        "使用 DMA 发送 SPI1 数据帧时，最后一字节写入 SPI_DR 发送缓冲区后就会触发 DMA 传输完成中断，",
        "但此时移位寄存器仍在将最后几位数据通过 MOSI 和 SCK 串行发送出去！",
        "关闭 SPI 或拉高片选 NSS (CS) 前必须严格执行以下三步：",
        "  1. 等待 SPI_SR.TXE = 1（发送缓冲区为空）。",
        "  2. 等待 SPI_SR.BSY = 0（移位寄存器最后一个时钟沿已彻底传输完成）。",
        "  3. 然后方可拉高 NSS 片选引脚并清除 SPI_CR1.SPE = 0。",
        "若直接在 DMA 完成中断里立刻拉高 NSS，会导致最后一字节数据被截断损坏。",
    ]
    y = 140
    for ln in lines_p4:
        p4.insert_text((48, y), ln, fontsize=9.8, fontname="china-ss", color=(0.12, 0.14, 0.18))
        y += 19
    _draw_spi_waveform(p4, 48, y + 10, 499)

    doc.set_toc(toc)
    doc.save(str(out_path))
    doc.close()


def main() -> None:
    (OUT_DIR / "docs").mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "svd").mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "pin_db").mkdir(parents=True, exist_ok=True)

    build_rm0090_pdf(OUT_DIR / "docs" / "RM0090_STM32F407_Excerpt.pdf")
    build_rm0090_zh_pdf(OUT_DIR / "docs" / "RM0090_STM32F407_ZH_Excerpt.pdf")
    build_es0182_pdf(OUT_DIR / "docs" / "ES0182_STM32F407_Errata.pdf")
    build_svd(OUT_DIR / "svd" / "STM32F407_demo.svd")
    build_pin_xml(OUT_DIR / "pin_db" / "STM32F407VGTx_pins.xml")
    build_ioc_and_uvprojx(OUT_DIR)
    print(f"Generated showcase assets in: {OUT_DIR}")


if __name__ == "__main__":
    main()
