"""Generate docs/assets/hero-demo.gif, hero-demo-zh.gif (~27s 4-scene showcase) and PR diff SVGs."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "assets"
DEMO_PDF = ROOT / "examples" / "stm32f407_motor_drive" / "docs" / "RM0090_STM32F407_Excerpt.pdf"
DEMO_ZH_PDF = ROOT / "examples" / "stm32f407_motor_drive" / "docs" / "RM0090_STM32F407_ZH_Excerpt.pdf"
ERRATA_PDF = ROOT / "examples" / "stm32f407_motor_drive" / "docs" / "ES0182_STM32F407_Errata.pdf"

W, H = 1200, 640

# Theme palette (aligned with rebuilt ui/src/styles.css dark theme)
C_OUTER = (9, 11, 14)
C_WIN = (13, 15, 18)
C_BAR = (21, 24, 30)
C_CARD = (24, 28, 36)
C_CARD2 = (30, 35, 45)
C_BORDER = (46, 54, 68)
C_TEXT = (241, 245, 249)
C_MUTED = (148, 163, 184)
C_DIM = (100, 116, 139)
C_BLUE = (96, 165, 250)
C_BLUE_BG = (23, 37, 84)
C_BLUE_BR = (59, 130, 246)
C_GREEN = (52, 211, 153)
C_YELLOW = (250, 204, 21)
C_YELLOW_BG = (113, 63, 18, 185)
C_RED = (248, 113, 113)
C_RED_BG = (84, 20, 26, 210)
C_AMBER = (251, 191, 36)
C_AMBER_BG = (78, 42, 12, 210)


def _ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        p = Path(path)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_pdf_page(
    pdf_path: Path,
    page_idx: int,
    keywords: list[str],
    dpi: int = 150,
    crop_ratio: float = 0.62,
) -> tuple[Image.Image, tuple[float, float, float, float] | None]:
    doc = pymupdf.open(str(pdf_path))
    try:
        page = doc[min(page_idx, len(doc) - 1)]
        pw, ph = float(page.rect.width), float(page.rect.height)
        hl_norm = None
        for blk in page.get_text("dict", sort=True).get("blocks", []):
            if blk.get("type") != 0:
                continue
            for row in blk.get("lines", []):
                txt = "".join(sp.get("text", "") for sp in row.get("spans", []))
                if all(k in txt for k in keywords):
                    x0, y0, x1, y1 = row["bbox"]
                    hl_norm = (x0 / pw, y0 / ph, x1 / pw, y1 / ph)
                    break
            if hl_norm is not None:
                break
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        crop_x = 18
        crop_y = 24
        crop_h = int(img.height * crop_ratio)
        cropped = img.crop((crop_x, crop_y, img.width - crop_x, crop_h))
        rel_hl = None
        if hl_norm is not None:
            nx0, ny0, nx1, ny1 = hl_norm
            cw, ch = cropped.width, cropped.height
            rel_hl = (
                (nx0 * img.width - crop_x) / cw,
                (ny0 * img.height - crop_y) / ch,
                (nx1 * img.width - crop_x) / cw,
                (ny1 * img.height - crop_y) / ch,
            )
        return cropped, rel_hl
    finally:
        doc.close()


def _rrect(draw: ImageDraw.ImageDraw, xy: tuple[int, int, int, int], r: int, fill, outline=None, width: int = 1) -> None:
    draw.rounded_rectangle(xy, radius=r, fill=fill, outline=outline, width=width)


def _paste_zoomed_pdf(
    canvas: Image.Image,
    pdf_img: Image.Image,
    rel_hl: tuple[float, float, float, float] | None,
    box: tuple[int, int, int, int],
    zoom: float = 1.0,
    hl_alpha: int = 115,
    show_sel_next: bool = False,
    line_label: str = "L10",
) -> None:
    bx0, by0, bx1, by1 = box
    bw, bh = bx1 - bx0, by1 - by0
    base_scale = bw / pdf_img.width
    eff_w = int(pdf_img.width * base_scale * zoom)
    eff_h = int(pdf_img.height * base_scale * zoom)
    scaled = pdf_img.resize((eff_w, eff_h), Image.Resampling.LANCZOS)

    # Anchor zoom gently around highlight box if present
    off_x = max(0, (eff_w - bw) // 2)
    off_y = 0
    if rel_hl is not None and zoom > 1.01:
        hl_cx = ((rel_hl[0] + rel_hl[2]) * 0.5) * eff_w
        hl_cy = ((rel_hl[1] + rel_hl[3]) * 0.5) * eff_h
        off_x = int(max(0, min(eff_w - bw, hl_cx - bw * 0.48)))
        off_y = int(max(0, min(max(0, eff_h - bh), hl_cy - bh * 0.42)))

    view = Image.new("RGB", (bw, bh), (255, 255, 255))
    crop_w = min(bw, eff_w - off_x)
    crop_h = min(bh, eff_h - off_y)
    if crop_w > 0 and crop_h > 0:
        view.paste(scaled.crop((off_x, off_y, off_x + crop_w, off_y + crop_h)), (0, 0))

    d_v = ImageDraw.Draw(view, "RGBA")
    if rel_hl is not None:
        hx0 = int(rel_hl[0] * eff_w - off_x) - 6
        hy0 = int(rel_hl[1] * eff_h - off_y) - 3
        hx1 = int(rel_hl[2] * eff_w - off_x) + 12
        hy1 = int(rel_hl[3] * eff_h - off_y) + 4
        if hy1 > 0 and hy0 < bh:
            d_v.rounded_rectangle((hx0, hy0, hx1, hy1), radius=3, fill=(250, 204, 21, hl_alpha), outline=(234, 179, 8, 255), width=2)
            # Line ruler badge
            d_v.text((6, max(2, hy0 + 1)), line_label, fill=(180, 83, 9, 255))
        if show_sel_next:
            lh = max(16, hy1 - hy0)
            sy0 = hy1 + 4
            sy1 = sy0 + lh
            if sy1 < bh:
                d_v.rounded_rectangle((hx0, sy0, hx1, sy1), radius=3, fill=(59, 130, 246, 72), outline=(37, 99, 235, 255), width=2)

    canvas.paste(view, (bx0, by0))


def _make_base_frame(
    fonts: dict,
    lang: str,
    scene_idx: int,
    progress: float,
) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    canvas = Image.new("RGB", (W, H), C_OUTER)
    d = ImageDraw.Draw(canvas, "RGBA")

    # Main IDE window
    _rrect(d, (12, 12, W - 12, H - 12), 14, C_WIN, outline=C_BORDER, width=2)
    _rrect(d, (14, 14, W - 14, 54), 12, C_BAR)
    d.rectangle((14, 42, W - 14, 54), fill=C_BAR)
    d.line((14, 54, W - 14, 54), fill=C_BORDER, width=1)

    # Traffic lights
    for i, col in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
        d.ellipse((28 + i * 18, 28, 39 + i * 18, 39), fill=col)

    title = (
        "mcu-docs-mcp  ·  原厂手册高亮阅读器 + 硬件审计引擎"
        if lang == "zh"
        else "mcu-docs-mcp  ·  Line-Level Manual Viewer + Hardware Auditor"
    )
    d.text((92, 24), title, font=fonts["title"], fill=C_TEXT)

    # Scene tabs in top-right header
    labels = (
        ["01 死区+手册", "02 工程审计", "03 全景分析", "04 死机诊断"]
        if lang == "zh"
        else ["01 Timing+PDF", "02 Audit+Errata", "03 Panoramic", "04 HardFault"]
    )
    pill_w = 110 if lang == "zh" else 114
    start_x = W - 26 - len(labels) * (pill_w + 6)
    for i, lbl in enumerate(labels):
        px0 = start_x + i * (pill_w + 6)
        px1 = px0 + pill_w
        active = i == scene_idx
        fill = C_BLUE_BG if active else C_CARD
        out = C_BLUE_BR if active else C_BORDER
        fg = C_BLUE if active else C_MUTED
        _rrect(d, (px0, 21, px1, 45), 6, fill, outline=out, width=1)
        d.text((px0 + 10, 26), lbl, font=fonts["xs"], fill=fg)

    # Global progress bar right under top bar
    bar_w = int((W - 28) * max(0.0, min(1.0, progress)))
    if bar_w > 0:
        d.rectangle((14, 54, 14 + bar_w, 57), fill=C_BLUE_BR)

    # Center split divider
    d.line((572, 57, 572, H - 14), fill=C_BORDER, width=1)
    return canvas, d


def _draw_chat_prompt(d: ImageDraw.ImageDraw, fonts: dict, lang: str, text: str, cursor: bool = False) -> None:
    _rrect(d, (28, 72, 554, 134), 10, C_CARD, outline=C_BORDER, width=1)
    d.text((42, 80), "用户提问" if lang == "zh" else "USER", font=fonts["xs"], fill=C_BLUE)
    shown = text + ("▌" if cursor else "")
    d.text((42, 102), shown, font=fonts["body"], fill=C_TEXT)


def _draw_tool_pills(d: ImageDraw.ImageDraw, fonts: dict, tools: list[str], active_count: int) -> None:
    x = 28
    for i, name in enumerate(tools[:active_count]):
        w = max(112, len(name) * 7 + 26)
        _rrect(d, (x, 146, x + w, 172), 6, C_BLUE_BG, outline=C_BLUE_BR, width=1)
        d.text((x + 10, 152), name, font=fonts["mono_sm"], fill=(147, 197, 253))
        x += w + 8


def _draw_viewer_chrome(
    canvas: Image.Image,
    d: ImageDraw.ImageDraw,
    fonts: dict,
    lang: str,
    doc_label: str,
    page_num: int,
    page_total: int,
    banner_title: str,
    banner_sub: str,
    critical: bool,
    zoom_pct: int,
    footer_cite: str,
    toc_open: bool = False,
    toc_filter: str = "",
    toc_items: list[tuple[str, int, bool]] | None = None,
    pdf_img: Image.Image | None = None,
    rel_hl: tuple[float, float, float, float] | None = None,
    hl_alpha: int = 115,
    show_sel_next: bool = False,
    line_label: str = "L10",
    ask_highlight: bool = False,
) -> None:
    vx0, vy0, vx1, vy1 = 588, 70, W - 26, H - 26
    _rrect(d, (vx0, vy0, vx1, vy1), 10, C_CARD, outline=C_BLUE_BR if not critical else C_RED, width=2)

    # Toolbar (rebuilt layout with direct page-jump input)
    _rrect(d, (vx0 + 6, vy0 + 6, vx1 - 6, vy0 + 40), 6, C_BAR)
    toc_bg = C_BLUE_BG if toc_open else C_CARD2
    _rrect(d, (vx0 + 12, vy0 + 11, vx0 + 60, vy0 + 35), 5, toc_bg, outline=C_BLUE_BR if toc_open else C_BORDER)
    d.text((vx0 + 21, vy0 + 16), "目录" if lang == "zh" else "TOC", font=fonts["xs"], fill=C_BLUE if toc_open else C_TEXT)

    _rrect(d, (vx0 + 66, vy0 + 11, vx0 + 286, vy0 + 35), 5, C_WIN, outline=C_BORDER)
    d.text((vx0 + 74, vy0 + 16), doc_label, font=fonts["xs"], fill=C_TEXT)

    # Direct page-jump numeric input
    _rrect(d, (vx0 + 294, vy0 + 11, vx0 + 318, vy0 + 35), 5, C_CARD2, outline=C_BORDER)
    d.text((vx0 + 303, vy0 + 14), "<", font=fonts["xs"], fill=C_MUTED)
    _rrect(d, (vx0 + 322, vy0 + 11, vx0 + 362, vy0 + 35), 5, C_WIN, outline=C_BLUE_BR)
    d.text((vx0 + 336, vy0 + 16), str(page_num), font=fonts["mono_sm"], fill=C_TEXT)
    d.text((vx0 + 367, vy0 + 16), f"/ {page_total}", font=fonts["xs"], fill=C_MUTED)
    _rrect(d, (vx0 + 400, vy0 + 11, vx0 + 424, vy0 + 35), 5, C_CARD2, outline=C_BORDER)
    d.text((vx0 + 409, vy0 + 14), ">", font=fonts["xs"], fill=C_MUTED)

    _rrect(d, (vx0 + 432, vy0 + 11, vx0 + 478, vy0 + 35), 5, C_BLUE_BG, outline=C_BLUE_BR)
    d.text((vx0 + 441, vy0 + 16), "行号" if lang == "zh" else "L#", font=fonts["xs"], fill=C_BLUE)
    _rrect(d, (vx0 + 484, vy0 + 11, vx0 + 534, vy0 + 35), 5, C_CARD2, outline=C_BORDER)
    d.text((vx0 + 494, vy0 + 16), "框选" if lang == "zh" else "Box", font=fonts["xs"], fill=C_MUTED)
    _rrect(d, (vx0 + 540, vy0 + 11, vx1 - 12, vy0 + 35), 5, C_CARD2, outline=C_BORDER)
    d.text((vx0 + 547, vy0 + 16), "中/EN", font=fonts["xs"], fill=C_MUTED)

    # Citation / severity banner
    ban_fill = C_RED_BG if critical else C_YELLOW_BG
    ban_out = C_RED if critical else (234, 179, 8)
    ban_fg = (254, 202, 202) if critical else (254, 240, 138)
    _rrect(d, (vx0 + 6, vy0 + 44, vx1 - 6, vy0 + 70), 5, ban_fill, outline=ban_out)
    d.text((vx0 + 14, vy0 + 50), banner_title, font=fonts["mono_sm"], fill=ban_fg)
    if banner_sub:
        d.text((vx0 + 335, vy0 + 50), banner_sub[:34], font=fonts["xs"], fill=C_MUTED)

    # Viewport area
    vp_x0, vp_y0, vp_x1, vp_y1 = vx0 + 10, vy0 + 76, vx1 - 10, vy1 - 46
    d.rectangle((vp_x0, vp_y0, vp_x1, vp_y1), fill=(28, 33, 42))

    if pdf_img is not None:
        pdf_box = (vp_x0 + 8, vp_y0 + 6, vp_x1 - 8, vp_y1 - 6)
        _paste_zoomed_pdf(
            canvas,
            pdf_img,
            rel_hl,
            pdf_box,
            zoom=zoom_pct / 100.0,
            hl_alpha=hl_alpha,
            show_sel_next=show_sel_next,
            line_label=line_label,
        )

    d2 = ImageDraw.Draw(canvas, "RGBA")

    # Bottom-left floating .zoom-fab pill
    zx0, zy0, zx1, zy1 = vp_x0 + 12, vp_y1 - 36, vp_x0 + 166, vp_y1 - 8
    _rrect(d2, (zx0, zy0, zx1, zy1), 7, (21, 24, 30, 235), outline=C_BORDER)
    d2.text((zx0 + 10, zy0 + 6), f"-   {zoom_pct}%   +   " + ("适应" if lang == "zh" else "Fit"), font=fonts["xs"], fill=C_TEXT)

    # Optional right-side overlay TOC drawer with filter box
    if toc_open:
        tx0 = vp_x1 - 196
        _rrect(d2, (tx0, vp_y0, vp_x1, vp_y1), 0, (21, 24, 30, 246), outline=C_BORDER)
        d2.text((tx0 + 10, vp_y0 + 8), "章节目录" if lang == "zh" else "CHAPTERS", font=fonts["xs"], fill=C_MUTED)
        _rrect(d2, (tx0 + 10, vp_y0 + 28, vp_x1 - 10, vp_y0 + 52), 5, C_WIN, outline=C_BLUE_BR)
        d2.text((tx0 + 17, vp_y0 + 34), toc_filter or ("筛选章节..." if lang == "zh" else "Filter..."), font=fonts["xs"], fill=C_TEXT if toc_filter else C_DIM)
        y = vp_y0 + 62
        for title_txt, pg, is_act in (toc_items or []):
            if is_act:
                _rrect(d2, (tx0 + 8, y, vp_x1 - 8, y + 26), 5, C_BLUE_BG, outline=C_BLUE_BR)
            d2.text((tx0 + 14, y + 6), title_txt[:20], font=fonts["xs"], fill=C_BLUE if is_act else C_TEXT)
            d2.text((vp_x1 - 34, y + 6), f"P.{pg}", font=fonts["xs"], fill=C_BLUE if is_act else C_MUTED)
            y += 30

    # Footer bar (Copy / Attach / Ask AI)
    _rrect(d2, (vx0 + 6, vy1 - 40, vx1 - 6, vy1 - 6), 6, C_BAR, outline=C_BORDER)
    d2.text((vx0 + 14, vy1 - 30), footer_cite[:46], font=fonts["mono_sm"], fill=C_TEXT)
    _rrect(d2, (vx1 - 198, vy1 - 35, vx1 - 142, vy1 - 11), 5, C_CARD2, outline=C_BORDER)
    d2.text((vx1 - 186, vy1 - 29), "复制" if lang == "zh" else "Copy", font=fonts["xs"], fill=C_TEXT)
    _rrect(d2, (vx1 - 136, vy1 - 35, vx1 - 76, vy1 - 11), 5, C_CARD2, outline=C_BORDER)
    d2.text((vx1 - 124, vy1 - 29), "附加" if lang == "zh" else "Attach", font=fonts["xs"], fill=C_TEXT)
    ask_bg = (37, 99, 235) if ask_highlight else C_TEXT
    ask_fg = (255, 255, 255) if ask_highlight else C_WIN
    _rrect(d2, (vx1 - 70, vy1 - 35, vx1 - 12, vy1 - 11), 5, ask_bg)
    d2.text((vx1 - 58, vy1 - 29), "问 AI" if lang == "zh" else "Ask AI", font=fonts["xs"], fill=ask_fg)


def build_hero_gif(out_path: Path, lang: str = "en") -> tuple[int, float]:
    zh = lang == "zh"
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
    fonts = {
        "title": _load_font(ui_fonts, 15),
        "body": _load_font(ui_fonts, 14),
        "small": _load_font(ui_fonts, 12),
        "xs": _load_font(ui_fonts, 11),
        "mono": _load_font(mono_fonts, 13),
        "mono_sm": _load_font(mono_fonts, 11),
    }

    rm_pdf = DEMO_ZH_PDF if zh else DEMO_PDF
    rm_kw = ["区间 0:", "DTG"] if zh else ["Range 0:", "DTG"]
    rm_img, rm_hl = _render_pdf_page(rm_pdf, 2, rm_kw, dpi=150, crop_ratio=0.60)
    err_img, err_hl = _render_pdf_page(ERRATA_PDF, 0, ["2.1.13", "BUSY"], dpi=150, crop_ratio=0.58)

    frames: list[Image.Image] = []
    durations: list[int] = []

    def push(img: Image.Image, ms: int) -> None:
        frames.append(img.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE))
        durations.append(ms)

    total_est = 27.0
    elapsed = 0.0

    # =========================================================================
    # SCENE 1 (~7.5s): Dead-time math + RM0090 highlight + smooth zoom 100->130%
    # =========================================================================
    prompt1 = (
        "TIM1 168MHz 要 200ns 死区，BDTR 写多少？并翻 RM0090 核对"
        if zh
        else "TIM1 200ns dead-time @ 168MHz? Open RM0090 to verify."
    )
    # Typing frames (8 steps)
    for step in range(1, 9):
        cut = int(len(prompt1) * (step / 8))
        c, d = _make_base_frame(fonts, lang, 0, elapsed / total_est)
        _draw_chat_prompt(d, fonts, lang, prompt1[:cut], cursor=(step < 8))
        _rrect(d, (588, 70, W - 26, H - 26), 10, C_CARD, outline=C_BORDER)
        d.text((760, 325), "MCP App 侧边栏阅读器就绪..." if zh else "MCP App Side Pane Ready...", font=fonts["body"], fill=C_DIM)
        push(c, 110 if step < 8 else 350)
        elapsed += (0.11 if step < 8 else 0.35)

    # Tool pills + assistant reply + viewer reveal + smooth zoom 100 -> 130%
    s1_steps = [
        (1, False, 100, 95, False, 300),
        (2, False, 100, 95, False, 300),
        (3, True, 100, 105, False, 750),
        (3, True, 108, 125, False, 120),
        (3, True, 116, 135, False, 120),
        (3, True, 124, 145, False, 120),
        (3, True, 130, 135, False, 1600),
        (3, True, 130, 115, True, 2800),
    ]
    for n_tools, show_reply, z_pct, alpha, sel_next, dur in s1_steps:
        c, d = _make_base_frame(fonts, lang, 0, elapsed / total_est)
        _draw_chat_prompt(d, fonts, lang, prompt1)
        _draw_tool_pills(d, fonts, ["calc_peripheral_timing", "lookup_register", "open_manual_viewer"], n_tools)
        if show_reply:
            _rrect(d, (28, 184, 554, H - 26), 10, C_CARD, outline=C_BORDER)
            d.text((44, 196), "AI 助手 · 零幻觉硬件级确定性回复" if zh else "ASSISTANT · Deterministic Grounded Reply", font=fonts["xs"], fill=C_GREEN)
            d.text((44, 224), "1. TIM1_BDTR @ 0x40010044 (Reset: 0x00000000)", font=fonts["mono"], fill=C_TEXT)
            d.text((44, 250), "   t_DTS = 5.9524 ns  ->  DTG[7:0] = 0x22 (202.38 ns)", font=fonts["mono"], fill=C_YELLOW)
            _rrect(d, (44, 282, 538, 356), 6, C_WIN, outline=C_BORDER)
            d.text((56, 294), "TIM1->BDTR = (TIM1->BDTR & ~TIM_BDTR_DTG_Msk) | 0x22U;", font=fonts["mono_sm"], fill=(125, 211, 252))
            d.text((56, 316), "htim1.Init.DeadTime = 0x22;  /* Range 0: 34 * t_DTS */", font=fonts["mono_sm"], fill=C_MUTED)
            d.text((56, 336), "Ref: [RM0090 §17.4.18, P.3, L.10]", font=fonts["mono_sm"], fill=C_BLUE)

            _rrect(d, (44, 374, 538, 450), 8, C_CARD2, outline=C_BORDER)
            d.text((56, 384), "新版阅读器联动亮点：" if zh else "Rebuilt Viewer Highlights:", font=fonts["small"], fill=C_TEXT)
            d.text((56, 406), "• 持久化 DOM 零闪烁，放大至 225 DPI 自动升清" if zh else "• Zero-flicker persistent DOM + 225 DPI auto-HD", font=fonts["xs"], fill=C_MUTED)
            d.text((56, 426), "• 页码直跳输入 · 章节即时筛选 · ↑/↓ 逐行切换引用" if zh else "• Direct page-jump · TOC filter · ↑/↓ line stepping", font=fonts["xs"], fill=C_MUTED)

            _draw_viewer_chrome(
                c, d, fonts, lang,
                doc_label="RM0090_STM32F407_ZH" if zh else "RM0090_STM32F407",
                page_num=3,
                page_total=4 if zh else 6,
                banner_title=("已定位 [RM0090 §17.4.18, P.3, L.10]" if zh else "LOCATED [RM0090 §17.4.18, P.3, L.10]"),
                banner_sub="TIMx_BDTR DTG[7:0]",
                critical=False,
                zoom_pct=z_pct,
                footer_cite=("[RM0090 §17.4.18, P.3, L.11] 区间 1: (64+DTG)*2*t_DTS" if (zh and sel_next) else "[RM0090 §17.4.18, P.3, L.10] DTG[7:5]=0xx -> DT=DTG*t_DTS"),
                pdf_img=rm_img,
                rel_hl=rm_hl,
                hl_alpha=alpha,
                show_sel_next=sel_next,
                line_label="L10",
                ask_highlight=sel_next,
            )
        else:
            _rrect(d, (588, 70, W - 26, H - 26), 10, C_CARD, outline=C_BORDER)
            d.text((760, 325), "正在检索芯片手册..." if zh else "Locating manual page...", font=fonts["body"], fill=C_BLUE)
        push(c, dur)
        elapsed += dur / 1000.0

    # =========================================================================
    # SCENE 2 (~7.0s): Dual-source audit + ES0182 Errata + TOC filter drawer
    # =========================================================================
    prompt2 = (
        "审查 motor_ctrl_v2.ioc + .uvprojx，定位硬件隐患和勘误表"
        if zh
        else "Audit motor_ctrl_v2.ioc + .uvprojx & open matching Errata."
    )
    findings = [
        ("CRITICAL", "[严重] TIM1 CH1/CH1N 互补输出 DeadTime=0（直通炸管风险！）" if zh else "[CRITICAL] TIM1 CH1/CH1N DeadTime=0 (shoot-through!)", C_RED_BG, C_RED, (254, 202, 202)),
        ("CRITICAL", "[严重] HSE 冲突：.ioc=25MHz vs Keil 宏 HSE_VALUE=8MHz" if zh else "[CRITICAL] HSE mismatch: .ioc=25MHz vs Keil HSE=8MHz", C_RED_BG, C_RED, (254, 202, 202)),
        ("HIGH", "[高危] APB1 降频致 CAN1 波特率从 500 漂移至 285.71 kbps" if zh else "[HIGH] CAN1 drifted 500.0 -> 285.71 kbps (APB1 42->24MHz)", C_AMBER_BG, C_AMBER, (253, 230, 138)),
        ("HIGH", "[高危] Keil 工程丢失源文件 ../App/Src/drv_gate_driver.c" if zh else "[HIGH] Keil dropped ../App/Src/drv_gate_driver.c", C_AMBER_BG, C_AMBER, (253, 230, 138)),
        ("WARN", "[警告] I2C1 启用 -> 命中勘误表 ES0182 §2.1.13 BUSY 锁死" if zh else "[WARN] I2C1 active -> Errata ES0182 §2.1.13 BUSY lockup", C_CARD2, C_BORDER, (203, 213, 225)),
    ]
    toc_all = [("2.1.13 I2C1 BUSY", 1, True), ("2.5.2 SPI NSS", 2, False), ("2.8.1 CAN1 Clock", 3, False)]
    toc_i2c = [("2.1.13 I2C1 BUSY", 1, True)]

    s2_steps = [
        (1, False, "", toc_all, 350),
        (2, False, "", toc_all, 350),
        (3, False, "", toc_all, 350),
        (4, False, "", toc_all, 350),
        (5, False, "", toc_all, 1000),
        (5, True, "", toc_all, 1000),
        (5, True, "I2", toc_i2c, 450),
        (5, True, "I2C", toc_i2c, 3200),
    ]
    for visible_n, toc_open, filt, t_items, dur in s2_steps:
        c, d = _make_base_frame(fonts, lang, 1, elapsed / total_est)
        _draw_chat_prompt(d, fonts, lang, prompt2)
        _draw_tool_pills(d, fonts, ["audit_project", "diff_project_configs"], 2)
        _rrect(d, (28, 184, 554, H - 26), 10, C_CARD, outline=C_BORDER)
        d.text((44, 196), "双源联合审计报告 (31 条规则 · 85ms 离线完成)" if zh else "Dual-Source Audit Report (31 Rules · 85ms Offline)", font=fonts["xs"], fill=C_RED)
        fy = 224
        for _, txt, bg, br, fg in findings[:visible_n]:
            _rrect(d, (44, fy, 538, fy + 44), 6, bg, outline=br)
            d.text((54, fy + 14), txt, font=fonts["small"], fill=fg)
            fy += 52
        _draw_viewer_chrome(
            c, d, fonts, lang,
            doc_label="ES0182_STM32F407_Errata",
            page_num=1,
            page_total=3,
            banner_title=("审计命中 [ES0182 §2.1.13, P.1, L.4]" if zh else "AUDIT HIT [ES0182 §2.1.13, P.1, L.4]"),
            banner_sub="I2C1 BUSY flag lock",
            critical=True,
            zoom_pct=105,
            footer_cite="[ES0182 §2.1.13, P.1, L.4] I2C1 analog noise filter lockup",
            toc_open=toc_open,
            toc_filter=filt,
            toc_items=t_items,
            pdf_img=err_img,
            rel_hl=err_hl,
            hl_alpha=125,
            line_label="L4",
        )
        push(c, dur)
        elapsed += dur / 1000.0

    # =========================================================================
    # SCENE 3 (~6.5s): Panoramic Keil Analysis (.map bars + Architecture Diagram)
    # =========================================================================
    prompt3 = (
        "全景分析这个纯 Keil 工程：架构图、.map 内存占用与优化建议"
        if zh
        else "Panoramic Keil analysis: arch graph, .map memory & fixes."
    )
    s3_steps = [
        (0.25, 1, 140),
        (0.55, 2, 140),
        (0.85, 3, 140),
        (1.00, 4, 2900),
        (1.00, 5, 3100),
    ]
    for frac, arch_stage, dur in s3_steps:
        e = _ease_out(frac)
        c, d = _make_base_frame(fonts, lang, 2, elapsed / total_est)
        _draw_chat_prompt(d, fonts, lang, prompt3)
        _draw_tool_pills(d, fonts, ["analyze_project", "search_similar_github_projects"], 2)

        # Left pane: Readiness + animated .map Flash/RAM bars + 3 optimizations
        _rrect(d, (28, 184, 554, H - 26), 10, C_CARD, outline=C_BORDER)
        d.text((44, 196), "全景项目分析 · 零 .ioc 纯 Keil 离线体检" if zh else "Panoramic Analysis · Zero-.ioc Offline Check", font=fonts["xs"], fill=C_GREEN)
        _rrect(d, (44, 222, 232, 250), 6, C_RED_BG, outline=C_RED)
        d.text((54, 229), "上板评级: HIGH_HW_RISK" if zh else "Readiness: HIGH_HW_RISK", font=fonts["xs"], fill=(254, 202, 202))
        _rrect(d, (242, 222, 538, 250), 6, C_CARD2, outline=C_BORDER)
        d.text((254, 229), "STM32F407VG · Cortex-M4F · AC6", font=fonts["mono_sm"], fill=C_TEXT)

        # Animated Flash & RAM bars
        flash_pct = 42.8 * e
        ram_pct = 31.4 * e
        d.text((44, 268), f"Flash (.map): {flash_pct:4.1f}%  (438.2 KB / 1024 KB)", font=fonts["mono_sm"], fill=C_TEXT)
        _rrect(d, (44, 288, 538, 306), 5, C_WIN, outline=C_BORDER)
        if flash_pct > 1:
            _rrect(d, (46, 290, 46 + int(490 * (flash_pct / 100.0)), 304), 4, C_BLUE_BR)

        d.text((44, 318), f"SRAM  (.map): {ram_pct:4.1f}%  (60.3 KB / 192 KB)", font=fonts["mono_sm"], fill=C_TEXT)
        _rrect(d, (44, 338, 538, 356), 5, C_WIN, outline=C_BORDER)
        if ram_pct > 1:
            _rrect(d, (46, 340, 46 + int(490 * (ram_pct / 100.0)), 354), 4, C_GREEN)

        # Optimization cards
        opts = [
            ("OPT_COMPILER_LEVEL_O0", "当前编译优化为 -O0，建议发布构建改用 -O2 / -Os" if zh else "Build uses -O0; switch release target to -O2 / -Os"),
            ("OPT_ISR_BLOCKING_CALL", "TIM1_UP_IRQHandler 内调用阻塞延时 HAL_Delay()" if zh else "Blocking HAL_Delay() detected in TIM1_UP_IRQHandler"),
            ("OPT_PERIPH_NO_DMA", "SPI1 / USART1 轮询发送建议切换 DMA 降低 CPU 占用" if zh else "Switch polling SPI1/USART1 transfers to DMA"),
        ]
        oy = 376
        for code, desc in opts:
            _rrect(d, (44, oy, 538, oy + 52), 6, C_CARD2, outline=C_BORDER)
            d.text((54, oy + 8), code, font=fonts["mono_sm"], fill=C_YELLOW)
            d.text((54, oy + 28), desc, font=fonts["xs"], fill=C_MUTED)
            oy += 60

        # Right pane: Layered Architecture Diagram + Sanitized GitHub Kit
        vx0, vy0, vx1, vy1 = 588, 70, W - 26, H - 26
        _rrect(d, (vx0, vy0, vx1, vy1), 10, C_CARD, outline=C_BORDER, width=2)
        _rrect(d, (vx0 + 6, vy0 + 6, vx1 - 6, vy0 + 40), 6, C_BAR)
        d.text((vx0 + 16, vy0 + 16), "自动提取模块分层依赖图 (Mermaid Architecture)" if zh else "Auto-Extracted Layered Module Architecture", font=fonts["small"], fill=C_TEXT)

        layers = [
            ("Application", "main.c · foc_loop.c · state_machine.c", C_BLUE_BG, C_BLUE_BR),
            ("Board Drivers", "drv_pwm.c · drv_can.c · drv_oled.c", (20, 48, 56), (45, 212, 191)),
            ("Middleware", "FreeRTOS · CMSIS-DSP", (46, 28, 68), (168, 85, 247)),
            ("STM32 HAL / SPL", "stm32f4xx_hal_tim.c · hal_can.c · hal_i2c.c", C_CARD2, C_BORDER),
        ]
        ly = vy0 + 58
        for idx, (lname, files, bg, br) in enumerate(layers):
            if idx < arch_stage:
                _rrect(d, (vx0 + 26, ly, vx1 - 26, ly + 56), 8, bg, outline=br, width=2)
                d.text((vx0 + 42, ly + 10), lname, font=fonts["body"], fill=C_TEXT)
                d.text((vx0 + 42, ly + 32), files, font=fonts["mono_sm"], fill=C_MUTED)
                if idx < len(layers) - 1 and idx + 1 < arch_stage:
                    mid = (vx0 + vx1) // 2
                    d.line((mid, ly + 56, mid, ly + 72), fill=C_BLUE, width=2)
            ly += 72

        # Privacy-safe GitHub search kit card at bottom of right pane
        if arch_stage >= 4:
            ky0 = vy1 - 122
            _rrect(d, (vx0 + 20, ky0, vx1 - 20, vy1 - 18), 8, C_WIN, outline=C_GREEN, width=1)
            d.text((vx0 + 34, ky0 + 12), "隐私脱敏 GitHub 同类参考检索包 (零本地路径泄露)" if zh else "Privacy-Safe GitHub Reference Kit (Zero Path Leak)", font=fonts["xs"], fill=C_GREEN)
            d.text((vx0 + 34, ky0 + 36), 'Query: "STM32F407 TIM_PWM CAN1 FOC FreeRTOS"', font=fonts["mono_sm"], fill=C_TEXT)
            d.text((vx0 + 34, ky0 + 60), "• simplefoc/Arduino-FOC (★2.6k) · stm32-motor-foc (★840)", font=fonts["xs"], fill=C_MUTED)
            d.text((vx0 + 34, ky0 + 80), "✓ 已剥离绝对路径、注释与私有模块名" if zh else "✓ Stripped local paths, comments & private identifiers", font=fonts["xs"], fill=C_BLUE)

        push(c, dur)
        elapsed += dur / 1000.0

    # =========================================================================
    # SCENE 4 (~6.0s): Cortex-M HardFault Triage + SVD Reverse Address Lookup
    # =========================================================================
    prompt4 = (
        "板子进 HardFault 了：CFSR=0x00008200, BFAR=0x40010044"
        if zh
        else "HardFault crash: CFSR=0x00008200, BFAR=0x40010044"
    )
    s4_steps = [
        (1, False, 500),
        (2, True, 2100),
        (2, True, 3400),
    ]
    for step_idx, (n_tools, show_svd, dur) in enumerate(s4_steps):
        c, d = _make_base_frame(fonts, lang, 3, min(1.0, elapsed / total_est))
        _draw_chat_prompt(d, fonts, lang, prompt4)
        _draw_tool_pills(d, fonts, ["decode_fault_registers", "lookup_register"], n_tools)

        _rrect(d, (28, 184, 554, H - 26), 10, C_CARD, outline=C_BORDER)
        d.text((44, 196), "Cortex-M 故障位域解码 + CMSIS-SVD 地址反查" if zh else "Cortex-M Fault Decoder + CMSIS-SVD Reverse Lookup", font=fonts["xs"], fill=C_RED)

        # Bitfield badges
        _rrect(d, (44, 224, 284, 268), 6, C_RED_BG, outline=C_RED)
        d.text((54, 232), "BFSR.PRECISERR (bit 9) = 1", font=fonts["mono_sm"], fill=(254, 202, 202))
        d.text((54, 249), "精确数据总线错误" if zh else "Precise data bus error", font=fonts["xs"], fill=C_MUTED)

        _rrect(d, (296, 224, 538, 268), 6, C_AMBER_BG, outline=C_AMBER)
        d.text((306, 232), "BFSR.BFARVALID (bit 15) = 1", font=fonts["mono_sm"], fill=(253, 230, 138))
        d.text((306, 249), "BFAR 故障地址有效" if zh else "BFAR holds exact address", font=fonts["xs"], fill=C_MUTED)

        if show_svd:
            _rrect(d, (44, 286, 538, 376), 8, C_BLUE_BG, outline=C_BLUE_BR)
            d.text((56, 296), "SVD 地址反查命中 (0x40010044):" if zh else "SVD Address Match (0x40010044):", font=fonts["xs"], fill=C_BLUE)
            d.text((56, 318), "TIM1_BDTR  (Base 0x40010000 + Offset 0x0044)", font=fonts["mono"], fill=C_TEXT)
            d.text((56, 344), "Fields: MOE[15], AOE[14], BKP[13], BKE[12], DTG[7:0]", font=fonts["mono_sm"], fill=C_YELLOW)

            _rrect(d, (44, 394, 538, 496), 8, C_WIN, outline=C_GREEN)
            d.text((56, 404), "根因排查建议：" if zh else "Recommended Fix:", font=fonts["small"], fill=C_GREEN)
            d.text((56, 428), "1. 核查访问前是否已开启 TIM1 外设时钟：" if zh else "1. Verify TIM1 peripheral clock before register access:", font=fonts["xs"], fill=C_TEXT)
            d.text((56, 450), "   __HAL_RCC_TIM1_CLK_ENABLE();", font=fonts["mono_sm"], fill=(125, 211, 252))
            d.text((56, 472), "2. 核查总线上是否存在非法位宽或未对齐写入" if zh else "2. Verify valid bus access width & alignment", font=fonts["xs"], fill=C_MUTED)

        _draw_viewer_chrome(
            c, d, fonts, lang,
            doc_label="RM0090_STM32F407_ZH" if zh else "RM0090_STM32F407",
            page_num=3,
            page_total=4 if zh else 6,
            banner_title=("SVD 联动定位 [RM0090 §17.4.18, P.3, L.10]" if zh else "SVD MATCH [RM0090 §17.4.18, P.3, L.10]"),
            banner_sub="0x40010044 -> TIM1_BDTR",
            critical=False,
            zoom_pct=115,
            footer_cite=("[RM0090 §17.4.18, P.3, L.10] 已附加到下一轮对话气泡" if (zh and step_idx == 2) else "[RM0090 §17.4.18, P.3, L.10] TIM1_BDTR @ 0x40010044"),
            pdf_img=rm_img,
            rel_hl=rm_hl,
            hl_alpha=130,
            line_label="L10",
            ask_highlight=(step_idx == 2),
        )
        push(c, dur)
        elapsed += dur / 1000.0

    frames[0].save(
        str(out_path),
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )
    return len(frames), sum(durations) / 1000.0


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
    n_en, dur_en = build_hero_gif(OUT_DIR / "hero-demo.gif", lang="en")
    n_zh, dur_zh = build_hero_gif(OUT_DIR / "hero-demo-zh.gif", lang="zh")
    build_pr_diff_svg(OUT_DIR / "pr-diff-preview.svg")
    build_pr_diff_svg_zh(OUT_DIR / "pr-diff-preview-zh.svg")
    en_mb = (OUT_DIR / "hero-demo.gif").stat().st_size / (1024 * 1024)
    zh_mb = (OUT_DIR / "hero-demo-zh.gif").stat().st_size / (1024 * 1024)
    print(f"hero-demo.gif:    {W}x{H}, {n_en} frames, {dur_en:.2f}s, {en_mb:.2f} MB")
    print(f"hero-demo-zh.gif: {W}x{H}, {n_zh} frames, {dur_zh:.2f}s, {zh_mb:.2f} MB")


if __name__ == "__main__":
    main()
