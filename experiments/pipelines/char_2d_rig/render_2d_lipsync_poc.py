#!/usr/bin/env python3
"""2D Anime Lip-Sync Proof-of-Concept renderer using Rhubarb cues + PIL + FFmpeg.

Renders a Sundsvall Future character plate with:
  - Pixel-aligned stylized 90s anime mouth-shape replacement driven by Rhubarb JSON cues
  - Subtle breathing scale oscillation & micro-camera drift
  - Gentle 90s anime film grain & vignette
  - On-screen phoneme cue debug HUD (active shape badge, cue timeline, waveform)
  - Cleanly muxed dialogue audio (act4_c1_welcome.wav)
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DEFAULT_PLATE = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/projects/002_sundsvall_future/"
    "references/final_bible/00_protagonist_human_swedish_man.jpg"
)
DEFAULT_AUDIO = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/projects/002_sundsvall_future/"
    "audio/voices/act4_c1_welcome.wav"
)
DEFAULT_CUES = Path(__file__).resolve().parent / "act4_c1_mouth_cues.json"
DEFAULT_OUT_MP4 = Path(__file__).resolve().parent / "char_2d_lipsync_poc.mp4"
DEFAULT_PREVIEW_PNG = Path(__file__).resolve().parent / "poc_preview.png"

# Mouth anchor measured on 00_protagonist_human_swedish_man.jpg (1344x756)
MOUTH_CENTER = (650, 351)
MOUTH_WIDTH = 56
MOUTH_ANGLE_DEG = 4.0

# Rhubarb phoneme cue descriptions
CUE_INFO = {
    "A": ("Closed (P, B, M)", (240, 170, 90)),
    "B": ("Slightly open / teeth (K, S, T, EE)", (100, 210, 240)),
    "C": ("Open vowel (EH, AE)", (90, 235, 165)),
    "D": ("Wide open (AA)", (255, 130, 120)),
    "E": ("Rounded (AO, ER)", (185, 155, 255)),
    "F": ("Puckered (UW, OW, W)", (255, 200, 85)),
    "G": ("Teeth on lip (F, V)", (130, 225, 220)),
    "H": ("Tongue behind teeth (L)", (235, 165, 210)),
    "X": ("Idle / rest", (165, 175, 190)),
}

INK_COLOR = (28, 22, 19, 255)
CAVITY_DARK = (58, 26, 24, 255)
TONGUE_COLOR = (168, 86, 78, 255)
TEETH_COLOR = (232, 222, 204, 255)


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def load_waveform_envelope(wav_path: Path, bins: int = 240) -> np.ndarray:
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
        sw = wf.getsampwidth()
        ch = wf.getnchannels()
    if sw == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        data = np.zeros(bins, dtype=np.float32)
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if data.size == 0:
        return np.zeros(bins, dtype=np.float32)
    chunks = np.array_split(np.abs(data), bins)
    env = np.array([float(c.max()) if c.size else 0.0 for c in chunks], dtype=np.float32)
    peak = float(env.max())
    if peak > 1e-6:
        env /= peak
    return env


def get_cue_at(cues: list[dict], t: float) -> str:
    for c in cues:
        if c["start"] <= t < c["end"]:
            return c["value"]
    return cues[-1]["value"] if cues else "X"


def sample_skin_color(plate: Image.Image) -> tuple[int, int, int]:
    arr = np.asarray(plate, dtype=np.float32)
    # Sample upper/lower lip surrounding skin excluding dark linework
    cx, cy = MOUTH_CENTER
    patches = [
        arr[cy - 22 : cy - 12, cx - 22 : cx + 22],
        arr[cy + 14 : cy + 20, cx - 18 : cx + 18],
    ]
    pixels = np.concatenate([p.reshape(-1, 3) for p in patches], axis=0)
    med = np.median(pixels, axis=0)
    return (int(med[0]), int(med[1]), int(med[2]))


def draw_mouth_shape(shape: str, w: int, h: int, skin_rgb: tuple[int, int, int]) -> Image.Image:
    """Draw a cel-shaded 90s anime mouth shape on an RGBA canvas (supersampled 2x)."""
    ss = 2
    cw, ch = w * ss, h * ss
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = cw / 2.0, ch / 2.0

    # Soft feathered skin patch mask only inside mouth replacement oval
    patch = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patch)
    pd.ellipse([cx - 32 * ss, cy - 11 * ss, cx + 32 * ss, cy + 12 * ss], fill=(*skin_rgb, 245))
    patch = patch.filter(ImageFilter.GaussianBlur(radius=3.0 * ss))
    img = Image.alpha_composite(img, patch)
    d = ImageDraw.Draw(img)

    lw = max(2, int(2.2 * ss))

    if shape == "A":
        # Firm closed lips (P, B, M)
        d.line([(cx - 24 * ss, cy), (cx + 24 * ss, cy)], fill=INK_COLOR, width=lw + 1)
        d.arc([cx - 10 * ss, cy + 4 * ss, cx + 10 * ss, cy + 10 * ss], 195, 345, fill=(75, 58, 48, 170), width=max(1, ss))
    elif shape == "B":
        # Slightly open with teeth (K, S, T, EE)
        box = [cx - 25 * ss, cy - 5 * ss, cx + 25 * ss, cy + 6 * ss]
        d.rounded_rectangle(box, radius=3 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 21 * ss, cy - 3.5 * ss, cx + 21 * ss, cy + 0.5 * ss], fill=TEETH_COLOR)
        d.line([(cx - 20 * ss, cy + 0.5 * ss), (cx + 20 * ss, cy + 0.5 * ss)], fill=(120, 95, 85, 190), width=max(1, ss))
    elif shape == "C":
        # Open vowel (EH, AE)
        box = [cx - 22 * ss, cy - 7 * ss, cx + 22 * ss, cy + 10 * ss]
        d.rounded_rectangle(box, radius=6 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 18 * ss, cy - 5.5 * ss, cx + 18 * ss, cy - 0.5 * ss], fill=TEETH_COLOR)
        d.chord([cx - 13 * ss, cy + 1 * ss, cx + 13 * ss, cy + 14 * ss], 180, 360, fill=TONGUE_COLOR)
        d.rounded_rectangle(box, radius=6 * ss, outline=INK_COLOR, width=lw)
    elif shape == "D":
        # Wide open (AA)
        box = [cx - 23 * ss, cy - 8 * ss, cx + 23 * ss, cy + 14 * ss]
        d.rounded_rectangle(box, radius=8 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 18 * ss, cy - 6.5 * ss, cx + 18 * ss, cy - 1 * ss], fill=TEETH_COLOR)
        d.chord([cx - 14 * ss, cy + 3 * ss, cx + 14 * ss, cy + 18 * ss], 180, 360, fill=TONGUE_COLOR)
        d.rounded_rectangle(box, radius=8 * ss, outline=INK_COLOR, width=lw)
    elif shape == "E":
        # Slightly rounded (AO, ER)
        box = [cx - 14 * ss, cy - 7 * ss, cx + 14 * ss, cy + 10 * ss]
        d.ellipse(box, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.chord([cx - 9 * ss, cy + 2 * ss, cx + 9 * ss, cy + 13 * ss], 180, 360, fill=TONGUE_COLOR)
        d.ellipse(box, outline=INK_COLOR, width=lw)
    elif shape == "F":
        # Puckered (UW, OW, W)
        box = [cx - 9 * ss, cy - 6 * ss, cx + 9 * ss, cy + 9 * ss]
        d.ellipse(box, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
    elif shape == "G":
        # Upper teeth on lower lip (F, V)
        box = [cx - 21 * ss, cy - 4 * ss, cx + 21 * ss, cy + 7 * ss]
        d.rounded_rectangle(box, radius=4 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 17 * ss, cy - 3 * ss, cx + 17 * ss, cy + 2.5 * ss], fill=TEETH_COLOR)
        d.rounded_rectangle(box, radius=4 * ss, outline=INK_COLOR, width=lw)
    elif shape == "H":
        # Tongue behind teeth (L)
        box = [cx - 21 * ss, cy - 6 * ss, cx + 21 * ss, cy + 10 * ss]
        d.rounded_rectangle(box, radius=6 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 17 * ss, cy - 4.5 * ss, cx + 17 * ss, cy - 0.5 * ss], fill=TEETH_COLOR)
        d.ellipse([cx - 10 * ss, cy - 1 * ss, cx + 10 * ss, cy + 10 * ss], fill=TONGUE_COLOR)
        d.rounded_rectangle(box, radius=6 * ss, outline=INK_COLOR, width=lw)
    else:
        # X: keep transparent so original resting mouth shows cleanly
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))

    return img.resize((w, h), Image.Resampling.LANCZOS)


def make_vignette_mask(w: int, h: int) -> np.ndarray:
    y, x = np.ogrid[:h, :w]
    nx = (x - w / 2.0) / (w / 2.0)
    ny = (y - h / 2.0) / (h / 2.0)
    r2 = nx * nx + ny * ny
    vig = 1.0 - np.clip((r2 - 0.28) * 0.42, 0.0, 0.52)
    return vig[..., None].astype(np.float32)


def draw_hud(
    frame: Image.Image,
    cue: str,
    t: float,
    duration: float,
    cues: list[dict],
    waveform: np.ndarray,
    font_lg: ImageFont.ImageFont,
    font_md: ImageFont.ImageFont,
    font_sm: ImageFont.ImageFont,
) -> Image.Image:
    w, h = frame.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    label, accent = CUE_INFO.get(cue, ("Unknown", (200, 200, 200)))

    # Top-left compact title tag
    d.rounded_rectangle([24, 20, 412, 62], radius=8, fill=(10, 14, 18, 175), outline=(90, 190, 210, 110), width=1)
    d.text((38, 29), "SUNDSVALL FUTURE  •  2D LIP-SYNC POC", fill=(215, 232, 238, 240), font=font_sm)

    # Bottom bar panel
    bar_x0, bar_y0, bar_x1, bar_y1 = 24, h - 118, w - 24, h - 20
    d.rounded_rectangle([bar_x0, bar_y0, bar_x1, bar_y1], radius=10, fill=(10, 14, 18, 190), outline=(120, 145, 160, 95), width=1)

    # Active phoneme badge
    bx0, by0, bx1, by1 = bar_x0 + 16, bar_y0 + 14, bar_x0 + 84, bar_y1 - 14
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=8, fill=(*accent, 230), outline=(255, 255, 255, 140), width=2)
    d.text((bx0 + 21, by0 + 13), cue, fill=(12, 16, 20, 255), font=font_lg)

    # Cue label & timestamp
    tx = bx1 + 18
    d.text((tx, bar_y0 + 16), f"Rhubarb Cue: {cue}  —  {label}", fill=(242, 245, 248, 245), font=font_md)
    d.text((bar_x1 - 190, bar_y0 + 18), f"t = {t:0.2f}s / {duration:0.2f}s", fill=(175, 192, 205, 230), font=font_sm)

    # Timeline segments
    tl_x0, tl_y0, tl_x1, tl_y1 = tx, bar_y0 + 48, bar_x1 - 18, bar_y0 + 70
    tl_w = tl_x1 - tl_x0
    for c in cues:
        sx = tl_x0 + (c["start"] / max(duration, 1e-6)) * tl_w
        ex = tl_x0 + (c["end"] / max(duration, 1e-6)) * tl_w
        col = CUE_INFO.get(c["value"], ("", (140, 140, 140)))[1]
        is_active = c["start"] <= t < c["end"]
        alpha = 235 if is_active else 135
        d.rectangle([sx + 1, tl_y0, max(sx + 2, ex - 1), tl_y1], fill=(*col, alpha))
        if ex - sx >= 18:
            d.text((sx + 5, tl_y0 + 3), c["value"], fill=(12, 16, 20, 245), font=font_sm)

    # Waveform strip
    wf_y0, wf_y1 = bar_y0 + 75, bar_y1 - 10
    wf_mid = (wf_y0 + wf_y1) / 2.0
    wf_amp = (wf_y1 - wf_y0) / 2.0
    n = len(waveform)
    for i, val in enumerate(waveform):
        px = tl_x0 + (i / max(n - 1, 1)) * tl_w
        amp = max(1.0, float(val) * wf_amp)
        col = (95, 220, 235, 210) if px <= tl_x0 + (t / max(duration, 1e-6)) * tl_w else (120, 140, 155, 110)
        d.line([(px, wf_mid - amp), (px, wf_mid + amp)], fill=col, width=2)

    # Playhead
    ph_x = tl_x0 + (t / max(duration, 1e-6)) * tl_w
    d.line([(ph_x, tl_y0 - 3), (ph_x, wf_y1 + 1)], fill=(255, 255, 255, 245), width=2)

    return Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")


def render_poc(
    plate_path: Path,
    cues_path: Path,
    audio_path: Path,
    out_mp4: Path,
    preview_png: Path,
    fps: int = 24,
    preview_time: float = 0.31,
) -> None:
    plate = Image.open(plate_path).convert("RGB")
    w, h = plate.size

    with open(cues_path, "r", encoding="utf-8") as f:
        cue_data = json.load(f)
    duration = float(cue_data["metadata"]["duration"])
    cues = cue_data["mouthCues"]
    n_frames = max(1, int(round(duration * fps)))

    skin_rgb = sample_skin_color(plate)
    mouth_overlays: dict[str, Image.Image] = {}
    for code in CUE_INFO:
        m = draw_mouth_shape(code, 76, 36, skin_rgb)
        mouth_overlays[code] = m.rotate(-MOUTH_ANGLE_DEG, resample=Image.Resampling.BICUBIC, expand=True)

    waveform = load_waveform_envelope(audio_path, bins=220)
    vignette = make_vignette_mask(w, h)
    rng = np.random.default_rng(42)

    font_lg = load_font(34, bold=True)
    font_md = load_font(18, bold=True)
    font_sm = load_font(14, bold=False)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    preview_png.parent.mkdir(parents=True, exist_ok=True)
    preview_idx = min(n_frames - 1, max(0, int(round(preview_time * fps))))

    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{w}x{h}",
        "-r", str(fps),
        "-i", "-",
        "-i", str(audio_path),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(out_mp4),
    ]

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    try:
        for i in range(n_frames):
            t = i / fps
            cue = get_cue_at(cues, t)

            # Composite mouth onto base plate in plate coordinate space
            base = plate.convert("RGBA")
            if cue != "X":
                m = mouth_overlays[cue]
                mx = int(round(MOUTH_CENTER[0] - m.width / 2))
                my = int(round(MOUTH_CENTER[1] - m.height / 2))
                base.alpha_composite(m, (mx, my))

            # Subtle breathing scale + micro-camera drift (90s anime camera stand feel)
            breath = 1.0 + 0.008 * math.sin(2.0 * math.pi * (t / 2.8))
            zoom = 1.025 * breath
            drift_x = 5.0 * math.sin(2.0 * math.pi * (t / 3.4) + 0.4)
            drift_y = 3.5 * math.cos(2.0 * math.pi * (t / 2.5) - 0.2) + 2.5 * math.sin(2.0 * math.pi * (t / 2.8))

            crop_w = w / zoom
            crop_h = h / zoom
            cx = (w / 2.0) + drift_x
            cy = (h / 2.0) + drift_y
            x0 = max(0.0, min(w - crop_w, cx - crop_w / 2.0))
            y0 = max(0.0, min(h - crop_h, cy - crop_h / 2.0))
            frame = base.convert("RGB").transform(
                (w, h),
                Image.Transform.EXTENT,
                (x0, y0, x0 + crop_w, y0 + crop_h),
                resample=Image.Resampling.BICUBIC,
            )

            # Gentle 90s film grain + vignette
            arr = np.asarray(frame, dtype=np.float32)
            grain = rng.normal(0.0, 2.8, size=(h, w, 1)).astype(np.float32)
            arr = np.clip((arr + grain) * vignette, 0.0, 255.0).astype(np.uint8)
            frame = Image.fromarray(arr, mode="RGB")

            # HUD overlay
            frame = draw_hud(frame, cue, t, duration, cues, waveform, font_lg, font_md, font_sm)

            if i == preview_idx:
                frame.save(preview_png)

            proc.stdin.write(frame.tobytes())

        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg failed (exit {rc}):\n{stderr}")
    finally:
        if proc.poll() is None:
            proc.kill()

    print(f"Rendered {n_frames} frames @ {fps}fps ({duration:.2f}s)")
    print(f"  MP4:     {out_mp4}")
    print(f"  Preview: {preview_png} (frame {preview_idx}, t={preview_idx/fps:.2f}s, cue={get_cue_at(cues, preview_idx/fps)})")


def main() -> int:
    ap = argparse.ArgumentParser(description="Render 2D anime lip-sync PoC using Rhubarb cues.")
    ap.add_argument("--plate", type=Path, default=DEFAULT_PLATE)
    ap.add_argument("--cues", type=Path, default=DEFAULT_CUES)
    ap.add_argument("--audio", type=Path, default=DEFAULT_AUDIO)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT_MP4)
    ap.add_argument("--preview", type=Path, default=DEFAULT_PREVIEW_PNG)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--preview-time", type=float, default=0.31)
    args = ap.parse_args()

    render_poc(
        plate_path=args.plate,
        cues_path=args.cues,
        audio_path=args.audio,
        out_mp4=args.out,
        preview_png=args.preview,
        fps=args.fps,
        preview_time=args.preview_time,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
