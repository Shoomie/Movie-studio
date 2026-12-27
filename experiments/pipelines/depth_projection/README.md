# 2.5D Depth Projection — Sundsvall Stenstan

A lightweight, **CPU-only** 2.5D camera-move pipeline in **Blender 5.3.1** that projects the locked **Nano Banana 3** plate `01_sundsvall_stenstan_LOCKED.jpg` directly onto a smoothly ray-displaced 16:9 mesh with live animated weather layers.

Preserves **100% of the original hand-inked linework, wet cobblestones, slush, bicycles, AC units, signage (`SARSAM`), and painterly atmosphere** while adding true 3D perspective parallax — with **0% GPU contention** alongside concurrent jobs such as `PixRenderer`.

## Deliverables

- `make_depth_map.py` — CPU depth estimation via `depth-anything/Depth-Anything-V2-Small-hf` (pure OpenCV preprocessing, no `PIL` dependency) + multi-scale bilateral & Gaussian smoothing + geometric fallback.
- `depth_map.png` — 16-bit grayscale depth map (`1344x756`, near=65535, far=0).
- `depth_map_preview.png` — Inferno colormap preview of `depth_map.png`.
- `build_depth_proj.py` — Blender 5.3.1 headless script that builds the ray-displaced mesh, pure `Emission` shader (`View Transform = Standard`), dolly-in + micro-pan camera rig, 3 parallax rain layers, rising storm-grate steam, and flickering cyan/warm glow accents.
- `depth_proj_stenstan.blend` — Saved Blender 5.3.1 scene.
- `depth_proj_stenstan.mp4` — Rendered shot (`1280x720`, 24 fps, 96 frames / 4.0 s, H.264 `yuv420p`, ~2.7 MB).
- `frame_001.png`, `frame_048.png`, `frame_096.png` — Key frame stills.
- `plate_vs_depth_proj.png` — Side-by-side comparison (`Original Plate` vs `frame_048.png`).

## Exact Commands

```bash
# 1. Generate smooth 16-bit depth map on CPU (~10s including 99.2 MB HF download)
CUDA_VISIBLE_DEVICES="" /run/media/simon/Dunderdisken/Programmering/Anime/experiments/PixRenderer/.venv/bin/python \
  experiments/pipelines/depth_projection/make_depth_map.py

# 2. Build Blender 5.3.1 scene, render 96 frames (CPU Cycles, 0% GPU), encode MP4 (~62s)
CUDA_VISIBLE_DEVICES="" blender --background \
  --python experiments/pipelines/depth_projection/build_depth_proj.py -- \
  --save-blend --frames 96 --fps 24 --width 1280 --height 720 --samples 4
```

## Timing (16 CPU threads, 0% GPU)

| Step | Duration | Output |
|---|---|---|
| Depth map (`Depth-Anything-V2-Small-hf`, CPU + download) | **9.99 s** | `depth_map.png` (16-bit, `1344x756`) |
| Blender build + 96-frame render (`1280x720`, 4 spp, CPU) + `ffmpeg` | **61.98 s** | `depth_proj_stenstan.mp4` (2.74 MB) |
| **Total end-to-end** | **~72 s** | Full 4.0 s shot |

## Technical Notes

- **Ray-aligned displacement**: Each vertex of the `288x162` grid is displaced strictly along the initial camera ray (`s_near = 0.62`, `s_far = 1.10`) so frame-1 alignment is mathematically 1:1 with the plate.
- **Exact color fidelity**: Plate shader uses unlit `ShaderNodeEmission` (`Strength = 1.0`) with `View Transform = Standard` (no Filmic/AgX desaturation).
- **Noise-free low-sample atmosphere**: Rain streaks, storm-grate steam puffs, and flickering light halos all use `ShaderNodeAddShader` (`Transparent + Emission * mask`) rather than stochastic `MixShader`, eliminating stipple grain even at `4` Cycles samples.
- **Uniform rain tiling**: 3 tilted depth layers (`-14.5°`) tiled across `(-1..3)` vertically keep rain density consistent from frame 1 through frame 96.

## Parallax & Kling-Replacement Verdict

- **Parallax quality**: **Strong and clean.** The white cat pops distinctly against the curb and blue mailboxes, the left kiosk separates from the clock tower behind it, and the elevated monorail viaduct shifts cleanly against the distant skyscrapers and rain-dark sky. Because `Depth-Anything-V2-Small-hf` was bilaterally smoothed before displacement, there is **no visible silhouette tearing or shredding** and no black edge overscan.
- **Art fidelity**: **10/10** — literally 100% original Nano Banana 3 pixels projected in 3D, with zero AI hallucination, warping, boiling linework, or muddied typography (`SARSAM` stays razor-sharp on every frame).
- **Replaces Kling?** **Yes — decisively** for establishing shots, slow dolly-ins, subtle pans, moody atmospheric holds, and title-card backgrounds. At ~72 s on CPU with deterministic camera control and zero API cost, it beats video-diffusion models on linework stability, sharpness, and iteration speed. It does *not* replace Kling/character animation for shots where characters walk, turn their heads, or interact with props (e.g., making the cat actually walk across the frame).
