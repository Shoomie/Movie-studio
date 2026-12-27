#!/usr/bin/env python3
"""NVIDIA Warp 2D wave-equation water ripple baker for Blender 5.3.1.

Computes physically interfering concentric raindrop ripples (and optional fountain
jets / gentle wind advection) using Warp's JIT-compiled CUDA (or CPU) kernels, then
exports a 16-bit grayscale height sequence and 8-bit tangent-space normal sequence
ready to load directly into Blender `Image Texture` (Sequence) nodes.

IMPORTANT: Run with `--device cuda` only when Cycles GPU OPTIX is NOT rendering.

Usage (from project root):
  /run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/warp/.venv/bin/python \
      warp_sim/bake_water_ripples.py --device cuda --res 512 --frames 300 --fps 30 \
      --drops-per-sec 28 --out out/warp_ripples
"""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image
import warp as wp


@wp.kernel
def _wave_step(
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
def _add_drop(
    h_curr: wp.array2d(dtype=float),
    n: int,
    cx: int,
    cy: int,
    radius: float,
    amp: float,
):
    """Stamp a smooth cosine raindrop impulse with periodic wrap."""
    i, j = wp.tid()
    dx = float(i - cx)
    dy = float(j - cy)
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


def height_to_normal_u8(h: np.ndarray, strength: float = 2.5) -> np.ndarray:
    """Convert periodic 2D height field into tangent-space RGB normal map (uint8)."""
    dh_dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5 * strength
    dh_dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5 * strength
    nx = -dh_dx
    ny = dh_dy
    nz = np.ones_like(h)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
    rgb = np.stack([(nx * inv_len) * 0.5 + 0.5, (ny * inv_len) * 0.5 + 0.5, (nz * inv_len) * 0.5 + 0.5], axis=-1)
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)


def main() -> None:
    p = argparse.ArgumentParser(description="Bake tileable Warp 2D water ripple maps for Blender.")
    p.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    p.add_argument("--res", type=int, default=512)
    p.add_argument("--frames", type=int, default=300)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--substeps", type=int, default=4)
    p.add_argument("--warmup-frames", type=int, default=60)
    p.add_argument("--drops-per-sec", type=float, default=26.0)
    p.add_argument("--wave-c", type=float, default=0.38, help="Courant number squared (keep < 0.45)")
    p.add_argument("--damping", type=float, default=0.992)
    p.add_argument("--normal-strength", type=float, default=18.0)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=Path("out/warp_ripples"))
    args = p.parse_args()

    out_h = args.out / "height"
    out_n = args.out / "normal"
    out_h.mkdir(parents=True, exist_ok=True)
    out_n.mkdir(parents=True, exist_ok=True)

    wp.init()
    dev = args.device
    n = args.res
    rng = random.Random(args.seed)

    h_prev = wp.zeros((n, n), dtype=float, device=dev)
    h_curr = wp.zeros((n, n), dtype=float, device=dev)
    h_next = wp.zeros((n, n), dtype=float, device=dev)

    drops_per_frame = args.drops_per_sec / float(args.fps)
    drop_acc = 0.0
    total_iters = args.warmup_frames + args.frames

    print(
        f"[warp] Baking {args.frames} frames ({n}x{n}, substeps={args.substeps}, "
        f"device={dev}, warmup={args.warmup_frames}) -> {args.out}"
    )

    for fi in range(total_iters):
        drop_acc += drops_per_frame
        while drop_acc >= 1.0:
            drop_acc -= 1.0
            cx = rng.randrange(n)
            cy = rng.randrange(n)
            rad = rng.uniform(max(2.5, n * 0.008), max(4.5, n * 0.016))
            amp = rng.uniform(0.35, 0.95)
            wp.launch(_add_drop, dim=(n, n), inputs=[h_curr, n, cx, cy, rad, -amp], device=dev)

        for _ in range(args.substeps):
            wp.launch(
                _wave_step,
                dim=(n, n),
                inputs=[h_prev, h_curr, h_next, n, float(args.wave_c), float(args.damping)],
                device=dev,
            )
            h_prev, h_curr, h_next = h_curr, h_next, h_prev

        if fi >= args.warmup_frames:
            frame_num = fi - args.warmup_frames + 1
            h_np = h_curr.numpy()
            # 16-bit height (0.5 = flat water)
            h_u16 = np.clip((h_np * 0.35 + 0.5) * 65535.0, 0, 65535).astype(np.uint16)
            Image.fromarray(h_u16).save(out_h / f"height_{frame_num:04d}.png")
            # 8-bit tangent-space normal
            n_u8 = height_to_normal_u8(h_np, strength=args.normal_strength)
            Image.fromarray(n_u8, mode="RGB").save(out_n / f"normal_{frame_num:04d}.png")

    print(f"[warp] Done! Saved {args.frames} height & normal maps under {args.out}")


if __name__ == "__main__":
    main()
