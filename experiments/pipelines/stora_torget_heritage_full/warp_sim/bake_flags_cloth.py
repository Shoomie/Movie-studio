#!/usr/bin/env python3
"""NVIDIA Warp XPBD cloth flag baker for Sundsvall Stora Torget Heritage v4.

Simulates storm-gusting rooftop flags for Hirschska huset, Holmströmska huset,
and Stadshuset using Warp JIT-compiled CUDA (or CPU) kernels with:
  - Pinned hoist edge (along the flagpole)
  - Gravity + aerodynamic pressure/drag force from a spatially varying storm wind
  - Traveling sinusoidal + turbulent multi-octave gust field synchronized to a
    shared 450-frame (15.0 s @ 30 fps) storm gust envelope
  - Deterministic Jacobi XPBD stretch, shear, and bend distance constraints
    (never explodes or inverts)

Exports:
  - `<out>/gust_envelope.json`  (shared per-frame gust strength 0..1 & wind metadata)
  - `<out>/<flag_id>.npz`       (compressed positions (F, N, 3), faces, uvs, dims)

IMPORTANT: Run with `--device cuda` only when Cycles GPU OPTIX is NOT rendering.

Usage (from project root):
  /run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/warp/.venv/bin/python \
      warp_sim/bake_flags_cloth.py --device cuda --frames 450 --fps 30 --out out/warp_flags
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import warp as wp


# Flag presets (local cloth dimensions in meters, unique phase offset per flag)
# Hoist edge is along x=0, z in [0, height]; flag flies out along +x to width.
DEFAULT_FLAGS: list[dict[str, Any]] = [
    {"id": "hirschska_south", "building": "Hirschska huset", "width": 2.35, "height": 1.46, "phase": 0.00, "gust_mul": 1.05},
    {"id": "hirschska_north", "building": "Hirschska huset", "width": 2.35, "height": 1.46, "phase": 1.15, "gust_mul": 1.00},
    {"id": "holmstromska_turret", "building": "Holmströmska huset", "width": 2.25, "height": 1.40, "phase": 2.10, "gust_mul": 1.08},
    {"id": "holmstromska_ridge_1", "building": "Holmströmska huset", "width": 2.15, "height": 1.34, "phase": 0.65, "gust_mul": 0.96},
    {"id": "holmstromska_ridge_2", "building": "Holmströmska huset", "width": 2.15, "height": 1.34, "phase": 1.80, "gust_mul": 1.02},
    {"id": "holmstromska_ridge_3", "building": "Holmströmska huset", "width": 2.15, "height": 1.34, "phase": 2.95, "gust_mul": 0.98},
    {"id": "stadshuset_center", "building": "Stadshuset", "width": 2.65, "height": 1.66, "phase": 0.40, "gust_mul": 1.10},
    {"id": "stadshuset_west", "building": "Stadshuset", "width": 2.20, "height": 1.38, "phase": 1.55, "gust_mul": 0.95},
    {"id": "stadshuset_east", "building": "Stadshuset", "width": 2.20, "height": 1.38, "phase": 2.60, "gust_mul": 1.00},
]

# Unified prevailing storm wind across Stora Torget (WNW -> ESE)
WIND_DIR_XY: tuple[float, float] = (0.94, -0.34)


def compute_gust_envelope(frames: int, fps: int) -> tuple[np.ndarray, np.ndarray]:
    """Build a dramatic, physically plausible 0..1 storm gust envelope over the clip."""
    f_idx = np.arange(frames, dtype=np.float64)
    t = f_idx / max(1.0, float(fps))
    dur = max(1.0, float(frames) / max(1.0, float(fps)))
    u = t / dur

    # Baseline brisk storm wind + 3 distinct dramatic squall gusts (peaking near mid-clip)
    g = np.full(frames, 0.34, dtype=np.float64)
    g += 0.32 * np.exp(-((u - 0.22) / 0.09) ** 2)
    g += 0.56 * np.exp(-((u - 0.50) / 0.11) ** 2)
    g += 0.40 * np.exp(-((u - 0.79) / 0.10) ** 2)
    # High-frequency turbulent buffeting
    g += 0.07 * np.sin(2.0 * math.pi * t * 0.85 + 0.3)
    g += 0.05 * np.sin(2.0 * math.pi * t * 1.93 + 1.1)
    g += 0.03 * np.sin(2.0 * math.pi * t * 3.47 + 2.4)
    gust_norm = np.clip(g, 0.12, 1.0)
    # Map normalized gust to wind speed in m/s (roughly 7.5 m/s brisk .. 21.5 m/s storm gust)
    wind_speed_ms = 6.0 + gust_norm * 15.5
    return gust_norm.astype(np.float32), wind_speed_ms.astype(np.float32)


def build_flag_grid(nx: int, ny: int, width: float, height: float):
    """Create rest vertex positions, UVs, quad faces, and spring constraint edges."""
    n_verts = nx * ny
    pos = np.zeros((n_verts, 3), dtype=np.float32)
    uv = np.zeros((n_verts, 2), dtype=np.float32)
    inv_mass = np.ones(n_verts, dtype=np.float32)

    for j in range(ny):
        v = j / float(ny - 1)
        z = v * height
        for i in range(nx):
            u = i / float(nx - 1)
            idx = j * nx + i
            # Tiny initial ripple bias so lateral waves break symmetry naturally
            y0 = 0.015 * u * math.sin(u * math.pi * 2.0 + v * 0.6)
            pos[idx] = (u * width, y0, z)
            uv[idx] = (u, v)
            if i == 0:
                inv_mass[idx] = 0.0  # Pinned hoist edge

    faces = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            b = a + 1
            c = a + nx + 1
            d = a + nx
            faces.append((a, b, c, d))
    faces_np = np.asarray(faces, dtype=np.int32)

    edges_a = []
    edges_b = []
    rest_len = []
    stiffness = []

    def add_edge(a: int, b: int, k: float) -> None:
        d = float(np.linalg.norm(pos[b] - pos[a]))
        edges_a.append(a)
        edges_b.append(b)
        rest_len.append(d)
        stiffness.append(k)

    # Structural stretch constraints (very stiff so flag never elongates)
    for j in range(ny):
        for i in range(nx):
            idx = j * nx + i
            if i + 1 < nx:
                add_edge(idx, idx + 1, 0.96)
            if j + 1 < ny:
                add_edge(idx, idx + nx, 0.96)
    # Shear diagonal constraints
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            b = a + 1
            c = a + nx + 1
            d = a + nx
            add_edge(a, c, 0.55)
            add_edge(b, d, 0.55)
    # Bend constraints (2-hop)
    for j in range(ny):
        for i in range(nx):
            idx = j * nx + i
            if i + 2 < nx:
                add_edge(idx, idx + 2, 0.28)
            if j + 2 < ny:
                add_edge(idx, idx + 2 * nx, 0.24)

    return (
        pos,
        uv,
        faces_np,
        inv_mass,
        np.asarray(edges_a, dtype=np.int32),
        np.asarray(edges_b, dtype=np.int32),
        np.asarray(rest_len, dtype=np.float32),
        np.asarray(stiffness, dtype=np.float32),
    )


@wp.kernel
def _predict_cloth(
    pos: wp.array(dtype=wp.vec3),
    pos_prev: wp.array(dtype=wp.vec3),
    vel: wp.array(dtype=wp.vec3),
    inv_mass: wp.array(dtype=float),
    dt: float,
    t: float,
    wind_speed: float,
    phase: float,
    width: float,
    height: float,
    damping: float,
):
    idx = wp.tid()
    im = inv_mass[idx]
    p = pos[idx]
    pos_prev[idx] = p
    if im <= 0.0:
        vel[idx] = wp.vec3(0.0, 0.0, 0.0)
        return

    # Normalized cloth coords (0 at hoist, 1 at fly edge)
    u = wp.clamp(p[0] / wp.max(width, 0.01), 0.0, 1.0)
    v = wp.clamp(p[2] / wp.max(height, 0.01), 0.0, 1.0)

    # Storm wind force along +X with traveling sinusoidal + turbulent cross-wind eddies
    # Amplitude grows smoothly from hoist edge toward fly edge.
    env = u * u * 0.65 + u * 0.35
    wx = wind_speed * (0.92 + 0.18 * wp.sin(t * 5.2 + phase + v * 1.4 - u * 2.5))
    wy = (
        wind_speed
        * env
        * (
            0.38 * wp.sin(t * 10.5 - u * 6.8 + phase)
            + 0.24 * wp.sin(t * 16.3 - u * 11.4 + v * 3.1 + phase * 1.7)
            + 0.13 * wp.cos(t * 23.0 - u * 16.0 - v * 4.2 + phase * 0.8)
        )
    )
    wz = (
        wind_speed
        * env
        * (
            0.14 * wp.cos(t * 7.8 - u * 5.2 + phase * 1.3)
            + 0.09 * wp.sin(t * 13.7 - u * 8.9 + v * 2.6 - phase)
        )
    )

    wind_v = wp.vec3(wx, wy, wz)
    v_cur = vel[idx]
    rel = wind_v - v_cur

    # Aerodynamic drag + slight gravity (wet cloth is slightly heavier, sags softly in lulls)
    drag_k = 0.28 * (1.0 + 0.50 * u)
    acc_wind = rel * drag_k * wp.length(rel) * 0.20 + rel * 2.15
    gravity = wp.vec3(0.0, 0.0, -5.80)

    v_new = (v_cur + (gravity + acc_wind) * dt) * damping
    spd = wp.length(v_new)
    if spd > 22.0:
        v_new = v_new * (22.0 / spd)

    vel[idx] = v_new
    pos[idx] = p + v_new * dt


@wp.kernel
def _accumulate_constraints(
    pos: wp.array(dtype=wp.vec3),
    inv_mass: wp.array(dtype=float),
    edge_a: wp.array(dtype=int),
    edge_b: wp.array(dtype=int),
    rest_len: wp.array(dtype=float),
    stiffness: wp.array(dtype=float),
    delta_p: wp.array(dtype=wp.vec3),
    delta_w: wp.array(dtype=float),
):
    e = wp.tid()
    a = edge_a[e]
    b = edge_b[e]
    wa = inv_mass[a]
    wb = inv_mass[b]
    w_sum = wa + wb
    if w_sum <= 1e-8:
        return

    pa = pos[a]
    pb = pos[b]
    diff = pb - pa
    dist = wp.length(diff)
    if dist <= 1e-7:
        return

    err = dist - rest_len[e]
    k = stiffness[e]
    corr = diff * ((err / dist) * k / w_sum)

    if wa > 0.0:
        wp.atomic_add(delta_p, a, corr * wa)
        wp.atomic_add(delta_w, a, 1.0)
    if wb > 0.0:
        wp.atomic_add(delta_p, b, -corr * wb)
        wp.atomic_add(delta_w, b, 1.0)


@wp.kernel
def _apply_deltas(
    pos: wp.array(dtype=wp.vec3),
    inv_mass: wp.array(dtype=float),
    delta_p: wp.array(dtype=wp.vec3),
    delta_w: wp.array(dtype=float),
    relax: float,
):
    idx = wp.tid()
    w = delta_w[idx]
    if inv_mass[idx] > 0.0 and w > 0.0:
        pos[idx] = pos[idx] + delta_p[idx] * (relax / w)
    delta_p[idx] = wp.vec3(0.0, 0.0, 0.0)
    delta_w[idx] = 0.0


@wp.kernel
def _finalize_velocities(
    pos: wp.array(dtype=wp.vec3),
    pos_prev: wp.array(dtype=wp.vec3),
    vel: wp.array(dtype=wp.vec3),
    inv_mass: wp.array(dtype=float),
    rest_pos: wp.array(dtype=wp.vec3),
    inv_dt: float,
):
    idx = wp.tid()
    if inv_mass[idx] <= 0.0:
        pos[idx] = rest_pos[idx]
        vel[idx] = wp.vec3(0.0, 0.0, 0.0)
        return
    p = pos[idx]
    v_new = (p - pos_prev[idx]) * inv_dt
    spd = wp.length(v_new)
    if spd > 20.0:
        v_new = v_new * (20.0 / spd)
    vel[idx] = v_new


def bake_single_flag(
    spec: dict[str, Any],
    gust_norm: np.ndarray,
    wind_speed_ms: np.ndarray,
    nx: int,
    ny: int,
    frames: int,
    fps: int,
    substeps: int,
    iters: int,
    warmup_frames: int,
    device: str,
    out_path: Path,
) -> dict[str, Any]:
    """Run Warp cloth simulation for one flag and save compressed `.npz` cache."""
    width = float(spec["width"])
    height = float(spec["height"])
    phase = float(spec["phase"])
    gust_mul = float(spec.get("gust_mul", 1.0))

    rest_np, uv_np, faces_np, inv_mass_np, ea_np, eb_np, rl_np, st_np = build_flag_grid(nx, ny, width, height)
    n_verts = rest_np.shape[0]
    n_edges = ea_np.shape[0]

    pos = wp.array(rest_np, dtype=wp.vec3, device=device)
    rest_pos = wp.array(rest_np, dtype=wp.vec3, device=device)
    pos_prev = wp.array(rest_np, dtype=wp.vec3, device=device)
    vel = wp.zeros(n_verts, dtype=wp.vec3, device=device)
    inv_mass = wp.array(inv_mass_np, dtype=float, device=device)
    edge_a = wp.array(ea_np, dtype=int, device=device)
    edge_b = wp.array(eb_np, dtype=int, device=device)
    rest_len = wp.array(rl_np, dtype=float, device=device)
    stiffness = wp.array(st_np, dtype=float, device=device)
    delta_p = wp.zeros(n_verts, dtype=wp.vec3, device=device)
    delta_w = wp.zeros(n_verts, dtype=float, device=device)

    dt_frame = 1.0 / float(fps)
    dt = dt_frame / float(substeps)
    inv_dt = 1.0 / dt
    damping = 0.9965

    out_positions = np.empty((frames, n_verts, 3), dtype=np.float32)

    # Warmup so frame 1 is already flying briskly in the storm
    for wf in range(warmup_frames):
        w_spd = float(wind_speed_ms[0]) * gust_mul
        for s in range(substeps):
            t_sim = -((warmup_frames - wf) * dt_frame) + s * dt
            wp.launch(
                _predict_cloth,
                dim=n_verts,
                inputs=[pos, pos_prev, vel, inv_mass, dt, t_sim, w_spd, phase, width, height, damping],
                device=device,
            )
            for _ in range(iters):
                wp.launch(
                    _accumulate_constraints,
                    dim=n_edges,
                    inputs=[pos, inv_mass, edge_a, edge_b, rest_len, stiffness, delta_p, delta_w],
                    device=device,
                )
                wp.launch(_apply_deltas, dim=n_verts, inputs=[pos, inv_mass, delta_p, delta_w, 1.65], device=device)
            wp.launch(_finalize_velocities, dim=n_verts, inputs=[pos, pos_prev, vel, inv_mass, rest_pos, inv_dt], device=device)

    # Baked frames
    for fi in range(frames):
        w_spd = float(wind_speed_ms[fi]) * gust_mul
        for s in range(substeps):
            t_sim = fi * dt_frame + s * dt
            wp.launch(
                _predict_cloth,
                dim=n_verts,
                inputs=[pos, pos_prev, vel, inv_mass, dt, t_sim, w_spd, phase, width, height, damping],
                device=device,
            )
            for _ in range(iters):
                wp.launch(
                    _accumulate_constraints,
                    dim=n_edges,
                    inputs=[pos, inv_mass, edge_a, edge_b, rest_len, stiffness, delta_p, delta_w],
                    device=device,
                )
                wp.launch(_apply_deltas, dim=n_verts, inputs=[pos, inv_mass, delta_p, delta_w, 1.65], device=device)
            wp.launch(_finalize_velocities, dim=n_verts, inputs=[pos, pos_prev, vel, inv_mass, rest_pos, inv_dt], device=device)

        cur_np = pos.numpy()
        if not np.isfinite(cur_np).all():
            raise RuntimeError(f"Non-finite vertex detected in flag {spec['id']} at frame {fi}")
        out_positions[fi] = cur_np

    # Quick displacement sanity stats
    max_y = float(np.max(np.abs(out_positions[:, :, 1])))
    max_x = float(np.max(out_positions[:, :, 0]))
    min_z = float(np.min(out_positions[:, :, 2]))
    max_z = float(np.max(out_positions[:, :, 2]))

    np.savez_compressed(
        out_path,
        positions=out_positions,
        uvs=uv_np,
        faces=faces_np,
        nx=np.int32(nx),
        ny=np.int32(ny),
        width=np.float32(width),
        height=np.float32(height),
        fps=np.int32(fps),
        frames=np.int32(frames),
    )

    print(
        f"[warp-flags] Baked {spec['id']:22s} ({nx}x{ny}, {frames}f) "
        f"x<= {max_x:.2f}m | |y|<= {max_y:.2f}m | z=[{min_z:.2f}, {max_z:.2f}] -> {out_path.name}"
    )
    return {
        "id": spec["id"],
        "building": spec["building"],
        "cache_file": out_path.name,
        "width": width,
        "height": height,
        "nx": nx,
        "ny": ny,
        "max_lateral_flutter_m": round(max_y, 3),
        "z_range_m": [round(min_z, 3), round(max_z, 3)],
        "gust_mul": gust_mul,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Bake NVIDIA Warp cloth flag caches for Stora Torget v4.")
    p.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    p.add_argument("--frames", type=int, default=450)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--substeps", type=int, default=6)
    p.add_argument("--iters", type=int, default=14, help="Jacobi XPBD constraint iterations per substep")
    p.add_argument("--warmup-frames", type=int, default=24)
    p.add_argument("--nx", type=int, default=24, help="Vertices along fly (width) axis")
    p.add_argument("--ny", type=int, default=15, help="Vertices along hoist (height) axis")
    p.add_argument("--out", type=Path, default=Path("out/warp_flags"))
    args = p.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    wp.init()

    gust_norm, wind_speed_ms = compute_gust_envelope(args.frames, args.fps)
    print(
        f"[warp-flags] Starting bake: {len(DEFAULT_FLAGS)} flags, {args.frames} frames @ {args.fps} fps "
        f"({args.frames / args.fps:.2f}s), grid={args.nx}x{args.ny}, substeps={args.substeps}, "
        f"iters={args.iters}, device={args.device} -> {args.out}"
    )

    flags_meta: dict[str, Any] = {}
    for spec in DEFAULT_FLAGS:
        out_path = args.out / f"{spec['id']}.npz"
        meta = bake_single_flag(
            spec=spec,
            gust_norm=gust_norm,
            wind_speed_ms=wind_speed_ms,
            nx=args.nx,
            ny=args.ny,
            frames=args.frames,
            fps=args.fps,
            substeps=args.substeps,
            iters=args.iters,
            warmup_frames=args.warmup_frames,
            device=args.device,
            out_path=out_path,
        )
        flags_meta[spec["id"]] = meta

    env_path = args.out / "gust_envelope.json"
    env_payload = {
        "version": 4,
        "frames": int(args.frames),
        "fps": int(args.fps),
        "duration_s": round(float(args.frames) / float(args.fps), 4),
        "wind_dir_xy": list(WIND_DIR_XY),
        "wind_speed_min_ms": round(float(np.min(wind_speed_ms)), 3),
        "wind_speed_max_ms": round(float(np.max(wind_speed_ms)), 3),
        "gust_strength": [round(float(x), 4) for x in gust_norm],
        "wind_speed_ms": [round(float(x), 3) for x in wind_speed_ms],
        "flags": flags_meta,
    }
    env_path.write_text(json.dumps(env_payload, indent=2), encoding="utf-8")
    print(f"[warp-flags] Wrote shared gust envelope -> {env_path}")


if __name__ == "__main__":
    main()
