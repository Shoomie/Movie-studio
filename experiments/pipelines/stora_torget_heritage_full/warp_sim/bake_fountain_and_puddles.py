#!/usr/bin/env python3
"""NVIDIA Warp 2D wave-equation baker for Stora Torget Heritage v4.

Bakes two physically simulated sequences (selectable via `--mode all|puddles|fountain`):
  1. `puddles`  -> `<out_ripples>/height/height_0001.png` (16-bit PNG)
                   `<out_ripples>/normal/normal_0001.png` (8-bit tangent-space RGB PNG)
     Tileable periodic boundary conditions with interfering storm raindrop ripples
     and gentle wind drift across Stora Torget stone puddles.
  2. `fountain` -> `<out_fountain>/height/height_0001.png` (16-bit PNG)
                   `<out_fountain>/normal/normal_0001.png` (8-bit tangent-space RGB PNG)
     Circular reflective basin boundary conditions with a pulsating central jet
     emitter, 6 phase-staggered splash satellite emitters matching the fountain's
     parabolic water arcs, subtle wind drift, and ambient storm raindrops.

IMPORTANT GPU RULE: Run `--device cuda` only when Cycles GPU OPTIX is NOT rendering.

Usage (from project root):
  # Bake both sequences at 512x512, 450 frames (15s @ 30fps) on CUDA:
  /run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/warp/.venv/bin/python \
      warp_sim/bake_fountain_and_puddles.py --mode all --device cuda --res 512 --frames 450 --fps 30

  # Fast CPU smoke test:
  /run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/warp/.venv/bin/python \
      warp_sim/bake_fountain_and_puddles.py --mode all --device cpu --res 128 --frames 4
"""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image
import warp as wp


# ---------------------------------------------------------------------------
# Warp CUDA/CPU Kernels
# ---------------------------------------------------------------------------

@wp.kernel
def _wave_step_periodic(
    h_prev: wp.array2d(dtype=float),
    h_curr: wp.array2d(dtype=float),
    h_next: wp.array2d(dtype=float),
    n: int,
    c2_dt2_dx2: float,
    damping: float,
):
    """2D damped wave equation with periodic (tileable) boundary conditions."""
    i, j = wp.tid()
    im = (i - 1 + n) % n
    ip = (i + 1) % n
    jm = (j - 1 + n) % n
    jp = (j + 1) % n

    lap = h_curr[im, j] + h_curr[ip, j] + h_curr[i, jm] + h_curr[i, jp] - 4.0 * h_curr[i, j]
    val = (2.0 * h_curr[i, j] - h_prev[i, j] + c2_dt2_dx2 * lap) * damping
    h_next[i, j] = wp.clamp(val, -2.0, 2.0)


@wp.kernel
def _wave_step_circular_basin(
    h_prev: wp.array2d(dtype=float),
    h_curr: wp.array2d(dtype=float),
    h_next: wp.array2d(dtype=float),
    n: int,
    c2_dt2_dx2: float,
    damping: float,
    basin_r_px: float,
):
    """2D damped wave equation inside a circular basin with reflective stone rim."""
    i, j = wp.tid()
    half = float(n) * 0.5
    dx = float(i) - half + 0.5
    dy = float(j) - half + 0.5
    r = wp.sqrt(dx * dx + dy * dy)

    if r >= basin_r_px:
        h_next[i, j] = 0.0
        return

    im = wp.max(0, i - 1)
    ip = wp.min(n - 1, i + 1)
    jm = wp.max(0, j - 1)
    jp = wp.min(n - 1, j + 1)

    hc = h_curr[i, j]
    # Zero-gradient (Neumann) reflection approximation at basin boundary
    hm = h_curr[im, j]
    hp = h_curr[ip, j]
    hn = h_curr[i, jm]
    hs = h_curr[i, jp]

    lap = hm + hp + hn + hs - 4.0 * hc
    val = (2.0 * hc - h_prev[i, j] + c2_dt2_dx2 * lap) * damping

    # Gentle sponge taper near the very outer rim to prevent ringing instability
    rim_start = basin_r_px * 0.88
    if r > rim_start:
        t = (r - rim_start) / wp.max(1.0, basin_r_px - rim_start)
        sponge = 1.0 - 0.14 * t * t
        val = val * sponge

    h_next[i, j] = wp.clamp(val, -2.5, 2.5)


