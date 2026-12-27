#!/usr/bin/env python3
"""Build 2x2 labeled comparison grid (MP4 + PNG) for pix_hybrid experiments."""

from pathlib import Path
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path("/run/media/simon/Dunderdisken/Programmering/Anime")
OUT_DIR = ROOT / "experiments/pipelines/pix_hybrid"
REF_PATH = ROOT / "projects/002_sundsvall_future/references/final_bible/01_sundsvall_stenstan_LOCKED.jpg"
EXP_A = OUT_DIR / "expA_threejs_ref.mp4"
EXP_B = OUT_DIR / "expB_blender_ref.mp4"
EXP_C = OUT_DIR / "expC_firstframe.mp4"

TILE_W, TILE_H = 640, 352
FPS = 24
N_FRAMES = 48
MID_FRAME = 24


def load_font(size: int = 16) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def crop_resize_pil(pil: Image.Image, w: int, h: int) -> np.ndarray:
    iw, ih = pil.size
    cw = min(iw, round(ih * w / h))
    ch = min(ih, round(iw * h / w))
    left, top = (iw - cw) // 2, (ih - ch) // 2
    cropped = pil.crop((left, top, left + cw, top + ch))
    return np.array(cropped.resize((w, h), Image.Resampling.LANCZOS), dtype=np.uint8)


def add_label(tile: np.ndarray, text: str, font) -> np.ndarray:
    pil = Image.fromarray(tile)
    draw = ImageDraw.Draw(pil, "RGBA")
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 10, 6
    x0, y0 = 10, 10
    draw.rounded_rectangle(
        [x0, y0, x0 + tw + pad_x * 2, y0 + th + pad_y * 2],
        radius=5,
        fill=(10, 14, 20, 195),
    )
    draw.text((x0 + pad_x, y0 + pad_y - bbox[1]), text, font=font, fill=(242, 245, 250, 255))
    return np.array(pil, dtype=np.uint8)


def read_frames_ffmpeg(path: Path, n: int, w: int, h: int) -> list[np.ndarray]:
    cmd = [
        "ffmpeg", "-v", "error",
        "-i", str(path),
        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
        "-frames:v", str(n),
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-",
    ]
    raw = subprocess.check_output(cmd)
    frame_bytes = w * h * 3
    count = len(raw) // frame_bytes
    arr = np.frombuffer(raw[: count * frame_bytes], dtype=np.uint8).reshape(count, h, w, 3)
    return [arr[i] for i in range(count)]


def main() -> None:
    font = load_font(15)
    ref_pil = Image.open(REF_PATH).convert("RGB")
    ref_tile = add_label(crop_resize_pil(ref_pil, TILE_W, TILE_H), "TARGET  01_sundsvall_stenstan_LOCKED", font)

    frames_a = read_frames_ffmpeg(EXP_A, N_FRAMES, TILE_W, TILE_H)
    frames_b = read_frames_ffmpeg(EXP_B, N_FRAMES, TILE_W, TILE_H)
    frames_c = read_frames_ffmpeg(EXP_C, N_FRAMES, TILE_W, TILE_H)
    n = min(len(frames_a), len(frames_b), len(frames_c))

    grid_w, grid_h = TILE_W * 2, TILE_H * 2
    out_mp4 = OUT_DIR / "comparison_grid.mp4"
    out_png = OUT_DIR / "comparison_frame.png"

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{grid_w}x{grid_h}", "-r", str(FPS),
        "-i", "-",
        "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    for i in range(n):
        ta = add_label(frames_a[i], f"Exp A  Three.js -> PixRenderer (ref, 0.85)  f{i:02d}", font)
        tb = add_label(frames_b[i], f"Exp B  Blender -> PixRenderer (ref, 0.85)  f{i:02d}", font)
        tc = add_label(frames_c[i], f"Exp C  Three.js -> PixRenderer (first-frame, 0.72)  f{i:02d}", font)

        top = np.concatenate([ref_tile, ta], axis=1)
        bot = np.concatenate([tb, tc], axis=1)
        grid = np.concatenate([top, bot], axis=0)
        proc.stdin.write(grid.tobytes())

        if i == MID_FRAME:
            Image.fromarray(grid).save(out_png)
        if i == 0:
            Image.fromarray(frames_c[i]).save(OUT_DIR / "expC_f00.png")
        if i == MID_FRAME:
            Image.fromarray(frames_c[i]).save(OUT_DIR / "expC_mid.png")

    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg exited with {rc}")

    print(f"Wrote {out_mp4} ({n} frames, {grid_w}x{grid_h}) and {out_png}")


if __name__ == "__main__":
    main()
