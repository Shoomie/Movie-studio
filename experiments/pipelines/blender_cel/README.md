# Blender 5.3.1 Cel-Anime Environment + 2.5D Card Pipeline

Code-driven 90s cel-anime 3D establishing shot prototype for **Sundsvall Stenstan** inspired by `NVlabs/nanolize` (`nano-code2video`), rendered headlessly in **Blender 5.3.1** EEVEE on RTX 4070 (12 GB VRAM).

## Deliverables

| File | Description |
| --- | --- |
| `build_stenstan_cel.py` | Modular `bpy` generator: Stenstan stone/brick facades, mansard roofs & copper turrets, wet puddle cobblestone reflections, warm streetlamps, cyan/amber/magenta holosigns, overhead utility wires, elevated viaduct with animated monorail train, brutalist background towers, volumetric storm mist, diagonal rain layers, grate steam, inverted-hull cel outlines, and a camera-tracked 2.5D character card. |
| `prepare_card.py` | PIL + NumPy helper producing `protagonist_card.png` (`512x615`) from locked ref `00_protagonist_human_swedish_man.jpg` with rounded ink border, cyan rim, cool-night tint, and bottom fade. |
| `stenstan_cel.blend` | Saved scene file for interactive lookdev/inspection in Blender 5.3.1. |
| `stenstan_cel.mp4` | Final **1280x720 @ 24 fps, 4.0s (96 frames)** H.264 (`crf 18`, `yuv420p`, **2.8 MB**). |
| `frame_001.png`, `frame_048.png`, `frame_096.png` | Keyframe stills confirming dolly push, train motion, rain animation, and 2.5D card parallax. |
| `frames/` | Full 96-frame PNG sequence (`frame_0001.png` – `frame_0096.png`). |
| `render_stats.json` | Machine-readable timing & settings log from the full 96-frame run. |

## Reproduce

```bash
# 1. Regenerate 2.5D character card (optional; already built)
python3 experiments/pipelines/blender_cel/prepare_card.py

# 2. Fast lookdev pass (frames 1, 48, 96 only — ~4s)
blender --background --python experiments/pipelines/blender_cel/build_stenstan_cel.py -- --only-keyframes

# 3. Full 96-frame render (~47s) + MP4 encode (<1s)
blender --background --python experiments/pipelines/blender_cel/build_stenstan_cel.py -- --frames 96
ffmpeg -y -framerate 24 -i experiments/pipelines/blender_cel/frames/frame_%04d.png \
  -c:v libx264 -pix_fmt yuv420p -crf 18 -movflags +faststart \
  experiments/pipelines/blender_cel/stenstan_cel.mp4
```

## Benchmark Results (RTX 4070 12 GB, 1280x720, 20 EEVEE TAA samples)

| Metric | Value |
| --- | --- |
| Blender build time | `0.35 s` |
| Render time (96 frames) | `46.685 s` |
| Average speed | **`0.486 s/frame`** (~2.06 fps) |
| Frame 1 (shader compile + render) | `1.71 s` |
| Steady-state frames | `~0.47–0.49 s/frame` |
| FFmpeg H.264 encode | `0.84 s` (2.8 MB output) |
| Peak VRAM | Lightweight (baseline desktop ~1.7 GiB used of 12.3 GiB; EEVEE scene + 1 packed `512x615` card + volumetric mist at tile size `4` fits comfortably with huge headroom) |
| Host RAM | Negligible (<1 GB overhead for scene + PNG frames) |

## Blender 5.3.1 API Gotchas Hit

1. **Engine identifier is `BLENDER_EEVEE`**, not `BLENDER_EEVEE_NEXT` (5.x dropped the `_NEXT` suffix).
2. **`use_nodes` deprecation warnings**: `Material.use_nodes`, `World.use_nodes`, `Scene.use_nodes`, and `Scene.compositing_node_group` all emit `DeprecationWarning: ... expected to be removed in Blender 6.0`. Still functional in 5.3.1, but future scripts targeting 6.0 should skip toggling `use_nodes`.
3. **EEVEE shadow buffer overflow (`Error: Shadow buffer full ... 4128 / 2048`)**: Having 10 streetlamp point lights + 6 holo sign point lights + sun all casting shadows blows past the default 2048-tile shadow pool and tanks frame time from `0.48 s` to `~2.08 s`. **Fix:** keep shadows enabled only on primary foreground lights (`idx < 2`) and disable `use_shadow` on emissive holo fill lights and distant lamps.
4. **Video output API change**: `scene.render.image_settings` now exposes `media_type` (`IMAGE`, `MULTI_LAYER_IMAGE`, `VIDEO`). Rendering numbered PNGs + encoding with `ffmpeg` (`libx264 -pix_fmt yuv420p`) is cleaner, deterministic, and gives exact per-frame timing.
5. **Slotted animation actions**: Blender 5.x actions use `action.layers -> strips -> channelbags -> fcurves` rather than `action.fcurves` directly. Our script traverses that hierarchy safely to set `LINEAR` interpolation on camera & train motion.
6. **Bulletproof inverted-hull outlines in EEVEE**: Pairing a `SOLIDIFY` modifier (`use_flip_normals = True`, `offset = 1.0`, `material_offset = 1`) with a `ShaderNodeNewGeometry.Backfacing -> MixShader(Transparent, Emission)` ink material gives zero-flicker, deterministic cel outlines with zero Freestyle CPU cost.
7. **Horizontal brick courses on walls**: `ShaderNodeTexBrick` samples `(X, Y)` from `Object` coordinates, which produces vertical stripes on facades facing `X`. Remapping `(X + Y, Z, 0)` fixes masonry courses cleanly across both `X`- and `Y`-facing walls.

## Verdict: Can This Replace Kling for Establishing / Camera-Move Shots?

**Yes — strongly recommended as a *cost-zero deterministic backbone* (hybrid or direct):**
- **Direct replacement** for clean architectural establishers, slow dollies, crane shots, rain/fog flythroughs, and background transit motion (zero hallucination, exact camera control, perfect temporal consistency, **47 seconds / $0.00** per 4s shot vs paid Kling credits and queue waits).
- **Even stronger as a hybrid control pass**: export this exact cel render (or a depth/canny pass from the same `stenstan_cel.blend`) as the **structure/motion guide** for img2img / video-to-video stylization (or Wan 2.1/2.2 on Colab) to paint in rich hand-drawn architectural clutter, organic snow patches, and detailed silhouettes from `01_sundsvall_stenstan_LOCKED.jpg`.
- **Where it does NOT replace generative video / 2D rigs yet**: organic character acting, facial expressions, hand-drawn cloth/hair secondary motion, and fine painted textures. Pair it with `char_2d_rig` (Rhubarb + layered 2D sprites) or `LivePortrait` (for humans) instead of bare static billboard cards in final hero shots.
