"""Generate docs/assets/hero-demo.gif and docs/assets/pr-diff-preview.svg for README showcase."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "assets"
DEMO_PDF = ROOT / "examples" / "stm32f407_motor_drive" / "docs" / "RM0090_STM32F407_Excerpt.pdf"
DEMO_ZH_PDF = ROOT / "examples" / "stm32f407_motor_drive" / "docs" / "RM0090_STM32F407_ZH_Excerpt.pdf"


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        p = Path(path)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_rm0090_page3(pdf_path: Path = DEMO_PDF, keyword: str = "Range 0:") -> tuple[Image.Image, tuple[float, float, float, float] | None]:
    doc = pymupdf.open(str(pdf_path))
    try:
        page = doc[2]  # Page 3: 17.4.18 TIMx_BDTR
        pw, ph = float(page.rect.width), float(page.rect.height)
        hl_norm = None
        for ln in page.get_text("dict", sort=True).get("blocks", []):
            if ln.get("type") != 0:
                continue
            for row in ln.get("lines", []):
                txt = "".join(sp.get("text", "") for sp in row.get("spans", []))
                if keyword in txt and "DTG" in txt:
                    x0, y0, x1, y1 = row["bbox"]
                    hl_norm = (x0 / pw, y0 / ph, x1 / pw, y1 / ph)
                    break
        pix = page.get_pixmap(dpi=130, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return img, hl_norm
    finally:
        doc.close()


def _draw_rounded_rect(draw: ImageDraw.ImageDraw, xy: tuple[int, int, int, int], radius: int, fill, outline=None, width: int = 1):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def build_hero_gif(out_path: Path) -> None:
    W, H = 1120, 600
    ui_fonts = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    mono_fonts = [
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]

    f_title = _load_font(ui_fonts, 16)
    f_body = _load_font(ui_fonts, 14)
    f_small = _load_font(ui_fonts, 12)
    f_mono = _load_font(mono_fonts, 13)
    f_mono_sm = _load_font(mono_fonts, 11)

    pdf_page_img, hl_norm = _render_rm0090_page3()
    # Crop top 62% of page 3 so register diagram + DTG formulas fill the viewer cleanly
    crop_h = int(pdf_page_img.height * 0.60)
    pdf_crop = pdf_page_img.crop((18, 28, pdf_page_img.width - 18, crop_h))
    viewer_w = 504
    scale = viewer_w / pdf_crop.width
    viewer_h = int(pdf_crop.height * scale)
    pdf_scaled = pdf_crop.resize((viewer_w, viewer_h), Image.Resampling.LANCZOS)

    # Calculate highlight box on scaled crop
    hl_box = None
    if hl_norm is not None:
        nx0, ny0, nx1, ny1 = hl_norm
        orig_x0 = nx0 * pdf_page_img.width - 18
        orig_y0 = ny0 * pdf_page_img.height - 28
        orig_x1 = nx1 * pdf_page_img.width - 18
        orig_y1 = ny1 * pdf_page_img.height - 28
        hl_box = (
            int(orig_x0 * scale) - 6,
            int(orig_y0 * scale) - 3,
            int(orig_x1 * scale) + 12,
            int(orig_y1 * scale) + 4,
        )

    frames: list[Image.Image] = []
    durations = [1100, 1300, 1700, 1800]

    for stage in range(4):
        canvas = Image.new("RGB", (W, H), (15, 23, 42))
        d = ImageDraw.Draw(canvas, "RGBA")

        # Window chrome
        _draw_rounded_rect(d, (14, 14, W - 14, H - 14), 14, (19, 27, 46), outline=(51, 65, 85), width=2)
        d.line((14, 52, W - 14, 52), fill=(51, 65, 85), width=1)
        for idx, col in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
            d.ellipse((32 + idx * 18, 28, 43 + idx * 18, 39), fill=col)
        d.text((100, 24), "mcu-docs-mcp  —  AI Agent + Live MCU Manual Viewer (ui://mcu-docs/viewer.html)", font=f_title, fill=(226, 232, 240))

        # Left Chat Pane
        d.line((550, 52, 550, H - 14), fill=(51, 65, 85), width=1)
        # User bubble
        _draw_rounded_rect(d, (32, 72, 530, 134), 10, (30, 41, 59), outline=(71, 85, 105), width=1)
        d.text((46, 80), "USER", font=f_small, fill=(96, 165, 250))
        d.text((46, 100), "TIM1 200ns dead-time @ 168MHz? Also audit motor_ctrl_v2.ioc", font=f_body, fill=(241, 245, 249))

        if stage >= 1:
            # Tool badges
            _draw_rounded_rect(d, (32, 148, 188, 174), 6, (23, 37, 84), outline=(59, 130, 246))
            d.text((42, 154), "calc_peripheral_timing", font=f_mono_sm, fill=(147, 197, 253))
            _draw_rounded_rect(d, (198, 148, 320, 174), 6, (23, 37, 84), outline=(59, 130, 246))
            d.text((208, 154), "lookup_register", font=f_mono_sm, fill=(147, 197, 253))
            _draw_rounded_rect(d, (330, 148, 444, 174), 6, (23, 37, 84), outline=(59, 130, 246))
            d.text((340, 154), "audit_project", font=f_mono_sm, fill=(147, 197, 253))

            # Assistant card
            _draw_rounded_rect(d, (32, 188, 530, 566), 10, (24, 34, 56), outline=(51, 65, 85), width=1)
            d.text((46, 198), "ASSISTANT  ·  Zero-Hallucination Grounded Reply", font=f_small, fill=(52, 211, 153))
            d.text((46, 224), "1. TIM1_BDTR @ 0x40010044 (Reset: 0x00000000)", font=f_mono, fill=(226, 232, 240))
            d.text((46, 248), "   t_DTS = 5.9524 ns -> DTG[7:0] = 0x22 (34) = 202.38 ns", font=f_mono, fill=(250, 204, 21))

            _draw_rounded_rect(d, (46, 276, 514, 326), 6, (15, 23, 42), outline=(51, 65, 85))
            d.text((58, 285), "TIM1->BDTR = (TIM1->BDTR & ~TIM_BDTR_DTG_Msk) | 0x22U;", font=f_mono_sm, fill=(125, 211, 252))
            d.text((58, 304), "Ref: [RM0090_STM32F407_Excerpt §17.4.18, P.3, L.10]", font=f_mono_sm, fill=(148, 163, 184))

            d.text((46, 342), "2. Project Audit (motor_ctrl_v2.ioc + .uvprojx):", font=f_body, fill=(241, 245, 249))
            _draw_rounded_rect(d, (46, 368, 514, 412), 6, (69, 10, 10, 190), outline=(239, 68, 68))
            d.text((56, 375), "[CRITICAL] TIM1 CH1/CH1N DeadTime=0 (shoot-through!)", font=f_small, fill=(254, 202, 202))
            d.text((56, 393), "[CRITICAL] HSE mismatch: .ioc=25MHz vs Keil HSE_VALUE=8MHz", font=f_small, fill=(254, 202, 202))

            _draw_rounded_rect(d, (46, 422, 514, 466), 6, (69, 26, 3, 190), outline=(245, 158, 11))
            d.text((56, 429), "[HIGH] CAN1 drifted 500.0 -> 285.71 kbps (APB1 42->24MHz)", font=f_small, fill=(253, 230, 138))
            d.text((56, 447), "[HIGH] Keil dropped ../App/Src/drv_gate_driver.c", font=f_small, fill=(253, 230, 138))

            _draw_rounded_rect(d, (46, 476, 514, 520), 6, (30, 41, 59), outline=(100, 116, 139))
            d.text((56, 483), "[WARN] I2C1 active -> Check Errata §2.1.13 BUSY SWRST", font=f_small, fill=(203, 213, 225))
            d.text((56, 501), "[WARN] SPI1 DMA -> Wait TXE=1 & BSY=0 before NSS high", font=f_small, fill=(203, 213, 225))

        # Right Pane: MCP App Manual Viewer
        if stage < 2:
            _draw_rounded_rect(d, (570, 72, W - 32, H - 32), 10, (15, 23, 42), outline=(51, 65, 85))
            d.text((710, 290), "MCP App Side Pane Ready...", font=f_body, fill=(100, 116, 139))
        else:
            _draw_rounded_rect(d, (568, 70, W - 28, H - 28), 10, (24, 34, 56), outline=(59, 130, 246), width=2)
            # Viewer toolbar
            _draw_rounded_rect(d, (576, 78, W - 36, 110), 6, (30, 41, 59))
            d.text((586, 86), "MCU Manual Viewer   |   RM0090_STM32F407_Excerpt   P.3 / 6", font=f_small, fill=(226, 232, 240))
            # Citation banner
            _draw_rounded_rect(d, (576, 116, W - 36, 142), 5, (113, 63, 18, 190), outline=(234, 179, 8))
            d.text((586, 122), "LOCATED  [RM0090_STM32F407_Excerpt §17.4.18, P.3, L.10]", font=f_mono_sm, fill=(254, 240, 138))

            # Paste crisp PDF page crop
            px, py = 584, 150
            canvas.paste(pdf_scaled, (px, py))

            # Draw line ruler + highlight bbox overlay
            d_over = ImageDraw.Draw(canvas, "RGBA")
            if hl_box is not None:
                hx0, hy0, hx1, hy1 = hl_box
                alpha = 95 if stage == 2 else 135
                d_over.rectangle((px + hx0, py + hy0, px + hx1, py + hy1), fill=(250, 204, 21, alpha), outline=(234, 179, 8, 255), width=2)
                d_over.text((px + 2, py + hy0 + 1), "L10", font=f_mono_sm, fill=(180, 83, 9, 255))
                if stage == 3:
                    # Also show footer "Ask AI" bar active
                    _draw_rounded_rect(d_over, (576, H - 68, W - 36, H - 36), 6, (30, 41, 59), outline=(71, 85, 105))
                    d_over.text((586, H - 59), "Selected L10: Range 0 DTG[7:5]=0xx -> DT = DTG[6:0] * t_DTS", font=f_mono_sm, fill=(226, 232, 240))
                    _draw_rounded_rect(d_over, (W - 118, H - 64, W - 44, H - 40), 5, (37, 99, 235))
                    d_over.text((W - 104, H - 58), "Ask AI", font=f_small, fill=(255, 255, 255))

        frames.append(canvas.convert("P", palette=Image.Palette.ADAPTIVE, colors=256))

    frames[0].save(
        str(out_path),
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )


def build_pr_diff_svg(out_path: Path) -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="880" height="410" viewBox="0 0 880 410">
  <rect width="880" height="410" rx="12" fill="#0d1117" stroke="#30363d" stroke-width="1.5"/>
  <!-- Header -->
  <rect x="1" y="1" width="878" height="44" rx="11" fill="#161b22"/>
  <line x1="1" y1="45" x2="879" y2="45" stroke="#30363d" stroke-width="1"/>
  <circle cx="24" cy="23" r="10" fill="#238636"/>
  <text x="44" y="28" font-family="Segoe UI, system-ui, sans-serif" font-size="13" font-weight="600" fill="#e6edf3">github-actions[bot]</text>
  <text x="180" y="28" font-family="Segoe UI, system-ui, sans-serif" font-size="12" fill="#8b949e">commented on Pull Request · mcu-docs diff</text>

  <!-- Title -->
  <text x="24" y="76" font-family="Segoe UI, system-ui, sans-serif" font-size="16" font-weight="700" fill="#e6edf3">MCU Configuration Semantic Diff</text>

  <!-- Warning Cards -->
  <rect x="24" y="92" width="832" height="32" rx="6" fill="#3b1219" stroke="#f85149" stroke-width="1"/>
  <text x="36" y="113" font-family="Consolas, monospace" font-size="12" fill="#ffa198">[CRITICAL] CAN_BITRATE_DRIFT: APB1 shifted 42 MHz -&gt; 24 MHz; CAN1 drifted 500.0 -&gt; 285.714 kbps</text>

  <rect x="24" y="132" width="832" height="32" rx="6" fill="#3b1219" stroke="#f85149" stroke-width="1"/>
  <text x="36" y="153" font-family="Consolas, monospace" font-size="12" fill="#ffa198">[CRITICAL] COMPLEMENTARY_SHOOT_THROUGH: TIM1 CH1/CH1N active with DeadTime=0 (set DTG=0x22)</text>

  <rect x="24" y="172" width="832" height="32" rx="6" fill="#3b1219" stroke="#f85149" stroke-width="1"/>
  <text x="36" y="193" font-family="Consolas, monospace" font-size="12" fill="#ffa198">[CRITICAL] HSE_VALUE_MISMATCH: .ioc HSE_VALUE=25000000 Hz vs Keil HSE_VALUE=8000000U</text>

  <rect x="24" y="212" width="832" height="32" rx="6" fill="#342209" stroke="#d29922" stroke-width="1"/>
  <text x="36" y="233" font-family="Consolas, monospace" font-size="12" fill="#f2cc60">[HIGH] KEIL_REMOVED_FILES: Target 'motor_ctrl' dropped ../App/Src/drv_gate_driver.c</text>

  <!-- Pinout Diff Table -->
  <text x="24" y="272" font-family="Segoe UI, system-ui, sans-serif" font-size="14" font-weight="600" fill="#e6edf3">Pinout Changes</text>
  <rect x="24" y="284" width="832" height="104" rx="6" fill="#161b22" stroke="#30363d"/>
  <line x1="24" y1="312" x2="856" y2="312" stroke="#30363d"/>
  <line x1="24" y1="338" x2="856" y2="338" stroke="#21262d"/>
  <line x1="24" y1="364" x2="856" y2="364" stroke="#21262d"/>

  <text x="40" y="303" font-family="Segoe UI, sans-serif" font-size="12" font-weight="600" fill="#8b949e">Pin</text>
  <text x="160" y="303" font-family="Segoe UI, sans-serif" font-size="12" font-weight="600" fill="#8b949e">Before</text>
  <text x="380" y="303" font-family="Segoe UI, sans-serif" font-size="12" font-weight="600" fill="#8b949e">After</text>
  <text x="610" y="303" font-family="Segoe UI, sans-serif" font-size="12" font-weight="600" fill="#8b949e">Label</text>

  <text x="40" y="330" font-family="Consolas, monospace" font-size="12" fill="#79c0ff">PA9</text>
  <text x="160" y="330" font-family="Consolas, monospace" font-size="12" fill="#ffa198">USART1_TX</text>
  <text x="380" y="330" font-family="Consolas, monospace" font-size="12" fill="#7ee787">GPIO_Output</text>
  <text x="610" y="330" font-family="Consolas, monospace" font-size="12" fill="#e6edf3">DBG_TX -&gt; STATUS_LED</text>

  <text x="40" y="356" font-family="Consolas, monospace" font-size="12" fill="#79c0ff">PB6</text>
  <text x="160" y="356" font-family="Consolas, monospace" font-size="12" fill="#8b949e">(unassigned)</text>
  <text x="380" y="356" font-family="Consolas, monospace" font-size="12" fill="#7ee787">I2C1_SCL</text>
  <text x="610" y="356" font-family="Consolas, monospace" font-size="12" fill="#8b949e">- -&gt; -</text>

  <text x="40" y="381" font-family="Consolas, monospace" font-size="12" fill="#79c0ff">PB7</text>
  <text x="160" y="381" font-family="Consolas, monospace" font-size="12" fill="#8b949e">(unassigned)</text>
  <text x="380" y="381" font-family="Consolas, monospace" font-size="12" fill="#7ee787">I2C1_SDA</text>
  <text x="610" y="381" font-family="Consolas, monospace" font-size="12" fill="#8b949e">- -&gt; -</text>
</svg>
"""
    out_path.write_text(svg, encoding="utf-8")