@wp.kernel
def _add_drop_periodic(
    h_curr: wp.array2d(dtype=float),
    n: int,
    cx: float,
    cy: float,
    radius: float,
    amp: float,
):
    """Stamp a smooth cosine raindrop impulse with periodic wrap."""
    i, j = wp.tid()
    dx = float(i) - cx
    dy = float(j) - cy
    half = float(n) * 0.5
    if dx > half:
        dx -= float(n)
    elif dx < -half:
        dx += float(n)
    if dy > half:
        dy -= float(n)
    elif dy < -half:
        dy += float(n)
    r = wp.sqrt(dx * dx + dy * dy)
    if r < radius:
        w = 0.5 * (1.0 + wp.cos(3.14159265 * r / radius))
        h_curr[i, j] = h_curr[i, j] + amp * w


@wp.kernel
def _add_impulse_clamped(
    h_curr: wp.array2d(dtype=float),
    n: int,
    cx: float,
    cy: float,
    radius: float,
    amp: float,
    basin_r_px: float,
):
    """Stamp a smooth cosine jet/splash impulse inside the circular basin."""
    i, j = wp.tid()
    half = float(n) * 0.5
    bx = float(i) - half + 0.5
    by = float(j) - half + 0.5
    if wp.sqrt(bx * bx + by * by) >= basin_r_px * 0.96:
        return
    dx = float(i) - cx
    dy = float(j) - cy
    r = wp.sqrt(dx * dx + dy * dy)
    if r < radius:
        w = 0.5 * (1.0 + wp.cos(3.14159265 * r / radius))
        h_curr[i, j] = h_curr[i, j] + amp * w


# ---------------------------------------------------------------------------
# Normal Map Helpers
# ---------------------------------------------------------------------------

def height_to_normal_u8(h: np.ndarray, strength: float = 18.0, periodic: bool = True) -> np.ndarray:
    """Convert 2D height field into tangent-space RGB normal map (uint8)."""
    if periodic:
        dh_dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5 * strength
        dh_dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5 * strength
    else:
        dh_dx = np.zeros_like(h)
        dh_dy = np.zeros_like(h)
        dh_dx[:, 1:-1] = (h[:, 2:] - h[:, :-2]) * 0.5 * strength
        dh_dy[1:-1, :] = (h[2:, :] - h[:-2, :]) * 0.5 * strength

    nx = -dh_dx
    ny = dh_dy
    nz = np.ones_like(h)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
    rgb = np.stack(
        [
            (nx * inv_len) * 0.5 + 0.5,
            (ny * inv_len) * 0.5 + 0.5,
            (nz * inv_len) * 0.5 + 0.5,
        ],
        axis=-1,
    )
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)


def _save_frame(h_np: np.ndarray, out_h: Path, out_n: Path, frame_num: int, normal_strength: float, periodic: bool) -> None:
    h_u16 = np.clip((h_np * 0.35 + 0.5) * 65535.0, 0, 65535).astype(np.uint16)
    Image.fromarray(h_u16).save(out_h / f"height_{frame_num:04d}.png")
    n_u8 = height_to_normal_u8(h_np, strength=normal_strength, periodic=periodic)
    Image.fromarray(n_u8, mode="RGB").save(out_n / f"normal_{frame_num:04d}.png")


# ---------------------------------------------------------------------------
# Simulation Modes
# ---------------------------------------------------------------------------

