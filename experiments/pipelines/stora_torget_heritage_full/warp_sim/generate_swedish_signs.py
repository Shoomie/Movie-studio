"""Generate high-resolution 19th-century Scandinavian Stenstan heritage shop signs.

Pure Python + Pillow generator creating original fictional Swedish fascia signboard
PNG textures in ``out/signs/``. None of the names match real Sundsvall/Swedish shops.

Usage:
    /path/to/python warp_sim/generate_swedish_signs.py
"""

from __future__ import annotations

import math
import os
import random
from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont


# ---------------------------------------------------------------------------
# Output configuration
# ---------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
OUT_DIR = PROJECT_ROOT / "out" / "signs"

SIGN_W = 1536
SIGN_H = 256


# ---------------------------------------------------------------------------
# Fictional Swedish heritage shop catalog (3 per archetype = 12 signs)
# ---------------------------------------------------------------------------

SIGNS: list[dict] = [
    # Archetype 0: Café / Bakery
    {
        "slug": "konditori_norrsken",
        "title": "KONDITORI NORRSKEN",
        "subtitle": "BAKERI & KONDITORI  ·  ETABL. 1889",
        "bg": (15, 42, 29),
        "bg_alt": (10, 29, 20),
        "fg": (232, 198, 120),
        "fg_sub": (222, 206, 168),
        "border": (208, 170, 92),
        "shadow": (5, 14, 9),
        "archetype": 0,
        "emblem": "star",
    },
    {
        "slug": "kafe_ekbacken",
        "title": "Kafé Ekbacken",
        "subtitle": "KAFFESALONG  ·  HEMBAKT  ·  TE",
        "bg": (62, 18, 22),
        "bg_alt": (40, 11, 14),
        "fg": (238, 208, 138),
        "fg_sub": (228, 212, 180),
        "border": (212, 176, 98),
        "shadow": (22, 5, 7),
        "archetype": 0,
        "emblem": "diamond",
    },
    {
        "slug": "bageri_tallbacken",
        "title": "Bageri Tallbacken",
        "subtitle": "STENUGNSBRÖD & FINA BULLAR",
        "bg": (232, 219, 194),
        "bg_alt": (208, 192, 164),
        "fg": (36, 26, 18),
        "fg_sub": (82, 54, 32),
        "border": (118, 84, 36),
        "shadow": (246, 238, 220),
        "archetype": 0,
        "emblem": "rosette",
        "light_bg": True,
    },
    # Archetype 1: Boutique / Tailor / Cobbler
    {
        "slug": "herrekipering_bergqvist",
        "title": "HERREKIPERING BERGQVIST",
        "subtitle": "SKRÄDDERI & KONFEKTION",
        "bg": (17, 29, 48),
        "bg_alt": (11, 19, 33),
        "fg": (234, 200, 122),
        "fg_sub": (212, 198, 168),
        "border": (204, 168, 92),
        "shadow": (6, 11, 20),
        "archetype": 1,
        "emblem": "diamond",
    },
    {
        "slug": "tyg_atelje_vintergatan",
        "title": "Tyg & Ateljé Vintergatan",
        "subtitle": "SIDEN  ·  YLLE  ·  SYBEHÖR",
        "bg": (47, 19, 34),
        "bg_alt": (30, 11, 22),
        "fg": (236, 208, 148),
        "fg_sub": (222, 202, 174),
        "border": (208, 176, 110),
        "shadow": (16, 6, 12),
        "archetype": 1,
        "emblem": "star",
    },
    {
        "slug": "skomakeri_lindholm",
        "title": "SKOMAKERI LINDHOLM",
        "subtitle": "HANDGJORDA SKOR & LÄDERARBETEN",
        "bg": (28, 32, 36),
        "bg_alt": (18, 21, 24),
        "fg": (228, 192, 112),
        "fg_sub": (206, 194, 166),
        "border": (196, 158, 84),
        "shadow": (9, 11, 13),
        "archetype": 1,
        "emblem": "rosette",
    },
    # Archetype 2: Bookshop / Paper / Optics
    {
        "slug": "bokhandel_stora_torget",
        "title": "BOKHANDEL STORA TORGET",
        "subtitle": "BÖCKER  ·  KARTOR  ·  ANTIKVARIAT",
        "bg": (16, 38, 30),
        "bg_alt": (10, 25, 20),
        "fg": (234, 200, 122),
        "fg_sub": (218, 204, 172),
        "border": (208, 172, 92),
        "shadow": (5, 13, 10),
        "archetype": 2,
        "emblem": "rosette",
    },
    {
        "slug": "pappershandel_kvarnsten",
        "title": "Pappershandel Kvarnsten",
        "subtitle": "FINPAPPER & KONSTNÄRSMATERIAL",
        "bg": (228, 214, 188),
        "bg_alt": (204, 188, 158),
        "fg": (22, 34, 52),
        "fg_sub": (76, 56, 34),
        "border": (110, 80, 38),
        "shadow": (244, 236, 218),
        "archetype": 2,
        "emblem": "diamond",
        "light_bg": True,
    },
    {
        "slug": "ur_optik_sjoberg",
        "title": "UR & OPTIK SJÖBERG",
        "subtitle": "URMAKERI & KIKARE  ·  SEDAN 1894",
        "bg": (15, 26, 43),
        "bg_alt": (9, 16, 29),
        "fg": (240, 208, 128),
        "fg_sub": (218, 204, 176),
        "border": (214, 178, 96),
        "shadow": (5, 9, 17),
        "archetype": 2,
        "emblem": "star",
    },
    # Archetype 3: Apothecary / Florist / Tea
    {
        "slug": "apoteket_kronhjorten",
        "title": "APOTEKET KRONHJORTEN",
        "subtitle": "KEMI  ·  ÖRTER  ·  DROGERI",
        "bg": (54, 16, 21),
        "bg_alt": (35, 9, 13),
        "fg": (236, 202, 124),
        "fg_sub": (224, 208, 176),
        "border": (210, 174, 96),
        "shadow": (19, 4, 6),
        "archetype": 3,
        "emblem": "rosette",
    },
    {
        "slug": "blomster_kuriosa",
        "title": "Blomster & Kuriosa",
        "subtitle": "BUKETTER  ·  KRUKOR  ·  INTERIÖR",
        "bg": (18, 44, 32),
        "bg_alt": (11, 29, 21),
        "fg": (234, 208, 146),
        "fg_sub": (216, 210, 184),
        "border": (200, 170, 102),
        "shadow": (6, 15, 11),
        "archetype": 3,
        "emblem": "star",
    },
    {
        "slug": "te_kryddor_malmen",
        "title": "TE & KRYDDOR MALMEN",
        "subtitle": "KOLONIALVAROR & KRYDDOR",
        "bg": (33, 25, 20),
        "bg_alt": (21, 15, 12),
        "fg": (236, 198, 114),
        "fg_sub": (218, 202, 168),
        "border": (206, 166, 86),
        "shadow": (10, 7, 5),
        "archetype": 3,
        "emblem": "diamond",
    },
]