def build_hero_gif_zh(out_path: Path) -> None:
    """Generate all-Chinese hero-demo-zh.gif showcasing Chinese RM0090 page highlight & audit."""
    W, H = 1120, 600
    ui_fonts = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    mono_fonts = [
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]

    f_title = _load_font(ui_fonts, 15)
    f_body = _load_font(ui_fonts, 14)
    f_small = _load_font(ui_fonts, 12)
    f_mono = _load_font(mono_fonts, 13)
    f_mono_sm = _load_font(mono_fonts, 11)

    pdf_page_img, hl_norm = _render_rm0090_page3(DEMO_ZH_PDF, keyword="区间 0:")
    crop_h = int(pdf_page_img.height * 0.60)
    pdf_crop = pdf_page_img.crop((18, 28, pdf_page_img.width - 18, crop_h))
    viewer_w = 504
    scale = viewer_w / pdf_crop.width
    viewer_h = int(pdf_crop.height * scale)
    pdf_scaled = pdf_crop.resize((viewer_w, viewer_h), Image.Resampling.LANCZOS)

    hl_box = None
    if hl_norm is not None:
        nx0, ny0, nx1, ny1 = hl_norm
        orig_x0 = nx0 * pdf_page_img.width - 18
        orig_y0 = ny0 * pdf_page_img.height - 28
        orig_x1 = nx1 * pdf_page_img.width - 18
        orig_y1 = ny1 * pdf_page_img.height - 28
        hl_box = (
            int(orig_x0 * scale) - 6,
            int(orig_y0 * scale) - 3,
            int(orig_x1 * scale) + 12,
            int(orig_y1 * scale) + 4,
        )

    frames: list[Image.Image] = []
    durations = [1100, 1300, 1700, 1800]

    for stage in range(4):
        canvas = Image.new("RGB", (W, H), (15, 23, 42))
        d = ImageDraw.Draw(canvas, "RGBA")

        _draw_rounded_rect(d, (14, 14, W - 14, H - 14), 14, (19, 27, 46), outline=(51, 65, 85), width=2)
        d.line((14, 52, W - 14, 52), fill=(51, 65, 85), width=1)
        for idx, col in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
            d.ellipse((32 + idx * 18, 28, 43 + idx * 18, 39), fill=col)
        d.text((100, 24), "mcu-docs-mcp 中文版 — Agent 对话 + 原版芯片手册行级高亮阅读器", font=f_title, fill=(226, 232, 240))

        d.line((550, 52, 550, H - 14), fill=(51, 65, 85), width=1)
        _draw_rounded_rect(d, (32, 72, 530, 134), 10, (30, 41, 59), outline=(71, 85, 105), width=1)
        d.text((46, 80), "用户提问", font=f_small, fill=(96, 165, 250))
        d.text((46, 100), "TIM1 互补输出 200ns 死区怎么配寄存器？顺便审下工程配置", font=f_body, fill=(241, 245, 249))

        if stage >= 1:
            _draw_rounded_rect(d, (32, 148, 188, 174), 6, (23, 37, 84), outline=(59, 130, 246))
            d.text((42, 154), "calc_peripheral_timing", font=f_mono_sm, fill=(147, 197, 253))
            _draw_rounded_rect(d, (198, 148, 320, 174), 6, (23, 37, 84), outline=(59, 130, 246))
            d.text((208, 154), "lookup_register", font=f_mono_sm, fill=(147, 197, 253))
            _draw_rounded_rect(d, (330, 148, 444, 174), 6, (23, 37, 84), outline=(59, 130, 246))
            d.text((340, 154), "audit_project", font=f_mono_sm, fill=(147, 197, 253))

            _draw_rounded_rect(d, (32, 188, 530, 566), 10, (24, 34, 56), outline=(51, 65, 85), width=1)
            d.text((46, 198), "AI 助手  ·  零幻觉硬件级精确回复", font=f_small, fill=(52, 211, 153))
            d.text((46, 224), "1. TIM1_BDTR @ 0x40010044（复位值 0x00000000）", font=f_body, fill=(226, 232, 240))
            d.text((46, 248), "   t_DTS = 5.9524 ns -> DTG[7:0] = 0x22 (34) = 202.38 ns", font=f_mono, fill=(250, 204, 21))

            _draw_rounded_rect(d, (46, 276, 514, 326), 6, (15, 23, 42), outline=(51, 65, 85))
            d.text((58, 285), "TIM1->BDTR = (TIM1->BDTR & ~TIM_BDTR_DTG_Msk) | 0x22U;", font=f_mono_sm, fill=(125, 211, 252))
            d.text((58, 304), "引用: [RM0090_STM32F407_ZH_Excerpt §17.4.18, P.3, L.10]", font=f_mono_sm, fill=(148, 163, 184))

            d.text((46, 342), "2. 工程硬件审计 (motor_ctrl_v2.ioc + .uvprojx):", font=f_body, fill=(241, 245, 249))
            _draw_rounded_rect(d, (46, 368, 514, 412), 6, (69, 10, 10, 190), outline=(239, 68, 68))
            d.text((56, 374), "[严重] TIM1 启用了互补 PWM 但 DeadTime=0（存在炸管风险！）", font=f_small, fill=(254, 202, 202))
            d.text((56, 393), "[严重] 晶振宏定义冲突：.ioc=25MHz vs Keil HSE_VALUE=8MHz", font=f_small, fill=(254, 202, 202))

            _draw_rounded_rect(d, (46, 422, 514, 466), 6, (69, 26, 3, 190), outline=(245, 158, 11))
            d.text((56, 428), "[高危] APB1 降频导致 CAN1 波特率从 500 漂移至 285.71 kbps", font=f_small, fill=(253, 230, 138))
            d.text((56, 447), "[高危] Keil 工程丢失源文件: ../App/Src/drv_gate_driver.c", font=f_small, fill=(253, 230, 138))

            _draw_rounded_rect(d, (46, 476, 514, 520), 6, (30, 41, 59), outline=(100, 116, 139))
            d.text((56, 482), "[警告] 启用了 I2C1：请核查勘误表 §2.1.13 BUSY 锁死规避", font=f_small, fill=(203, 213, 225))
            d.text((56, 501), "[警告] SPI1 DMA：务必等待 TXE=1 且 BSY=0 后再拉高片选 NSS", font=f_small, fill=(203, 213, 225))

        if stage < 2:
            _draw_rounded_rect(d, (570, 72, W - 32, H - 32), 10, (15, 23, 42), outline=(51, 65, 85))
            d.text((715, 290), "正在打开中文手册高亮阅读器...", font=f_body, fill=(100, 116, 139))
        else:
            _draw_rounded_rect(d, (568, 70, W - 28, H - 28), 10, (24, 34, 56), outline=(59, 130, 246), width=2)
            _draw_rounded_rect(d, (576, 78, W - 36, 110), 6, (30, 41, 59))
            d.text((586, 86), "目录 | RM0090 中文节选   第 3/4 页   |  行号  |  中/EN", font=f_small, fill=(226, 232, 240))
            _draw_rounded_rect(d, (576, 116, W - 36, 142), 5, (113, 63, 18, 190), outline=(234, 179, 8))
            d.text((586, 122), "已定位  [RM0090_STM32F407_ZH_Excerpt §17.4.18, P.3, L.10]", font=f_mono_sm, fill=(254, 240, 138))

            px, py = 584, 150
            canvas.paste(pdf_scaled, (px, py))

            d_over = ImageDraw.Draw(canvas, "RGBA")
            if hl_box is not None:
                hx0, hy0, hx1, hy1 = hl_box
                alpha = 95 if stage == 2 else 135
                d_over.rectangle((px + hx0, py + hy0, px + hx1, py + hy1), fill=(250, 204, 21, alpha), outline=(234, 179, 8, 255), width=2)
                d_over.text((px + 2, py + hy0 + 1), "L10", font=f_mono_sm, fill=(180, 83, 9, 255))
                if stage == 3:
                    _draw_rounded_rect(d_over, (576, H - 68, W - 36, H - 36), 6, (30, 41, 59), outline=(71, 85, 105))
                    d_over.text((586, H - 59), "已选 L10: 区间 0 DTG[7:5]=0xx -> DT = DTG[6:0] * t_DTS", font=f_small, fill=(226, 232, 240))
                    _draw_rounded_rect(d_over, (W - 118, H - 64, W - 44, H - 40), 5, (37, 99, 235))
                    d_over.text((W - 101, H - 59), "问 AI", font=f_small, fill=(255, 255, 255))

        frames.append(canvas.convert("P", palette=Image.Palette.ADAPTIVE, colors=256))

    frames[0].save(
        str(out_path),
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )


