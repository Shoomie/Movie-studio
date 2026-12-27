#!/usr/bin/env python3
"""Build a crisp side-by-side PNG comparing Native 4K60 Blender NB3 vs PixRenderer 0.50 ref NB3."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path("/run/media/simon/Dunderdisken/Programmering/Anime")
OUT_DIR = ROOT / "experiments/pipelines/native_4k60_stora_torget"
NATIVE_MID = OUT_DIR / "frame_120_4k.png"
PIX_MP4 = ROOT / "experiments/pipelines/stora_torget_4k60/locked_7s/pass2_s050_ref_24fps.mp4"
PIX_MID = OUT_DIR / "pix_s050_mid.png"
OUT_PNG = OUT_DIR / "native_4k60_vs_pixrenderer.png"


def main() -> None:
    # Extract midpoint frame from PixRenderer 0.50 ref NB3 video
    dur = float(
        subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(PIX_MP4),
            ],
            text=True,
        ).strip()
    )
    mid_t = dur * 0.5
    subprocess.run(
        ["ffmpeg", "-y", "-ss", f"{mid_t:.2f}", "-i", str(PIX_MP4), "-frames:v", "1", str(PIX_MID)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    left_full = Image.open(NATIVE_MID).convert("RGB")
    right_full = Image.open(PIX_MID).convert("RGB")

    # Side-by-side at 1920x1080 each -> 3840x1080 + clean header/footer bar
    panel_w, panel_h = 1920, 1080
    hdr_h = 84
    canvas = Image.new("RGB", (panel_w * 2, panel_h + hdr_h), (14, 18, 24))
    draw = ImageDraw.Draw(canvas)

    try:
        font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
    except Exception:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    left_im = left_full.resize((panel_w, panel_h), Image.Resampling.LANCZOS)
    right_im = right_full.resize((panel_w, panel_h), Image.Resampling.LANCZOS)
    canvas.paste(left_im, (0, hdr_h))
    canvas.paste(right_im, (panel_w, hdr_h))

    # Divider line
    draw.line([(panel_w, 0), (panel_w, panel_h + hdr_h)], fill=(70, 160, 220), width=4)

    # Crisp headers
    draw.text((28, 12), "Native 4K60 Blender 5.3.1 + Tileable NB3 Facades", fill=(110, 220, 255), font=font_lg)
    draw.text((28, 52), "3840x2160 @ 60 fps | ZERO AI boil | EUR 0 per frame | Triplanar arched Stenstan windows", fill=(195, 210, 225), font=font_sm)

    draw.text((panel_w + 28, 12), "PixRenderer 0.50 ref NB3 (AI Overpaint Baseline)", fill=(255, 200, 110), font=font_lg)
    draw.text((panel_w + 28, 52), f"pass2_s050_ref_24fps.mp4 @ t={mid_t:.2f}s | Richer painterly lighting, minor temporal boil", fill=(195, 210, 225), font=font_sm)

    canvas.save(OUT_PNG, optimize=True)
    print(f"[saved] {OUT_PNG} ({canvas.size[0]}x{canvas.size[1]})")


if __name__ == "__main__":
    main()