def bake_puddles(
    out_dir: Path,
    dev: str,
    n: int,
    frames: int,
    fps: int,
    substeps: int,
    warmup_frames: int,
    drops_per_sec: float,
    wave_c: float,
    damping: float,
    normal_strength: float,
    seed: int,
) -> None:
    """Bake tileable storm-puddle interfering raindrop ripples."""
    out_h = out_dir / "height"
    out_n = out_dir / "normal"
    out_h.mkdir(parents=True, exist_ok=True)
    out_n.mkdir(parents=True, exist_ok=True)

    rng = random.Random(seed)
    h_prev = wp.zeros((n, n), dtype=float, device=dev)
    h_curr = wp.zeros((n, n), dtype=float, device=dev)
    h_next = wp.zeros((n, n), dtype=float, device=dev)

    drops_per_frame = drops_per_sec / float(fps)
    drop_acc = 0.0
    total_iters = warmup_frames + frames

    print(
        f"[warp:puddles] Baking {frames} frames ({n}x{n}, substeps={substeps}, "
        f"device={dev}, warmup={warmup_frames}, drops/s={drops_per_sec}) -> {out_dir}"
    )

    for fi in range(total_iters):
        drop_acc += drops_per_frame
        while drop_acc >= 1.0:
            drop_acc -= 1.0
            cx = rng.uniform(0.0, float(n))
            cy = rng.uniform(0.0, float(n))
            rad = rng.uniform(max(2.2, n * 0.007), max(4.2, n * 0.017))
            amp = rng.uniform(0.32, 0.98)
            wp.launch(_add_drop_periodic, dim=(n, n), inputs=[h_curr, n, cx, cy, rad, -amp], device=dev)

        for _ in range(substeps):
            wp.launch(
                _wave_step_periodic,
                dim=(n, n),
                inputs=[h_prev, h_curr, h_next, n, float(wave_c), float(damping)],
                device=dev,
            )
            h_prev, h_curr, h_next = h_curr, h_next, h_prev

        if fi >= warmup_frames:
            frame_num = fi - warmup_frames + 1
            _save_frame(h_curr.numpy(), out_h, out_n, frame_num, normal_strength=normal_strength, periodic=True)

    print(f"[warp:puddles] Done! Saved {frames} height & normal maps under {out_dir}")