# ---------------------------------------------------------------------------
# Font discovery
# ---------------------------------------------------------------------------

def _pick_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


TITLE_FONTS = [
    "/usr/share/fonts/noto/NotoSerif-Bold.ttf",
    "/usr/share/fonts/liberation/LiberationSerif-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSerif-Bold.ttf",
]
TITLE_ITALIC_FONTS = [
    "/usr/share/fonts/noto/NotoSerif-BoldItalic.ttf",
    "/usr/share/fonts/liberation/LiberationSerif-BoldItalic.ttf",
    "/usr/share/fonts/TTF/DejaVuSerif-BoldItalic.ttf",
]
SUB_FONTS = [
    "/usr/share/fonts/noto/NotoSerif-Medium.ttf",
    "/usr/share/fonts/noto/NotoSerif-Regular.ttf",
    "/usr/share/fonts/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSerif.ttf",
]


# ---------------------------------------------------------------------------
# Procedural wood-grain / rain-dampness background
# ---------------------------------------------------------------------------

def _make_background(
    w: int,
    h: int,
    bg: Tuple[int, int, int],
    bg_alt: Tuple[int, int, int],
    rng: random.Random,
    light_bg: bool = False,
) -> Image.Image:
    """Create a painted heritage wood/enamel signboard background with subtle grain."""
    img = Image.new("RGB", (w, h), bg)
    px = img.load()

    # Precompute horizontal brush/wood streaks
    row_shift = [math.sin(y * 0.14 + rng.uniform(-0.3, 0.3)) * 0.5 + rng.uniform(-0.4, 0.4) for y in range(h)]
    # Precompute soft vertical rain-dampening curve (darker top & bottom edges)
    v_damp = []
    for y in range(h):
        yn = (y / max(1, h - 1)) * 2.0 - 1.0  # -1..1
        edge = yn * yn
        v_damp.append(edge)

    # Slight horizontal vignette (darker near left/right corners)
    h_damp = []
    for x in range(w):
        xn = (x / max(1, w - 1)) * 2.0 - 1.0
        h_damp.append(xn * xn)

    # Sparse subtle vertical rain streaks
    streaks = [rng.uniform(0.0, 1.0) for _ in range(w // 8 + 2)]

    for y in range(h):
        rs = row_shift[y]
        vd = v_damp[y]
        # Blend base toward bg_alt at edges + gentle central warmth
        for x in range(w):
            hd = h_damp[x]
            vign = min(1.0, vd * 0.58 + hd * 0.34)
            grain = rs * 3.2 + rng.uniform(-2.2, 2.2)
            # Subtle vertical rain streak modulation near top half
            st_i = x >> 3
            streak = (streaks[st_i] - 0.5) * (1.0 - max(0.0, (y / h) - 0.15)) * (3.0 if light_bg else 4.5)
            mix = vign * 0.75
            r = bg[0] * (1.0 - mix) + bg_alt[0] * mix + grain - abs(streak) * 0.35
            g = bg[1] * (1.0 - mix) + bg_alt[1] * mix + grain - abs(streak) * 0.35
            b = bg[2] * (1.0 - mix) + bg_alt[2] * mix + grain - abs(streak) * 0.25
            px[x, y] = (
                max(0, min(255, int(r))),
                max(0, min(255, int(g))),
                max(0, min(255, int(b))),
            )

    # Subtle micro-wear speckles (very light so letters stay crisp)
    draw = ImageDraw.Draw(img, "RGBA")
    n_specks = 260
    for _ in range(n_specks):
        sx = rng.randint(0, w - 1)
        sy = rng.randint(0, h - 1)
        sr = rng.randint(1, 2)
        if light_bg:
            col = (85, 68, 46, rng.randint(10, 26))
        else:
            col = (180, 165, 130, rng.randint(6, 16))
        draw.ellipse((sx, sy, sx + sr, sy + sr), fill=col)

    return img


# ---------------------------------------------------------------------------
# Decorative gold-leaf borders and corner flourishes
# ---------------------------------------------------------------------------

def _draw_corner_flourish(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    sx: int,
    sy: int,
    color: Tuple[int, int, int],
    size: float = 20.0,
) -> None:
    """Draw a crisp 19th-century Scandinavian corner rosette/scroll accent."""
    # Small diamond rosette
    r = size * 0.32
    draw.polygon(
        [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
        fill=color,
    )
    # Two radiating scroll lines into the interior
    draw.line([(cx + sx * 4, cy), (cx + sx * size * 1.15, cy)], fill=color, width=2)
    draw.line([(cx, cy + sy * 4), (cx, cy + sy * size * 1.15)], fill=color, width=2)
    # Tiny inner dot accent
    dx = cx + sx * size * 0.72
    dy = cy + sy * size * 0.72
    draw.ellipse((dx - 2.5, dy - 2.5, dx + 2.5, dy + 2.5), fill=color)


def _draw_side_ornament(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    kind: str,
    color: Tuple[int, int, int],
    direction: int = 1,
) -> None:
    """Draw balanced left/right filigree emblem flanking the shop name."""
    if kind == "star":
        r_out = 15
        r_in = 5.5
        pts = []
        for i in range(8):
            ang = i * math.pi / 4.0
            r = r_out if i % 2 == 0 else r_in
            pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
        draw.polygon(pts, fill=color)
        draw.line([(cx + direction * 20, cy), (cx + direction * 54, cy)], fill=color, width=2)
        draw.ellipse((cx + direction * 58 - 3, cy - 3, cx + direction * 58 + 3, cy + 3), fill=color)
    elif kind == "diamond":
        draw.polygon(
            [(cx - 14, cy), (cx, cy - 10), (cx + 14, cy), (cx, cy + 10)],
            outline=color,
            width=2,
        )
        draw.polygon(
            [(cx - 6, cy), (cx, cy - 5), (cx + 6, cy), (cx, cy + 5)],
            fill=color,
        )
        draw.line([(cx + direction * 20, cy), (cx + direction * 52, cy)], fill=color, width=2)
    else:  # rosette
        draw.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), outline=color, width=2)
        draw.ellipse((cx - 4.5, cy - 4.5, cx + 4.5, cy + 4.5), fill=color)
        draw.line([(cx + direction * 17, cy), (cx + direction * 50, cy)], fill=color, width=2)
        draw.ellipse((cx + direction * 54 - 2.5, cy - 2.5, cx + direction * 54 + 2.5, cy + 2.5), fill=color)


def _draw_text_with_tracking(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    cx: float,
    cy: float,
    fill: Tuple[int, int, int],
    tracking: float = 0.0,
) -> float:
    """Draw horizontally centered text with crisp kerning (or custom tracking)."""
    if not text:
        return 0.0
    full_bb = draw.textbbox((0, 0), text, font=font)
    th = full_bb[3] - full_bb[1]
    y_top = cy - th * 0.5 - full_bb[1]
    if tracking <= 0.05:
        total_w = float(draw.textlength(text, font=font))
        draw.text((cx - total_w * 0.5, y_top), text, font=font, fill=fill)
        return total_w
    advs = [float(draw.textlength(ch, font=font)) + tracking for ch in text]
    total_w = sum(advs) - tracking
    x = cx - total_w * 0.5
    for ch, adv in zip(text, advs):
        draw.text((x, y_top), ch, font=font, fill=fill)
        x += adv
    return total_w


def _fit_title_font(draw: ImageDraw.ImageDraw, text: str, max_w: float, is_mixed_case: bool) -> Tuple[ImageFont.FreeTypeFont, float]:
    candidates = TITLE_ITALIC_FONTS if is_mixed_case else TITLE_FONTS
    tracking = 0.0 if is_mixed_case else 4.2
    for sz in range(96, 44, -2):
        f = _pick_font(candidates, sz)
        if tracking <= 0.05:
            total_w = float(draw.textlength(text, font=f))
        else:
            total_w = sum(float(draw.textlength(ch, font=f)) + tracking for ch in text) - tracking
        if total_w <= max_w:
            return f, tracking
    return _pick_font(candidates, 44), 0.0


def _apply_gold_sheen(
    base_img: Image.Image,
    mask_img: Image.Image,
    fg: Tuple[int, int, int],
    light_bg: bool = False,
) -> Image.Image:
    """Composite crisp lettering with a subtle vertical metallic gold-leaf sheen."""
    w, h = base_img.size
    grad = Image.new("RGB", (w, h), fg)
    gpx = grad.load()
    if light_bg:
        # Dark ink with very subtle warm-to-deep vertical variation
        for y in range(h):
            t = y / max(1, h - 1)
            mul = 1.06 - 0.16 * t
            col = (max(0, min(255, int(fg[0] * mul))), max(0, min(255, int(fg[1] * mul))), max(0, min(255, int(fg[2] * mul))))
            for x in range(w):
                gpx[x, y] = col
    else:
        # Gold-leaf sheen: brighter upper edge, warmer burnished lower edge
        for y in range(h):
            t = y / max(1, h - 1)
            wave = math.sin(t * math.pi)
            mul = 0.88 + 0.24 * wave - 0.10 * t
            col = (
                max(0, min(255, int(fg[0] * mul + 8 * wave))),
                max(0, min(255, int(fg[1] * mul + 4 * wave))),
                max(0, min(255, int(fg[2] * mul))),
            )
            for x in range(w):
                gpx[x, y] = col
    return Image.composite(grad, base_img, mask_img)


# ---------------------------------------------------------------------------
# Single signboard renderer
# ---------------------------------------------------------------------------

def generate_sign(spec: dict, out_dir: Path = OUT_DIR) -> Path:
    rng = random.Random(hash(spec["slug"]) & 0xFFFFFFFF)
    w, h = SIGN_W, SIGN_H
    light_bg = bool(spec.get("light_bg", False))

    img = _make_background(w, h, spec["bg"], spec["bg_alt"], rng, light_bg=light_bg)
    draw = ImageDraw.Draw(img, "RGBA")

    border = spec["border"]
    fg = spec["fg"]
    fg_sub = spec["fg_sub"]
    shadow = spec["shadow"]

    # Double-line gold-leaf border with clipped inner corner accents
    pad1 = 12
    pad2 = 22
    draw.rectangle((pad1, pad1, w - pad1 - 1, h - pad1 - 1), outline=border, width=4)
    draw.rectangle((pad2, pad2, w - pad2 - 1, h - pad2 - 1), outline=border, width=2)

    # Corner rosettes/scrolls
    _draw_corner_flourish(draw, pad2 + 12, pad2 + 12, 1, 1, border, size=24)
    _draw_corner_flourish(draw, w - pad2 - 12, pad2 + 12, -1, 1, border, size=24)
    _draw_corner_flourish(draw, pad2 + 12, h - pad2 - 12, 1, -1, border, size=24)
    _draw_corner_flourish(draw, w - pad2 - 12, h - pad2 - 12, -1, -1, border, size=24)

    # Fit title comfortably inside safe middle span (leaves room for side ornaments)
    title = spec["title"]
    is_mixed = any(c.islower() for c in title)
    safe_title_w = w * 0.72
    title_font, title_tracking = _fit_title_font(draw, title, safe_title_w, is_mixed)
    sub_font = _pick_font(SUB_FONTS, 24)

    cy_title = h * 0.385
    cy_sub = h * 0.765

    # Render title shadow into softened overlay
    shadow_layer = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(shadow_layer)
    title_w = _draw_text_with_tracking(sd, title, title_font, w * 0.5 + 3, cy_title + 4, 255, tracking=title_tracking)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=1.8))
    sh_rgb = Image.new("RGB", (w, h), shadow)
    img = Image.composite(sh_rgb, img, shadow_layer.point(lambda a: int(a * (0.45 if light_bg else 0.72))))

    # Render crisp title mask and apply gold-leaf sheen
    title_mask = Image.new("L", (w, h), 0)
    tm = ImageDraw.Draw(title_mask)
    _draw_text_with_tracking(tm, title, title_font, w * 0.5, cy_title, 255, tracking=title_tracking)
    img = _apply_gold_sheen(img, title_mask, fg, light_bg=light_bg)

    # Subtitle & hairline divider
    draw = ImageDraw.Draw(img, "RGBA")
    sub_w = _draw_text_with_tracking(draw, spec["subtitle"], sub_font, w * 0.5 + 1, cy_sub + 1, (*shadow, 150), tracking=3.2)
    _draw_text_with_tracking(draw, spec["subtitle"], sub_font, w * 0.5, cy_sub, fg_sub, tracking=3.2)

    # Fine divider rule between title and subtitle
    rule_hw = min(w * 0.34, max(title_w * 0.40, sub_w * 0.54))
    y_rule = h * 0.642
    draw.line([(w * 0.5 - rule_hw, y_rule), (w * 0.5 - 12, y_rule)], fill=(*border, 195), width=2)
    draw.line([(w * 0.5 + 12, y_rule), (w * 0.5 + rule_hw, y_rule)], fill=(*border, 195), width=2)
    draw.polygon(
        [(w * 0.5, y_rule - 5), (w * 0.5 + 6, y_rule), (w * 0.5, y_rule + 5), (w * 0.5 - 6, y_rule)],
        fill=border,
    )

    # Balanced side emblems flanking the title
    orn_offset = min(w * 0.5 - 115, title_w * 0.5 + 52)
    if orn_offset < w * 0.5 - 92:
        _draw_side_ornament(draw, w * 0.5 - orn_offset, cy_title + 2, spec.get("emblem", "star"), border, direction=-1)
        _draw_side_ornament(draw, w * 0.5 + orn_offset, cy_title + 2, spec.get("emblem", "star"), border, direction=1)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{spec['slug']}.png"
    img.save(out_path, format="PNG", optimize=True)
    return out_path


def generate_all(out_dir: Path = OUT_DIR) -> list[Path]:
    paths: list[Path] = []
    for spec in SIGNS:
        p = generate_sign(spec, out_dir=out_dir)
        paths.append(p)
        print(f"[generate_swedish_signs] Wrote {p.name} ({SIGN_W}x{SIGN_H})")
    return paths


if __name__ == "__main__":
    generated = generate_all()
    print(f"[generate_swedish_signs] Generated {len(generated)} sign textures in {OUT_DIR}")