def build_pr_diff_svg_zh(out_path: Path) -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="880" height="410" viewBox="0 0 880 410">
  <rect width="880" height="410" rx="12" fill="#0d1117" stroke="#30363d" stroke-width="1.5"/>
  <rect x="1" y="1" width="878" height="44" rx="11" fill="#161b22"/>
  <line x1="1" y1="45" x2="879" y2="45" stroke="#30363d" stroke-width="1"/>
  <circle cx="24" cy="23" r="10" fill="#238636"/>
  <text x="44" y="28" font-family="Microsoft YaHei, Segoe UI, sans-serif" font-size="13" font-weight="600" fill="#e6edf3">github-actions[bot]</text>
  <text x="180" y="28" font-family="Microsoft YaHei, Segoe UI, sans-serif" font-size="12" fill="#8b949e">评论于 Pull Request · mcu-docs-zh diff</text>

  <text x="24" y="76" font-family="Microsoft YaHei, Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#e6edf3">MCU 硬件配置语义对比报告</text>

  <rect x="24" y="92" width="832" height="32" rx="6" fill="#3b1219" stroke="#f85149" stroke-width="1"/>
  <text x="36" y="113" font-family="Microsoft YaHei, Consolas, monospace" font-size="12" fill="#ffa198">[CRITICAL] CAN_BITRATE_DRIFT：APB1 从 42 MHz 变为 24 MHz，CAN1 波特率已漂移至 285.714 kbps</text>

  <rect x="24" y="132" width="832" height="32" rx="6" fill="#3b1219" stroke="#f85149" stroke-width="1"/>
  <text x="36" y="153" font-family="Microsoft YaHei, Consolas, monospace" font-size="12" fill="#ffa198">[CRITICAL] COMPLEMENTARY_SHOOT_THROUGH：TIM1 启用互补输出但 DeadTime=0（请配置 DTG=0x22）</text>

  <rect x="24" y="172" width="832" height="32" rx="6" fill="#3b1219" stroke="#f85149" stroke-width="1"/>
  <text x="36" y="193" font-family="Microsoft YaHei, Consolas, monospace" font-size="12" fill="#ffa198">[CRITICAL] HSE_VALUE_MISMATCH：.ioc 中晶振为 25000000 Hz，Keil 宏仍为 HSE_VALUE=8000000U</text>

  <rect x="24" y="212" width="832" height="32" rx="6" fill="#342209" stroke="#d29922" stroke-width="1"/>
  <text x="36" y="233" font-family="Microsoft YaHei, Consolas, monospace" font-size="12" fill="#f2cc60">[HIGH] KEIL_REMOVED_FILES：Keil 目标 'motor_ctrl' 丢失源文件 ../App/Src/drv_gate_driver.c</text>

  <text x="24" y="272" font-family="Microsoft YaHei, Segoe UI, sans-serif" font-size="14" font-weight="600" fill="#e6edf3">引脚分配变更</text>
  <rect x="24" y="284" width="832" height="104" rx="6" fill="#161b22" stroke="#30363d"/>
  <line x1="24" y1="312" x2="856" y2="312" stroke="#30363d"/>
  <line x1="24" y1="338" x2="856" y2="338" stroke="#21262d"/>
  <line x1="24" y1="364" x2="856" y2="364" stroke="#21262d"/>

  <text x="40" y="303" font-family="Microsoft YaHei, sans-serif" font-size="12" font-weight="600" fill="#8b949e">引脚</text>
  <text x="160" y="303" font-family="Microsoft YaHei, sans-serif" font-size="12" font-weight="600" fill="#8b949e">变更前</text>
  <text x="380" y="303" font-family="Microsoft YaHei, sans-serif" font-size="12" font-weight="600" fill="#8b949e">变更后</text>
  <text x="610" y="303" font-family="Microsoft YaHei, sans-serif" font-size="12" font-weight="600" fill="#8b949e">标签 (前 -&gt; 后)</text>

  <text x="40" y="330" font-family="Consolas, monospace" font-size="12" fill="#79c0ff">PA9</text>
  <text x="160" y="330" font-family="Consolas, monospace" font-size="12" fill="#ffa198">USART1_TX</text>
  <text x="380" y="330" font-family="Consolas, monospace" font-size="12" fill="#7ee787">GPIO_Output</text>
  <text x="610" y="330" font-family="Consolas, monospace" font-size="12" fill="#e6edf3">DBG_TX -&gt; STATUS_LED</text>

  <text x="40" y="356" font-family="Consolas, monospace" font-size="12" fill="#79c0ff">PB6</text>
  <text x="160" y="356" font-family="Consolas, monospace" font-size="12" fill="#8b949e">(unassigned)</text>
  <text x="380" y="356" font-family="Consolas, monospace" font-size="12" fill="#7ee787">I2C1_SCL</text>
  <text x="610" y="356" font-family="Consolas, monospace" font-size="12" fill="#8b949e">- -&gt; -</text>

  <text x="40" y="381" font-family="Consolas, monospace" font-size="12" fill="#79c0ff">PB7</text>
  <text x="160" y="381" font-family="Consolas, monospace" font-size="12" fill="#8b949e">(unassigned)</text>
  <text x="380" y="381" font-family="Consolas, monospace" font-size="12" fill="#7ee787">I2C1_SDA</text>
  <text x="610" y="381" font-family="Consolas, monospace" font-size="12" fill="#8b949e">- -&gt; -</text>
</svg>
"""
    out_path.write_text(svg, encoding="utf-8")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    build_hero_gif(OUT_DIR / "hero-demo.gif")
    build_hero_gif_zh(OUT_DIR / "hero-demo-zh.gif")
    build_pr_diff_svg(OUT_DIR / "pr-diff-preview.svg")
    build_pr_diff_svg_zh(OUT_DIR / "pr-diff-preview-zh.svg")
    print(f"Generated README assets in {OUT_DIR}")


if __name__ == "__main__":
    main()
