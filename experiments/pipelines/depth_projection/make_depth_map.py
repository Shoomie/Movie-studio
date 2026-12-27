#!/usr/bin/env python3
"""Generate a smooth, edge-preserved depth map for 2.5D projection.

Runs strictly on CPU to avoid competing with GPU jobs (e.g. PixRenderer).
Uses Depth-Anything-V2-Small-hf via transformers, with a clean geometric
fallback if the model download or inference fails.

Outputs in the script's directory (or --out-dir):
  - depth_map.png          (16-bit grayscale, near=65535, far=0)
  - depth_map_preview.png  (8-bit inferno colormap preview)
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

import cv2
import numpy as np

DEFAULT_INPUT = (
    "/run/media/simon/Dunderdisken/Programmering/Anime/"
    "projects/002_sundsvall_future/references/final_bible/"
    "01_sundsvall_stenstan_LOCKED.jpg"
)
DEFAULT_MODEL = "depth-anything/Depth-Anything-V2-Small-hf"


def geometric_fallback_depth(height: int, width: int) -> np.ndarray:
    """Smart street/horizon/side-wall depth map (float32 in [0, 1], near=1)."""
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    yn = y / max(height - 1, 1)
    xn = x / max(width - 1, 1)

    # Vanishing point near center-bottom of the street canyon.
    vx, vy = 0.45, 0.62

    # Ground plane ramps smoothly closer below the horizon.
    ground = np.clip((yn - vy) / (1.0 - vy), 0.0, 1.0) ** 1.15

    # Side walls (left kiosk/building, right yellow & brick facades) come closer
    # toward the left and right edges, tapering toward the vanishing point.
    left_wall = np.clip((vx - xn) / vx, 0.0, 1.0) ** 1.35 * 0.78
    right_wall = np.clip((xn - vx) / (1.0 - vx), 0.0, 1.0) ** 1.25 * 0.90

    # Sky and distant towers stay near 0.
    sky_mask = np.clip((yn - 0.12) / 0.50, 0.0, 1.0)
    depth = np.maximum(ground, np.maximum(left_wall, right_wall) * sky_mask)

    depth = cv2.GaussianBlur(depth, (0, 0), sigmaX=14.0, sigmaY=14.0)
    d_min, d_max = float(depth.min()), float(depth.max())
    if d_max > d_min:
        depth = (depth - d_min) / (d_max - d_min)
    return depth.astype(np.float32)


def run_depth_anything_cpu(bgr: np.ndarray, model_id: str) -> np.ndarray:
    """Run Depth-Anything-V2-Small on CPU with pure OpenCV preprocessing (no PIL)."""
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    import torch
    from transformers import AutoModelForDepthEstimation

    torch.set_num_threads(max(1, min(16, os.cpu_count() or 4)))

    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]

    # Match DPT/Depth-Anything-V2-Small preprocessing: resize keeping aspect
    # ratio so the shorter side is 518 (and both sides are multiples of 14).
    target_size = 518
    scale = target_size / min(h, w)
    new_h = max(14, int(round(h * scale / 14.0)) * 14)
    new_w = max(14, int(round(w * scale / 14.0)) * 14)
    resized = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255.0

    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    norm = (resized - mean) / std
    pixel_values = torch.from_numpy(norm).permute(2, 0, 1).unsqueeze(0).contiguous()

    model = AutoModelForDepthEstimation.from_pretrained(model_id)
    model.eval()
    model.to("cpu")

    with torch.no_grad():
        outputs = model(pixel_values=pixel_values)
        pred = outputs.predicted_depth

    pred = torch.nn.functional.interpolate(
        pred.unsqueeze(1),
        size=(h, w),
        mode="bicubic",
        align_corners=False,
    ).squeeze(1).squeeze(0)

    depth = pred.cpu().numpy().astype(np.float32)
    # Robust percentile normalization (higher value = closer to camera).
    lo = float(np.percentile(depth, 1.0))
    hi = float(np.percentile(depth, 99.5))
    depth = np.clip((depth - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    return depth


def smooth_for_displacement(depth: np.ndarray) -> np.ndarray:
    """Edge-preserving bilateral + light gaussian smoothing to prevent shredding."""
    # Gentle multi-scale bilateral smoothing keeps facade silhouettes soft enough
    # for clean mesh displacement while preserving major depth planes.
    d = np.clip(depth, 0.0, 1.0).astype(np.float32)
    d = cv2.bilateralFilter(d, d=11, sigmaColor=0.12, sigmaSpace=15.0)
    d = cv2.bilateralFilter(d, d=9, sigmaColor=0.08, sigmaSpace=9.0)
    # Light final Gaussian blur eliminates staircase edges on thin lamp posts,
    # cat ears, and roof turrets so displaced triangles never tear.
    d = cv2.GaussianBlur(d, (0, 0), sigmaX=4.5, sigmaY=4.5)
    # Re-normalize cleanly to [0, 1].
    d_min, d_max = float(d.min()), float(d.max())
    if d_max > d_min:
        d = (d - d_min) / (d_max - d_min)
    return d.astype(np.float32)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=DEFAULT_INPUT, help="Input plate image path")
    parser.add_argument(
        "--out-dir",
        default=str(Path(__file__).resolve().parent),
        help="Output directory",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="HF depth model id")
    parser.add_argument(
        "--force-fallback",
        action="store_true",
        help="Skip model download and use geometric fallback depth",
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    in_path = Path(args.input)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    bgr = cv2.imread(str(in_path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise FileNotFoundError(f"Could not read input image: {in_path}")
    h, w = bgr.shape[:2]
    print(f"[depth] Loaded {in_path.name} ({w}x{h})")

    method = "geometric-fallback"
    raw_depth: np.ndarray | None = None

    if not args.force_fallback:
        try:
            print(f"[depth] Running {args.model} on CPU...")
            raw_depth = run_depth_anything_cpu(bgr, args.model)
            method = args.model
        except Exception as exc:  # noqa: BLE001
            print(f"[depth] Model failed ({type(exc).__name__}: {exc}); using geometric fallback.")

    if raw_depth is None:
        raw_depth = geometric_fallback_depth(h, w)

    smooth_depth = smooth_for_displacement(raw_depth)

    depth_u16 = np.round(smooth_depth * 65535.0).astype(np.uint16)
    depth_path = out_dir / "depth_map.png"
    cv2.imwrite(str(depth_path), depth_u16)

    preview_u8 = np.round(smooth_depth * 255.0).astype(np.uint8)
    preview_color = cv2.applyColorMap(preview_u8, cv2.COLORMAP_INFERNO)
    preview_path = out_dir / "depth_map_preview.png"
    cv2.imwrite(str(preview_path), preview_color)

    elapsed = time.perf_counter() - t0
    print(
        f"[depth] Method: {method}\n"
        f"[depth] Wrote {depth_path} (16-bit, min={depth_u16.min()}, max={depth_u16.max()})\n"
        f"[depth] Wrote {preview_path}\n"
        f"[depth] Done in {elapsed:.2f}s"
    )


if __name__ == "__main__":
    main()
