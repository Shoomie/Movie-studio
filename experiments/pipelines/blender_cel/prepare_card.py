"""Prepare a clean 2.5D character reference card PNG from 00_protagonist_human_swedish_man.jpg.

Uses PIL + NumPy to crop tightly around the protagonist portrait, build a clean
soft-edged silhouette mask, add a subtle cool-night tint option and crisp dark
cel border so the card integrates cleanly inside the 3D Blender cel-anime scene.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SRC = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/projects/002_sundsvall_future/"
    "references/final_bible/00_protagonist_human_swedish_man.jpg"
)
OUT = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/blender_cel/"
    "protagonist_card.png"
)


def make_card() -> None:
    img = Image.open(SRC).convert("RGBA")
    w, h = img.size

    # Crop tightly around the protagonist (centered slightly right, hair near top)
    crop_box = (int(w * 0.28), int(h * 0.04), int(w * 0.72), int(h * 0.98))
    cropped = img.crop(crop_box)
    cw, ch = cropped.size

    # Resize to crisp 512px wide card preserving aspect
    target_w = 512
    target_h = int(round(ch * (target_w / cw)))
    card = cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)

    # Create a clean die-cut rounded-arch portrait mask (avoids messy threshold artifacts
    # on a painted anime background while presenting the locked reference clearly as a 2.5D card)
    mask = Image.new("L", (target_w, target_h), 0)
    draw = ImageDraw.Draw(mask)
    pad = 14
    radius = 38
    draw.rounded_rectangle(
        (pad, pad, target_w - pad, target_h - pad),
        radius=radius,
        fill=255,
    )

    # Subtle bottom fade so the bust card sits naturally in the rainy street
    mask_arr = np.array(mask, dtype=np.float32)
    yy = np.linspace(0.0, 1.0, target_h, dtype=np.float32)[:, None]
    bottom_fade = np.clip((1.0 - yy) / 0.14, 0.0, 1.0)
    mask_arr *= np.where(yy > 0.86, bottom_fade, 1.0)
    mask = Image.fromarray(np.clip(mask_arr, 0, 255).astype(np.uint8), mode="L")

    # Add a subtle dark anime ink outline + thin cyan rim accent around the rounded card edge
    outer_ink = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(outer_ink)
    odraw.rounded_rectangle(
        (pad - 6, pad - 6, target_w - pad + 6, target_h - pad + 6),
        radius=radius + 4,
        outline=(18, 22, 32, 235),
        width=7,
    )
    odraw.rounded_rectangle(
        (pad, pad, target_w - pad, target_h - pad),
        radius=radius,
        outline=(90, 225, 255, 190),
        width=3,
    )

    # Apply a slight cool-night color match so the indoor portrait feels placed in rainy Sundsvall
    rgb = np.array(card.convert("RGB"), dtype=np.float32)
    rgb[..., 0] *= 0.90  # R
    rgb[..., 1] *= 0.95  # G
    rgb[..., 2] *= 1.06  # B
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    tinted = Image.fromarray(rgb, mode="RGB").convert("RGBA")
    tinted.putalpha(mask)

    # Composite border behind bottom fade smoothly
    border_alpha = np.array(outer_ink.getchannel("A"), dtype=np.float32)
    border_alpha *= np.where(yy > 0.86, bottom_fade, 1.0)
    outer_ink.putalpha(Image.fromarray(np.clip(border_alpha, 0, 255).astype(np.uint8), mode="L"))

    out = Image.alpha_composite(tinted, outer_ink)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.save(OUT, "PNG")
    print(f"Saved {OUT} ({out.size[0]}x{out.size[1]}) from {SRC.name}")


if __name__ == "__main__":
    make_card()
