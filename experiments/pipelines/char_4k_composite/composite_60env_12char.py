#!/usr/bin/env python3
"""Hybrid 60 fps Environment + 12 fps Anime Character Compositor (CPU-only).

Demonstrates classic mixed-cadence anime filmmaking with zero GPU contention:
  - Background layer @ smooth 60 fps: sub-pixel camera push/pan across a plate
    (or native 4K60 Blender MP4 via --bg-video), soft cinematic DoF blur,
    cool blue-slate atmospheric tint, and live 60 fps slanted rain streaks.
  - Foreground character layer @ classic 12 fps (anime on 5s @ 60 fps):
    silhouette-masked character plate with warm-key / cool-rain-rim matching,
    stepped breathing oscillation, natural blink timing, and Rhubarb lip-sync.
  - Post finish: lightweight film grain, cinematic vignette, and optional
    minimal cadence telemetry badge.
  - Audio: dialogue WAV muxed with a soft padded room-tone / rain tail.

Streams raw RGB24 directly to FFmpeg stdin so disk usage is zero and RAM stays
low even at 3840x2160.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE = Path("/run/media/simon/Dunderdisken/Programmering/Anime")
DEFAULT_BG = (
    BASE
    / "projects/002_sundsvall_future/references/final_bible/02_sundsvall_stora_torget_LOCKED.jpg"
)
DEFAULT_CHAR = (
    BASE
    / "projects/002_sundsvall_future/references/final_bible/00_protagonist_human_swedish_man.jpg"
)
DEFAULT_CUES = (
    BASE / "experiments/pipelines/char_2d_rig/act4_c1_mouth_cues.json"
)
DEFAULT_AUDIO = (
    BASE
    / "projects/002_sundsvall_future/audio/voices/act4_c1_welcome.wav"
)

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_MP4 = HERE / "hybrid_60env_12char_demo.mp4"
DEFAULT_PREVIEW = HERE / "hybrid_preview.png"

# Measured facial anchors on 00_protagonist_human_swedish_man.jpg (1344x756)
MOUTH_CENTER = (652, 349)
MOUTH_WIDTH = 56
MOUTH_ANGLE_DEG = 3.5

LEFT_EYE_BOX = (588, 236, 628, 260)   # viewer's left eye
RIGHT_EYE_BOX = (671, 235, 725, 260)  # viewer's right eye

# Clean silhouette polygon around the protagonist in 1344x756 plate coordinates
# (excludes beige wall, painting, brown couch, and red curtain).
PROTAG_SILHOUETTE: list[tuple[int, int]] = [
    # Left sleeve/arm outer edge
    (318, 756),
    (352, 700),
    (392, 646),
    (428, 586),
    (458, 526),
    (484, 480),
    (508, 452),
    (536, 434),
    (568, 420),
    (600, 404),
    (622, 396),
    # Left jawline / cheek (hugging ink line tightly)
    (610, 384),
    (594, 356),
    (584, 318),
    (574, 276),
    (572, 240),
    # Left side messy hair tufts
    (556, 224),
    (564, 200),
    (548, 182),
    (560, 152),
    (556, 128),
    (576, 118),
    (596, 92),
    (620, 76),
    (652, 66),
    (684, 62),
    (718, 56),
    (742, 64),
    (766, 72),
    (792, 88),
    (814, 116),
    (832, 148),
    (840, 184),
    (856, 206),
    (842, 224),
    (844, 250),
    (828, 276),
    (818, 304),
    (812, 326),
    (798, 344),
    (798, 360),
    # Back of collar / right shoulder
    (814, 378),
    (834, 404),
    (866, 422),
    (910, 442),
    (948, 466),
    (976, 502),
    (1000, 558),
    (1020, 626),
    (1036, 694),
    (1048, 756),
]

INK_COLOR = (28, 22, 19, 255)
CAVITY_DARK = (58, 26, 24, 255)
TONGUE_COLOR = (168, 86, 78, 255)
TEETH_COLOR = (232, 222, 204, 255)

CUE_LABELS = {
    "A": "A · closed (P/B/M)",
    "B": "B · teeth (K/S/T/EE)",
    "C": "C · open (EH/AE)",
    "D": "D · wide (AA)",
    "E": "E · round (AO/ER)",
    "F": "F · pucker (UW/OW)",
    "G": "G · lip (F/V)",
    "H": "H · tongue (L)",
    "X": "X · rest",
}

# Blink intervals (seconds): (start, peak_start, peak_end, end)
BLINK_WINDOWS = [
    (0.84, 0.91, 0.99, 1.07),
    (2.30, 2.37, 2.45, 2.53),
]


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def parse_res(res: str) -> tuple[int, int]:
    parts = res.lower().split("x")
    if len(parts) != 2:
        raise ValueError(f"Invalid --res '{res}', expected WxH (e.g. 1920x1080)")
    w, h = int(parts[0]), int(parts[1])
    if w <= 0 or h <= 0 or w % 2 != 0 or h % 2 != 0:
        raise ValueError(f"Resolution must be positive even integers, got {w}x{h}")
    return w, h


def smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def get_cue_at(cues: list[dict], t: float) -> str:
    for c in cues:
        if c["start"] <= t < c["end"]:
            return c["value"]
    return "X"


def get_blink_amount(t: float) -> float:
    """Return eyelid closure in [0.0, 1.0]."""
    for start, p0, p1, end in BLINK_WINDOWS:
        if start <= t <= end:
            if t < p0:
                return smoothstep((t - start) / max(1e-4, p0 - start))
            if t <= p1:
                return 1.0
            return 1.0 - smoothstep((t - p1) / max(1e-4, end - p1))
    return 0.0


def build_padded_audio(src_wav: Path, out_wav: Path, total_duration: float) -> None:
    """Pad dialogue WAV with subtle soft rain/room-tone tail to total_duration."""
    with wave.open(str(src_wav), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())

    if sw != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got sample width {sw}")
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        samples = samples.reshape(-1, ch).mean(axis=1)

    target_n = int(round(total_duration * sr))
    rng = np.random.default_rng(42)

    # Gentle low-pass filtered rain/room tone (-40 dBFS) across full clip
    noise = rng.standard_normal(target_n).astype(np.float32)
    kernel = np.hanning(19).astype(np.float32)
    kernel /= kernel.sum()
    room_tone = np.convolve(noise, kernel, mode="same") * 0.018

    # Smooth fade-out on the last 0.25 s
    fade_n = min(target_n, int(0.25 * sr))
    if fade_n > 0:
        room_tone[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    mixed = room_tone.copy()
    copy_n = min(target_n, samples.shape[0])
    mixed[:copy_n] += samples[:copy_n]
    mixed = np.clip(mixed, -0.99, 0.99)
    pcm = (mixed * 32767.0).astype(np.int16)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def sample_skin_color(plate: Image.Image) -> tuple[int, int, int]:
    arr = np.asarray(plate.convert("RGB"), dtype=np.float32)
    cx, cy = MOUTH_CENTER
    patches = [
        arr[cy - 20 : cy - 11, cx - 22 : cx + 22],
        arr[cy + 14 : cy + 20, cx - 16 : cx + 16],
    ]
    pixels = np.concatenate([p.reshape(-1, 3) for p in patches], axis=0)
    med = np.median(pixels, axis=0)
    return (int(med[0]), int(med[1]), int(med[2]))


def draw_mouth_shape(shape: str, w: int, h: int, skin_rgb: tuple[int, int, int]) -> Image.Image:
    """Cel-shaded anime mouth overlay (2x supersampled RGBA)."""
    ss = 2
    cw, ch = w * ss, h * ss
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    cx, cy = cw / 2.0, ch / 2.0

    # Feathered skin patch to cover underlying static mouth cleanly
    patch = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patch)
    pd.ellipse([cx - 33 * ss, cy - 10 * ss, cx + 33 * ss, cy + 10 * ss], fill=(*skin_rgb, 248))
    patch = patch.filter(ImageFilter.GaussianBlur(radius=2.8 * ss))
    img = Image.alpha_composite(img, patch)
    d = ImageDraw.Draw(img)

    lw = max(2, int(2.2 * ss))

    if shape == "A":
        d.line([(cx - 24 * ss, cy), (cx + 24 * ss, cy)], fill=INK_COLOR, width=lw + 1)
    elif shape == "B":
        box = [cx - 25 * ss, cy - 5 * ss, cx + 25 * ss, cy + 6 * ss]
        d.rounded_rectangle(box, radius=3 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 21 * ss, cy - 3.5 * ss, cx + 21 * ss, cy + 0.5 * ss], fill=TEETH_COLOR)
        d.line([(cx - 20 * ss, cy + 0.5 * ss), (cx + 20 * ss, cy + 0.5 * ss)], fill=(120, 95, 85, 190), width=max(1, ss))
    elif shape == "C":
        box = [cx - 22 * ss, cy - 7 * ss, cx + 22 * ss, cy + 10 * ss]
        d.rounded_rectangle(box, radius=6 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 18 * ss, cy - 5.5 * ss, cx + 18 * ss, cy - 0.5 * ss], fill=TEETH_COLOR)
        d.chord([cx - 13 * ss, cy + 1 * ss, cx + 13 * ss, cy + 14 * ss], 180, 360, fill=TONGUE_COLOR)
        d.rounded_rectangle(box, radius=6 * ss, outline=INK_COLOR, width=lw)
    elif shape == "D":
        box = [cx - 23 * ss, cy - 8 * ss, cx + 23 * ss, cy + 14 * ss]
        d.rounded_rectangle(box, radius=8 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 18 * ss, cy - 6.5 * ss, cx + 18 * ss, cy - 1 * ss], fill=TEETH_COLOR)
        d.chord([cx - 14 * ss, cy + 3 * ss, cx + 14 * ss, cy + 18 * ss], 180, 360, fill=TONGUE_COLOR)
        d.rounded_rectangle(box, radius=8 * ss, outline=INK_COLOR, width=lw)
    elif shape == "E":
        box = [cx - 16 * ss, cy - 8 * ss, cx + 16 * ss, cy + 11 * ss]
        d.ellipse(box, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.chord([cx - 10 * ss, cy + 2 * ss, cx + 10 * ss, cy + 13 * ss], 180, 360, fill=TONGUE_COLOR)
        d.ellipse(box, outline=INK_COLOR, width=lw)
    elif shape == "F":
        box = [cx - 11 * ss, cy - 7 * ss, cx + 11 * ss, cy + 9 * ss]
        d.ellipse(box, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.ellipse([cx - 6 * ss, cy + 1 * ss, cx + 6 * ss, cy + 7 * ss], fill=TONGUE_COLOR)
    elif shape == "G":
        box = [cx - 23 * ss, cy - 4 * ss, cx + 23 * ss, cy + 6 * ss]
        d.rounded_rectangle(box, radius=3 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.rectangle([cx - 20 * ss, cy - 2.5 * ss, cx + 20 * ss, cy + 2.0 * ss], fill=TEETH_COLOR)
    elif shape == "H":
        box = [cx - 22 * ss, cy - 6 * ss, cx + 22 * ss, cy + 9 * ss]
        d.rounded_rectangle(box, radius=5 * ss, fill=CAVITY_DARK, outline=INK_COLOR, width=lw)
        d.chord([cx - 12 * ss, cy - 1 * ss, cx + 12 * ss, cy + 12 * ss], 180, 360, fill=TONGUE_COLOR)
        d.rounded_rectangle(box, radius=5 * ss, outline=INK_COLOR, width=lw)
    else:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))

    return img.resize((w, h), Image.Resampling.LANCZOS)


def apply_blink(char_img: Image.Image, amount: float, skin_rgb: tuple[int, int, int]) -> Image.Image:
    """Paint soft cel-shaded blinking eyelids onto a copy of the character plate."""
    if amount <= 0.02:
        return char_img
    out = char_img.copy()
    lid = Image.new("RGBA", out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lid)

    # Slightly darker eyelid skin tone matches upper-eye shadow
    lid_skin = (
        max(0, int(skin_rgb[0] * 0.88)),
        max(0, int(skin_rgb[1] * 0.84)),
        max(0, int(skin_rgb[2] * 0.80)),
        255,
    )
    lash_col = (30, 24, 21, 255)

    for box, curve_y in [(LEFT_EYE_BOX, 251), (RIGHT_EYE_BOX, 250)]:
        x0, y0, x1, y1 = box
        h = y1 - y0
        drop = y0 + h * amount
        # Smooth upper eyelid cover
        d.ellipse([x0 - 2, y0 - 4, x1 + 2, drop + 3], fill=lid_skin)
        # Keep lower edge clean when fully closed
        if amount >= 0.85:
            d.ellipse([x0 - 2, y0 - 3, x1 + 2, y1 + 1], fill=lid_skin)
            cy = int(round(curve_y + 1))
            d.arc([x0, cy - 8, x1, cy + 5], start=10, end=170, fill=lash_col, width=3)
        else:
            d.arc([x0 - 1, y0 - 2, x1 + 1, drop + 4], start=190, end=350, fill=lash_col, width=2)

    # Soft mask feathering strictly around eye sockets
    mask = Image.new("L", out.size, 0)
    md = ImageDraw.Draw(mask)
    for x0, y0, x1, y1 in (LEFT_EYE_BOX, RIGHT_EYE_BOX):
        md.ellipse([x0 - 3, y0 - 4, x1 + 3, y1 + 3], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=1.8))

    out.paste(lid, (0, 0), Image.composite(lid.split()[3], Image.new("L", out.size, 0), mask))
    return out


def build_character_assets(char_path: Path) -> tuple[Image.Image, Image.Image, dict[str, Image.Image], tuple[int, int, int]]:
    """Load protagonist plate, build clean silhouette mask + cool-rain rim/grade."""
    plate = Image.open(char_path).convert("RGB")
    skin_rgb = sample_skin_color(plate)

    # Pre-render mouth shapes aligned to plate resolution
    mouth_cache: dict[str, Image.Image] = {}
    for code in CUE_LABELS:
        m = draw_mouth_shape(code, 96, 52, skin_rgb)
        mouth_cache[code] = m.rotate(MOUTH_ANGLE_DEG, resample=Image.Resampling.BICUBIC, expand=True)

    # Clean anti-aliased silhouette alpha mask
    mask = Image.new("L", plate.size, 0)
    md = ImageDraw.Draw(mask)
    md.polygon(PROTAG_SILHOUETTE, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=1.6))

    # Color match: subtle cool blue-slate ambient rain grade on character plate
    arr = np.asarray(plate, dtype=np.float32) / 255.0
    # Slight desaturation + cool shadows + preserved warm skin midtones
    luma = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    desat = arr * 0.88 + luma[..., None] * 0.12
    # Shadow tint (cool blue-slate), highlight tint (subtle warm streetlamp key)
    shadow_w = np.clip(1.0 - luma * 1.35, 0.0, 1.0)[..., None]
    high_w = np.clip((luma - 0.35) * 1.15, 0.0, 1.0)[..., None]
    graded = (
        desat * np.array([0.90, 0.94, 1.02], dtype=np.float32)
        + shadow_w * np.array([-0.02, 0.00, 0.04], dtype=np.float32)
        + high_w * np.array([0.04, 0.02, -0.02], dtype=np.float32)
    )
    graded_u8 = (np.clip(graded, 0.0, 1.0) * 255.0).astype(np.uint8)
    char_rgba = Image.fromarray(graded_u8, mode="RGB").convert("RGBA")
    char_rgba.putalpha(mask)

    return char_rgba, mask, mouth_cache, skin_rgb


def add_rim_glow(char_rgba: Image.Image, rim_rgb: tuple[int, int, int] = (145, 200, 245)) -> Image.Image:
    """Add delicate cool rain rim light along upper/outer character silhouette."""
    alpha = char_rgba.split()[3]
    # Inner edge = alpha - eroded alpha (approximated via offset blur difference)
    shifted = Image.new("L", alpha.size, 0)
    shifted.paste(alpha, (4, 3))
    arr_a = np.asarray(alpha, dtype=np.float32) / 255.0
    arr_s = np.asarray(shifted.filter(ImageFilter.GaussianBlur(radius=3.5)), dtype=np.float32) / 255.0
    rim_mask = np.clip((arr_a - arr_s) * 2.1, 0.0, 1.0) * arr_a

    # Keep rim stronger on upper-left facing the stormy sky (subtle cool edge)
    h, w = arr_a.shape
    yy = np.linspace(1.0, 0.20, h, dtype=np.float32)[:, None]
    rim_mask = np.clip(rim_mask * yy * 0.40, 0.0, 1.0)

    rgb = np.asarray(char_rgba.convert("RGB"), dtype=np.float32)
    rim_col = np.array(rim_rgb, dtype=np.float32)[None, None, :]
    out_rgb = np.clip(rgb + rim_mask[..., None] * (rim_col - rgb * 0.35), 0.0, 255.0).astype(np.uint8)
    out = Image.fromarray(out_rgb, mode="RGB").convert("RGBA")
    out.putalpha(alpha)
    return out


def prepare_background_overscan(bg_path: Path, out_w: int, out_h: int) -> Image.Image:
    """Upscale background with 1.14x overscan + cinematic DoF blur + cool slate grade."""
    src = Image.open(bg_path).convert("RGB")
    overscan = 1.14
    ow = int(round(out_w * overscan))
    oh = int(round(out_h * overscan))
    bg = src.resize((ow, oh), Image.Resampling.LANCZOS)

    # Soft DoF blur scaled to output height
    blur_r = max(1.2, 2.4 * (out_h / 1080.0))
    bg = bg.filter(ImageFilter.GaussianBlur(radius=blur_r))

    # Cool blue-slate atmospheric rain tint + slight contrast trim so foreground pops
    arr = np.asarray(bg, dtype=np.float32) / 255.0
    arr = arr * np.array([0.80, 0.87, 0.99], dtype=np.float32) + np.array([0.00, 0.015, 0.04], dtype=np.float32)
    # Softly pull brightness down ~8% so protagonist reads clearly
    arr = np.clip(arr * 0.92, 0.0, 1.0)
    return Image.fromarray((arr * 255.0).astype(np.uint8), mode="RGB")


def build_rain_state(n_far: int = 190, n_near: int = 85, seed: int = 1337):
    rng = np.random.default_rng(seed)
    far = {
        "x": rng.uniform(0.0, 1.0, n_far).astype(np.float32),
        "y": rng.uniform(0.0, 1.0, n_far).astype(np.float32),
        "speed": rng.uniform(0.95, 1.45, n_far).astype(np.float32),
        "len": rng.uniform(0.025, 0.048, n_far).astype(np.float32),
        "alpha": rng.uniform(36, 72, n_far).astype(np.float32),
    }
    near = {
        "x": rng.uniform(0.0, 1.0, n_near).astype(np.float32),
        "y": rng.uniform(0.0, 1.0, n_near).astype(np.float32),
        "speed": rng.uniform(1.65, 2.40, n_near).astype(np.float32),
        "len": rng.uniform(0.055, 0.095, n_near).astype(np.float32),
        "alpha": rng.uniform(62, 118, n_near).astype(np.float32),
    }
    return far, near


def render_rain_overlay(
    out_w: int,
    out_h: int,
    t: float,
    layer: dict,
    line_scale: float = 1.0,
) -> Image.Image:
    """Live 60 fps slanted rain streaks (smooth sub-pixel motion every frame)."""
    rain = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    if len(layer["x"]) == 0:
        return rain
    d = ImageDraw.Draw(rain)
    wind = -0.22  # slant angle: rain falls down-left
    scale = out_h / 1080.0
    width = max(1, int(round(line_scale * scale)))

    ys = (layer["y"] + t * layer["speed"]) % 1.15 - 0.075
    xs = (layer["x"] + t * layer["speed"] * wind) % 1.15 - 0.075
    for x, y, ln, al in zip(xs, ys, layer["len"], layer["alpha"]):
        x0 = float(x * out_w)
        y0 = float(y * out_h)
        x1 = x0 + float(ln * out_h * wind)
        y1 = y0 + float(ln * out_h)
        d.line([(x0, y0), (x1, y1)], fill=(205, 224, 248, int(al)), width=width)
    return rain


def build_vignette(out_w: int, out_h: int) -> np.ndarray:
    """Return float32 (H, W, 1) cinematic vignette multiplier."""
    yy = np.linspace(-1.0, 1.0, out_h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, out_w, dtype=np.float32)[None, :]
    r2 = xx * xx * 0.85 + yy * yy * 1.05
    vig = np.clip(1.0 - 0.34 * np.clip(r2 - 0.18, 0.0, 1.4), 0.58, 1.0)
    return vig[..., None]


def build_grain_tile(size: int = 512, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.standard_normal((size, size)).astype(np.float32) * 0.011


def draw_hud(
    img: Image.Image,
    out_w: int,
    out_h: int,
    frame_idx: int,
    char_idx: int,
    hold_n: int,
    t: float,
    duration: float,
    cue: str,
    blinking: bool,
    fps: int,
    char_fps: int,
) -> Image.Image:
    """Minimal, crisp corner telemetry badge showing mixed 60/12 cadence."""
    scale = out_h / 1080.0
    pad = int(28 * scale)
    f_title = load_font(max(12, int(20 * scale)), bold=True)
    f_sub = load_font(max(10, int(15 * scale)), bold=False)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    bw = int(490 * scale)
    bh = int(98 * scale)
    x0, y0 = pad, pad
    d.rounded_rectangle(
        [x0, y0, x0 + bw, y0 + bh],
        radius=int(10 * scale),
        fill=(10, 16, 26, 178),
        outline=(110, 155, 200, 110),
        width=max(1, int(1.5 * scale)),
    )

    tx = x0 + int(16 * scale)
    d.text((tx, y0 + int(12 * scale)), f"ENV  {fps} fps  ·  live camera & rain", font=f_title, fill=(140, 215, 255, 245))
    d.text(
        (tx, y0 + int(40 * scale)),
        f"CHAR {char_fps} fps  ·  cel #{char_idx:02d} (hold {frame_idx % hold_n + 1}/{hold_n}f)",
        font=f_sub,
        fill=(255, 214, 138, 240),
    )
    cue_txt = CUE_LABELS.get(cue, cue)
    blink_txt = " · BLINK" if blinking else ""
    d.text(
        (tx, y0 + int(64 * scale)),
        f"f{frame_idx:03d}  {t:04.2f}s/{duration:04.2f}s  ·  {cue_txt}{blink_txt}",
        font=f_sub,
        fill=(205, 218, 232, 230),
    )

    # Subtle bottom timeline progress bar
    bar_y = out_h - int(18 * scale)
    bar_x0, bar_x1 = pad, out_w - pad
    prog = max(0.0, min(1.0, t / max(1e-4, duration)))
    d.line([(bar_x0, bar_y), (bar_x1, bar_y)], fill=(180, 200, 225, 65), width=max(2, int(3 * scale)))
    d.line(
        [(bar_x0, bar_y), (bar_x0 + (bar_x1 - bar_x0) * prog, bar_y)],
        fill=(135, 210, 255, 215),
        width=max(2, int(3 * scale)),
    )

    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def compose_character_cel(
    base_char: Image.Image,
    mouth_cache: dict[str, Image.Image],
    skin_rgb: tuple[int, int, int],
    cue: str,
    blink_amount: float,
    char_t: float,
    target_h: int,
) -> Image.Image:
    """Render one stepped 12 fps character cel (blink + lip-sync + scale)."""
    cel = apply_blink(base_char, blink_amount, skin_rgb).copy()
    if cue != "X" and cue in mouth_cache:
        m = mouth_cache[cue]
        mx = int(round(MOUTH_CENTER[0] - m.width / 2.0))
        my = int(round(MOUTH_CENTER[1] - m.height / 2.0))
        cel.alpha_composite(m, dest=(mx, my))

    # Gentle breathing scale stepped at 12 fps
    breath_scale = 1.0 + 0.008 * math.sin(2.0 * math.pi * char_t * 0.42)
    h = int(round(target_h * breath_scale))
    w = int(round(cel.width * (h / cel.height)))
    return cel.resize((w, h), Image.Resampling.LANCZOS)


def make_preview_sheet(tiles: list[tuple[str, Image.Image]], out_path: Path) -> None:
    """Save a crisp 1920x1080 hero + 4-tile cadence/expression preview PNG."""
    sheet_w, sheet_h = 1920, 1080
    sheet = Image.new("RGB", (sheet_w, sheet_h), (10, 14, 22))
    d = ImageDraw.Draw(sheet)

    hero_label, hero_img = tiles[0]
    hero_h = 748
    hero_w = int(round(hero_img.width * (hero_h / hero_img.height)))
    hero = hero_img.resize((hero_w, hero_h), Image.Resampling.LANCZOS)
    hx = (sheet_w - hero_w) // 2
    sheet.paste(hero, (hx, 18))

    # Subtle divider caption
    f_cap = load_font(18, bold=True)
    d.text((28, 774), "KEY MOMENTS  ·  60 fps live rain & camera push  +  12 fps stepped anime character (on 5s)", font=f_cap, fill=(180, 212, 240))

    # Bottom 4 tiles
    gap = 18
    tw = (sheet_w - 2 * 24 - 3 * gap) // 4
    th = int(round(tw * 9 / 16))
    y_tile = 804
    f_tile = load_font(14, bold=False)

    for i, (label, img) in enumerate(tiles[1:5]):
        x = 24 + i * (tw + gap)
        tile = img.resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x, y_tile))
        d.rectangle([x, y_tile, x + tw, y_tile + th], outline=(95, 135, 175), width=1)
        d.text((x + 4, y_tile + th + 4), label, font=f_tile, fill=(215, 225, 238))

    sheet.save(out_path, optimize=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Hybrid 60fps env + 12fps anime character compositor")
    ap.add_argument("--bg", type=Path, default=DEFAULT_BG)
    ap.add_argument("--char", type=Path, default=DEFAULT_CHAR)
    ap.add_argument("--cues", type=Path, default=DEFAULT_CUES)
    ap.add_argument("--audio", type=Path, default=DEFAULT_AUDIO)
    ap.add_argument("--res", type=str, default="1920x1080")
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--char-fps", type=int, default=12)
    ap.add_argument("--duration", type=float, default=3.0)
    ap.add_argument("--crf", type=int, default=20)
    ap.add_argument("--preset", type=str, default="medium")
    ap.add_argument("--no-hud", action="store_true")
    ap.add_argument("--out-mp4", type=Path, default=DEFAULT_OUT_MP4)
    ap.add_argument("--out-preview", type=Path, default=DEFAULT_PREVIEW)
    args = ap.parse_args()

    out_w, out_h = parse_res(args.res)
    if args.fps % args.char_fps != 0:
        raise ValueError(f"--fps ({args.fps}) must be divisible by --char-fps ({args.char_fps})")
    hold_n = args.fps // args.char_fps
    n_frames = int(round(args.duration * args.fps))

    t0 = time.perf_counter()
    print(f"[composite] {out_w}x{out_h} @ {args.fps} fps env / {args.char_fps} fps char (on {hold_n}s), {args.duration:.2f}s ({n_frames} frames)")

    cues_data = json.loads(args.cues.read_text(encoding="utf-8"))
    cues = cues_data["mouthCues"]

    args.out_mp4.parent.mkdir(parents=True, exist_ok=True)
    args.out_preview.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="hybrid_comp_") as td:
        padded_wav = Path(td) / "padded.wav"
        build_padded_audio(args.audio, padded_wav, args.duration)

        # Precompute static assets once (keeps RAM light and per-frame CPU fast)
        bg_over = prepare_background_overscan(args.bg, out_w, out_h)
        bg_ow, bg_oh = bg_over.size

        raw_char, _, mouth_cache, skin_rgb = build_character_assets(args.char)
        base_char = add_rim_glow(raw_char)

        far_rain, near_rain = build_rain_state()
        vig = build_vignette(out_w, out_h)
        grain_tile = build_grain_tile(size=512)
        g_tile_h = grain_tile.shape[0]

        # Target character height (~94% of frame height for cinematic medium close-up)
        char_target_h = int(round(out_h * 0.94))

        ffmpeg_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{out_w}x{out_h}", "-r", str(args.fps),
            "-i", "-",
            "-i", str(padded_wav),
            "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-shortest",
            str(args.out_mp4),
        ]
        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        cached_char_idx = -1
        cached_cel: Image.Image | None = None
        cached_cue = "X"
        cached_blinking = False
        cached_dy = 0.0

        # Capture moments for hybrid_preview.png
        hero_frame_idx = int(round(0.34 * args.fps))  # char_idx=4 (0.333s) -> cue C
        preview_targets = {
            hero_frame_idx: "t=0.34s · cue C (talking)",
            int(round(0.94 * args.fps)): "t=0.94s · cue X (blink peak)",
            int(round(1.48 * args.fps)): "t=1.48s · cue F (puckered)",
            int(round(2.40 * args.fps)): "t=2.40s · tail rain + blink",
        }
        captured: dict[int, Image.Image] = {}

        t_render = time.perf_counter()
        for i in range(n_frames):
            t = i / args.fps
            u = i / max(1, n_frames - 1)
            ease = smoothstep(u)

            # 1) Smooth 60 fps sub-pixel camera push-in + gentle horizontal pan
            zoom = 1.0 + 0.075 * ease
            crop_w = bg_ow / (1.14 * zoom)
            crop_h = bg_oh / (1.14 * zoom)
            max_dx = bg_ow - crop_w
            max_dy = bg_oh - crop_h
            cx = max_dx * (0.28 + 0.44 * ease)
            cy = max_dy * (0.45 - 0.14 * ease)
            bg_frame = bg_over.transform(
                (out_w, out_h),
                Image.Transform.EXTENT,
                (cx, cy, cx + crop_w, cy + crop_h),
                resample=Image.Resampling.BILINEAR,
            ).convert("RGBA")

            # 2) Subtle far rain behind character
            bg_frame.alpha_composite(render_rain_overlay(out_w, out_h, t, far_rain, line_scale=1.0))

            # 3) Stepped 12 fps character layer (updates strictly every hold_n frames!)
            char_idx = i // hold_n
            if char_idx != cached_char_idx:
                cached_char_idx = char_idx
                char_t = char_idx / args.char_fps
                cached_cue = get_cue_at(cues, char_t)
                blink_amt = get_blink_amount(char_t)
                cached_blinking = blink_amt > 0.25
                cached_cel = compose_character_cel(
                    base_char, mouth_cache, skin_rgb, cached_cue, blink_amt, char_t, char_target_h
                )
                cached_dy = math.sin(2.0 * math.pi * char_t * 0.42) * (5.5 * (out_h / 1080.0))

            assert cached_cel is not None
            # Place protagonist cleanly on lower-left-of-center rule-of-thirds
            char_x = int(round(out_w * 0.34 - cached_cel.width * 0.50))
            char_y = int(round(out_h - cached_cel.height + (16 * (out_h / 1080.0)) + cached_dy))
            bg_frame.alpha_composite(cached_cel, dest=(char_x, char_y))

            # 4) Near 60 fps rain streaks passing in front of character for depth
            bg_frame.alpha_composite(render_rain_overlay(out_w, out_h, t, near_rain, line_scale=1.8))

            # 5) Lightweight 35mm film grain + vignette (numpy vectorized)
            rgb = np.asarray(bg_frame.convert("RGB"), dtype=np.float32) / 255.0
            rgb *= vig
            ox = (i * 73) % g_tile_h
            oy = (i * 137) % g_tile_h
            rolled = np.roll(np.roll(grain_tile, ox, axis=1), oy, axis=0)
            # Tile 512x512 across frame via fast indexing
            gy = np.arange(out_h) % g_tile_h
            gx = np.arange(out_w) % g_tile_h
            rgb += rolled[np.ix_(gy, gx)][..., None]
            frame = Image.fromarray((np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB")

            if not args.no_hud:
                frame = draw_hud(
                    frame, out_w, out_h, i, char_idx, hold_n, t, args.duration,
                    cached_cue, cached_blinking, args.fps, args.char_fps,
                )

            if i in preview_targets:
                captured[i] = frame.copy()

            proc.stdin.write(frame.tobytes())

        proc.stdin.close()
        rc = proc.wait()
        if rc != 0:
            print(f"[error] ffmpeg exited with code {rc}", file=sys.stderr)
            return rc

    render_s = time.perf_counter() - t_render
    total_s = time.perf_counter() - t0

    # Assemble hybrid_preview.png
    tile_list = [
        ("Hero · t=0.34s · cue C (talking)", captured[hero_frame_idx]),
        ("t=0.34s · cue C (talking)", captured[hero_frame_idx]),
        ("t=0.94s · cue X (blink peak)", captured[int(round(0.94 * args.fps))]),
        ("t=1.48s · cue F (puckered)", captured[int(round(1.48 * args.fps))]),
        ("t=2.40s · tail rain + blink", captured[int(round(2.40 * args.fps))]),
    ]
    make_preview_sheet(tile_list, args.out_preview)

    mb = args.out_mp4.stat().st_size / (1024 * 1024)
    print(f"[done] {args.out_mp4} ({mb:.2f} MB)")
    print(f"[done] {args.out_preview}")
    print(f"[bench] render+encode: {render_s:.2f}s ({n_frames / render_s:.2f} fps) | total: {total_s:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
