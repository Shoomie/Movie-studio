#!/usr/bin/env python3
"""Extract reusable, seamlessly horizontally tileable NB3 Stenstan textures (€0).

Crops clean, unobstructed architectural patches from our approved Sundsvall plates,
applies perspective rectification where needed (e.g. ochre left facade, plaza slabs),
makes each texture seamlessly horizontally tileable (cosine cross-fade across wrap seam)
with optional vertical tiling for roofs/plazas/megatowers, adds subtle contrast/sharpening,
and writes an `atlas_preview.png` showing 2×2 / 2×1 tiled repeats to verify zero seams.

Output folder:
    /run/media/simon/Dunderdisken/Programmering/Anime/shared/textures/stenstan_nb3/
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path("/run/media/simon/Dunderdisken/Programmering/Anime")
LOCKED_PLATE = ROOT / "projects/002_sundsvall_future/references/final_bible/02_sundsvall_stora_torget_LOCKED.jpg"
NB3_PLATE = ROOT / "experiments/pipelines/stora_torget_gis/out_strength_test/frame_0001_nb3_overpaint.jpg"
OUT_DIR = ROOT / "shared/textures/stenstan_nb3"


def find_perspective_coeffs(dst_pts: list[tuple[float, float]], src_pts: list[tuple[float, float]]) -> list[float]:
    """Compute PIL PERSPECTIVE coefficients mapping output quad -> input quad."""
    matrix = []
    for p1, p2 in zip(dst_pts, src_pts):
        matrix.append([p1[0], p1[1], 1, 0, 0, 0, -p2[0] * p1[0], -p2[0] * p1[1]])
        matrix.append([0, 0, 0, p1[0], p1[1], 1, -p2[1] * p1[0], -p2[1] * p1[1]])
    a = np.array(matrix, dtype=np.float64)
    b = np.array(src_pts, dtype=np.float64).reshape(8)
    res = np.linalg.lstsq(a, b, rcond=None)[0]
    return res.tolist()


def warp_quad(img: Image.Image, src_quad: list[tuple[float, float]], out_size: tuple[int, int]) -> Image.Image:
    """Warp a quadrilateral (TL, TR, BR, BL) from img to a flat rectangle of out_size."""
    w, h = out_size
    dst_quad = [(0.0, 0.0), (float(w), 0.0), (float(w), float(h)), (0.0, float(h))]
    coeffs = find_perspective_coeffs(dst_quad, src_quad)
    return img.transform((w, h), Image.Transform.PERSPECTIVE, coeffs, resample=Image.Resampling.BICUBIC)


def make_seamless_horizontal(arr: np.ndarray, blend_frac: float = 0.16) -> np.ndarray:
    """Make an H×W×C uint8 image seamlessly tileable horizontally via cosine cross-fade."""
    h, w, c = arr.shape
    f = arr.astype(np.float32)
    # Shift by half-width so the original hard edge sits in the center, then cross-fade
    # Wait: even cleaner is overlapping the right edge onto the left edge using cosine ramp.
    bw = max(8, int(w * blend_frac))
    out_w = w - bw
    left = f[:, :bw, :]
    right = f[:, -bw:, :]
    # Cosine weight: 0 at x=0 (use right edge), 1 at x=bw (use left edge)
    t = np.linspace(0.0, 1.0, bw, dtype=np.float32)
    alpha = 0.5 - 0.5 * np.cos(np.pi * t)
    alpha = alpha.reshape(1, bw, 1)
    blended = right * (1.0 - alpha) + left * alpha

    res = np.empty((h, out_w, c), dtype=np.float32)
    res[:, :bw, :] = blended
    res[:, bw:, :] = f[:, bw:out_w, :]
    return np.clip(res, 0, 255).astype(np.uint8)


def make_seamless_vertical(arr: np.ndarray, blend_frac: float = 0.16) -> np.ndarray:
    """Make an H×W×C uint8 image seamlessly tileable vertically via cosine cross-fade."""
    rot = np.transpose(arr, (1, 0, 2))
    res = make_seamless_horizontal(rot, blend_frac=blend_frac)
    return np.transpose(res, (1, 0, 2))


def polish_tile(
    im: Image.Image,
    out_size: tuple[int, int],
    contrast: float = 1.08,
    color: float = 1.04,
    sharpness: float = 1.25,
) -> Image.Image:
    im = im.resize(out_size, Image.Resampling.LANCZOS)
    im = ImageEnhance.Color(im).enhance(color)
    im = ImageEnhance.Contrast(im).enhance(contrast)
    im = im.filter(ImageFilter.UnsharpMask(radius=1.1, percent=int((sharpness - 1.0) * 180), threshold=2))
    return im


def build_atlas_preview(tiles: dict[str, Image.Image], out_path: Path) -> None:
    """Show each extracted tile as a 2×1 (or 2×2 for plaza/roof/tower) repeat to verify seamlessness."""
    cell_w, cell_h = 512, 320
    pad = 24
    header_h = 36
    cols = 2
    rows = 3
    canvas = Image.new("RGB", (cols * (cell_w + pad) + pad, rows * (cell_h + header_h + pad) + pad + 44), (20, 24, 30))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 14), "NB3 Stenstan Tileable Texture Atlas (2x Repeat Seam Check - EUR 0 from Approved Plates)", fill=(230, 238, 248))

    order = [
        ("facade_red_brick_arched.png", "Red Brick Arched Facade (2x repeat)", False),
        ("facade_ochre_stone_arched.png", "Ochre Stone Arched Facade (2x repeat)", False),
        ("plaza_wet_granite.png", "Wet Granite Cobblestone Plaza (2x2 repeat)", True),
        ("roof_slate_dark.png", "Dark Mansard Slate Roof (2x2 repeat)", True),
        ("megatower_glass_dark.png", "Brutalist Megatower Glass (2x2 repeat)", True),
    ]

    for idx, (fname, label, tile_2d) in enumerate(order):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell_w + pad)
        y0 = 44 + pad + r * (cell_h + header_h + pad)
        draw.text((x0, y0), f"{label}  [{fname}]", fill=(180, 210, 235))
        im = tiles[fname]
        preview = Image.new("RGB", (cell_w, cell_h))
        if tile_2d:
            tw, th = cell_w // 2, cell_h // 2
            sm = im.resize((tw, th), Image.Resampling.LANCZOS)
            for ty in range(2):
                for tx in range(2):
                    preview.paste(sm, (tx * tw, ty * th))
        else:
            tw = cell_w // 2
            sm = im.resize((tw, cell_h), Image.Resampling.LANCZOS)
            preview.paste(sm, (0, 0))
            preview.paste(sm, (tw, 0))
        canvas.paste(preview, (x0, y0 + 22))
        # Subtle seam line indicator tick at top/bottom only (don't hide seam!)
        draw.line([(x0 + cell_w // 2, y0 + 18), (x0 + cell_w // 2, y0 + 22)], fill=(255, 190, 60), width=2)
        draw.line([(x0 + cell_w // 2, y0 + 22 + cell_h), (x0 + cell_w // 2, y0 + 26 + cell_h)], fill=(255, 190, 60), width=2)

    canvas.save(out_path, optimize=True)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    locked = Image.open(LOCKED_PLATE).convert("RGB")
    nb3 = Image.open(NB3_PLATE).convert("RGB")

    # 1. Red-brick arched Stenstan facade (from LOCKED plate, front-facing central-left block)
    # Clean bay-to-bay crop: zero people, zero trees, zero lamps!
    # Vertical seam alignment kept sharp (no vertical cross-fade mush on cornices).
    red_crop = locked.crop((322, 304, 574, 456))
    red_arr = make_seamless_horizontal(np.array(red_crop), blend_frac=0.11)
    red_tile = polish_tile(Image.fromarray(red_arr), (1024, 640), contrast=1.10, color=1.06, sharpness=1.30)

    # 2. Ochre/cream arched Stenstan facade (perspective-rectified from NB3 left building!)
    # TL, TR, BR, BL corners along stone courses — zero lamp pole, zero neon sign!
    ochre_quad = [(22, 276), (272, 342), (272, 486), (22, 482)]
    ochre_rect = warp_quad(nb3, ochre_quad, (640, 420))
    ochre_arr = make_seamless_horizontal(np.array(ochre_rect), blend_frac=0.11)
    ochre_tile = polish_tile(Image.fromarray(ochre_arr), (1024, 640), contrast=1.08, color=1.04, sharpness=1.28)

    # 3. Wet granite cobblestone plaza (perspective-rectified from NB3 square — evenly lit,
    # highlight-compressed so EEVEE supplies real dynamic reflections!)
    plaza_quad = [(450, 622), (710, 622), (748, 744), (392, 744)]
    plaza_rect = warp_quad(nb3, plaza_quad, (640, 640))
    plaza_f = np.array(plaza_rect, dtype=np.float32)
    # Softly suppress baked bright lamp reflection spot while preserving dark wet ink joints
    lum = 0.299 * plaza_f[:, :, 0] + 0.587 * plaza_f[:, :, 1] + 0.114 * plaza_f[:, :, 2]
    med = float(np.median(lum))
    cap = med * 1.48
    scale = np.where(lum > cap, (cap + (lum - cap) * 0.18) / np.maximum(lum, 1e-4), 1.0)
    plaza_f = np.clip(plaza_f * scale[:, :, None], 0, 255).astype(np.uint8)
    plaza_arr = make_seamless_horizontal(plaza_f, blend_frac=0.20)
    plaza_arr = make_seamless_vertical(plaza_arr, blend_frac=0.20)
    plaza_tile = polish_tile(Image.fromarray(plaza_arr), (1024, 1024), contrast=1.14, color=0.90, sharpness=1.22)

    # 4. Dark mansard slate roof (sampled from pure snow-free dark blue-slate band + crisp tile courses)
    roof_crop = locked.crop((222, 224, 290, 245))
    roof_arr = make_seamless_horizontal(np.array(roof_crop), blend_frac=0.22)
    roof_arr = make_seamless_vertical(roof_arr, blend_frac=0.22)
    roof_base = Image.fromarray(roof_arr).resize((512, 512), Image.Resampling.LANCZOS)
    # Subtle razor-sharp ink slate shingle lines derived from the sampled palette for 4K crispness
    r_arr = np.array(roof_base, dtype=np.float32) * 0.68
    row_h = 32
    col_w = 48
    for y in range(0, 512, row_h):
        r_arr[max(0, y - 2):y + 1, :, :] *= 0.42
        r_arr[min(511, y + 1):min(512, y + 3), :, :] *= 1.22
        offset = (col_w // 2) if ((y // row_h) % 2 == 1) else 0
        for x in range(offset, 512, col_w):
            r_arr[y:min(512, y + row_h), max(0, x - 1):min(512, x + 1), :] *= 0.55
    roof_tile = polish_tile(Image.fromarray(np.clip(r_arr, 0, 255).astype(np.uint8)), (512, 512), contrast=1.15, color=1.05, sharpness=1.15)

    # 5. Brutalist megatower dark glass (from NB3 center-left tower, clean horizontal window bands)
    tower_crop = nb3.crop((472, 16, 584, 162))
    tower_arr = make_seamless_horizontal(np.array(tower_crop), blend_frac=0.18)
    tower_arr = make_seamless_vertical(tower_arr, blend_frac=0.18)
    tower_tile = polish_tile(Image.fromarray(tower_arr), (512, 768), contrast=1.16, color=1.08, sharpness=1.22)

    tiles = {
        "facade_red_brick_arched.png": red_tile,
        "facade_ochre_stone_arched.png": ochre_tile,
        "plaza_wet_granite.png": plaza_tile,
        "roof_slate_dark.png": roof_tile,
        "megatower_glass_dark.png": tower_tile,
    }
    for fname, im in tiles.items():
        p = OUT_DIR / fname
        im.save(p, optimize=True)
        print(f"[saved] {p}  ({im.size[0]}x{im.size[1]})")

    atlas_path = OUT_DIR / "atlas_preview.png"
    build_atlas_preview(tiles, atlas_path)
    print(f"[saved] {atlas_path}")


if __name__ == "__main__":
    main()