def bake_fountain(
    out_dir: Path,
    dev: str,
    n: int,
    frames: int,
    fps: int,
    substeps: int,
    warmup_frames: int,
    wave_c: float,
    damping: float,
    normal_strength: float,
    seed: int,
    satellites: int = 6,
) -> None:
    """Bake circular fountain basin waves with central jet + satellite splash emitters."""
    out_h = out_dir / "height"
    out_n = out_dir / "normal"
    out_h.mkdir(parents=True, exist_ok=True)
    out_n.mkdir(parents=True, exist_ok=True)

    rng = random.Random(seed + 101)
    h_prev = wp.zeros((n, n), dtype=float, device=dev)
    h_curr = wp.zeros((n, n), dtype=float, device=dev)
    h_next = wp.zeros((n, n), dtype=float, device=dev)

    half = float(n) * 0.5
    basin_r_px = float(n) * 0.475
    sat_ring_r = basin_r_px * 0.62
    total_iters = warmup_frames + frames

    print(
        f"[warp:fountain] Baking {frames} frames ({n}x{n}, substeps={substeps}, "
        f"device={dev}, warmup={warmup_frames}, satellites={satellites}) -> {out_dir}"
    )

    for fi in range(total_iters):
        t = fi / float(fps)

        # Subtle wind drift (gusts push splash landing zones slightly east-northeast)
        wind_x = math.sin(t * 0.55) * basin_r_px * 0.022 + math.cos(t * 1.3) * basin_r_px * 0.008
        wind_y = math.cos(t * 0.48) * basin_r_px * 0.018

        # 1. Pulsating central jet column / overflow crown
        jet_amp = 0.55 + 0.32 * math.sin(t * 7.2) + 0.18 * math.sin(t * 13.5 + 0.6)
        jet_rad = max(3.5, n * 0.036)
        wp.launch(
            _add_impulse_clamped,
            dim=(n, n),
            inputs=[h_curr, n, half, half, jet_rad, -jet_amp * 0.55, basin_r_px],
            device=dev,
        )

        # 2. Satellite splash emitters matching the 6 parabolic water arcs
        sat_rad = max(2.5, n * 0.022)
        for s_idx in range(satellites):
            ang = (2.0 * math.pi * s_idx / float(satellites)) + 0.04 * math.sin(t * 0.9 + s_idx)
            sx = half + math.cos(ang) * sat_ring_r + wind_x
            sy = half + math.sin(ang) * sat_ring_r + wind_y
            pulse = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 9.4 + s_idx * 1.07))
            wp.launch(
                _add_impulse_clamped,
                dim=(n, n),
                inputs=[h_curr, n, sx, sy, sat_rad, -pulse * 0.42, basin_r_px],
                device=dev,
            )

        # 3. Ambient storm raindrops falling into the fountain basin
        if rng.random() < 0.65:
            rr = basin_r_px * 0.85 * math.sqrt(rng.random())
            ra = rng.uniform(0.0, 2.0 * math.pi)
            rx = half + math.cos(ra) * rr
            ry = half + math.sin(ra) * rr
            r_rad = rng.uniform(max(1.8, n * 0.008), max(3.2, n * 0.015))
            r_amp = rng.uniform(0.28, 0.72)
            wp.launch(
                _add_impulse_clamped,
                dim=(n, n),
                inputs=[h_curr, n, rx, ry, r_rad, -r_amp, basin_r_px],
                device=dev,
            )

        for _ in range(substeps):
            wp.launch(
                _wave_step_circular_basin,
                dim=(n, n),
                inputs=[h_prev, h_curr, h_next, n, float(wave_c), float(damping), basin_r_px],
                device=dev,
            )
            h_prev, h_curr, h_next = h_curr, h_next, h_prev

        if fi >= warmup_frames:
            frame_num = fi - warmup_frames + 1
            _save_frame(h_curr.numpy(), out_h, out_n, frame_num, normal_strength=normal_strength, periodic=False)

    print(f"[warp:fountain] Done! Saved {frames} height & normal maps under {out_dir}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(description="Bake Warp puddle & fountain wave sequences for Blender 5.3.1.")
    p.add_argument("--mode", choices=("all", "puddles", "fountain"), default="all")
    p.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    p.add_argument("--res", type=int, default=512)
    p.add_argument("--frames", type=int, default=450)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--substeps", type=int, default=4)
    p.add_argument("--warmup-frames", type=int, default=90)
    p.add_argument("--drops-per-sec", type=float, default=30.0)
    p.add_argument("--wave-c", type=float, default=0.38, help="Courant number squared (keep < 0.45)")
    p.add_argument("--damping", type=float, default=0.991)
    p.add_argument("--puddle-normal-strength", type=float, default=18.0)
    p.add_argument("--fountain-normal-strength", type=float, default=20.0)
    p.add_argument("--satellites", type=int, default=6)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=Path("out"), help="Base output directory (writes warp_ripples/ & warp_fountain/)")
    args = p.parse_args()

    wp.init()

    if args.mode in ("all", "puddles"):
        puddle_out = args.out / "warp_ripples"
        bake_puddles(
            out_dir=puddle_out,
            dev=args.device,
            n=args.res,
            frames=args.frames,
            fps=args.fps,
            substeps=args.substeps,
            warmup_frames=args.warmup_frames,
            drops_per_sec=args.drops_per_sec,
            wave_c=args.wave_c,
            damping=args.damping,
            normal_strength=args.puddle_normal_strength,
            seed=args.seed,
        )

    if args.mode in ("all", "fountain"):
        fountain_out = args.out / "warp_fountain"
        bake_fountain(
            out_dir=fountain_out,
            dev=args.device,
            n=args.res,
            frames=args.frames,
            fps=args.fps,
            substeps=args.substeps,
            warmup_frames=args.warmup_frames,
            wave_c=args.wave_c,
            damping=min(args.damping, 0.986),
            normal_strength=args.fountain_normal_strength,
            seed=args.seed,
            satellites=args.satellites,
        )


if __name__ == "__main__":
    main()
