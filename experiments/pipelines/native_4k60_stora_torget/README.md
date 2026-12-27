# Native 4K60 Stora Torget — Zero-Boil Blender 5.3.1 + Tileable NB3 Facades

Proves **TRUE ZERO-BOIL NATIVE `3840×2160 @ 60 fps`** directly inside **Blender 5.3.1 EEVEE** on an RTX 4070 (12 GB) by replacing procedural flat square-window shaders with **reusable, seamlessly horizontally tileable hand-inked NB3 Stenstan facade textures** cropped **€0** from approved Sundsvall plates.

## Deliverables

### 1. Reusable NB3 Texture Library (€0)
Folder: [`shared/textures/stenstan_nb3/`](../../../shared/textures/stenstan_nb3/)
Script: `extract_tileable_facades.py`

| Texture | Resolution | Source | Notes |
| --- | --- | --- | --- |
| `facade_red_brick_arched.png` | `1024×640` | `02_sundsvall_stora_torget_LOCKED.jpg` | Clean bay-to-bay Hirschska red-brick arched windows, cosine cross-fade seam |
| `facade_ochre_stone_arched.png` | `1024×640` | `frame_0001_nb3_overpaint.jpg` | Perspective-rectified left ochre facade, zero lamp/sign occlusion |
| `plaza_wet_granite.png` | `1024×1024` | `frame_0001_nb3_overpaint.jpg` | Perspective-rectified wet granite slabs, highlight-compressed so EEVEE supplies live reflections |
| `roof_slate_dark.png` | `512×512` | `02_sundsvall_stora_torget_LOCKED.jpg` | Snow-free dark blue-slate base + crisp 4K shingle courses |
| `megatower_glass_dark.png` | `512×768` | `frame_0001_nb3_overpaint.jpg` | Brutalist dark glass with subtle horizontal cyber-window bands |
| `atlas_preview.png` | preview sheet | all 5 tiles | 2× horizontal / 2×2 repeat seam check |

### 2. Native 4K60 Scene & Render
Folder: [`experiments/pipelines/native_4k60_stora_torget/`](./)
- `build_native_4k60.py` — Upgrades `stora_torget.blend` into `stora_torget_native_4k60.blend`:
  - **Zero-UV world-space triplanar projection** (`ShaderNodeNewGeometry.Position` + `Normal` axis selection `|Nx| > |Ny| ? Y : X`) across all 103 OSM buildings, `Hirschska_Drum`, turrets, and 7 brutalist megatowers — prevents stretching on scaled cubes.
  - **Image-driven lit window emission** extracted directly from warm (`R-B`) NB3 panes (and bright cool slits on megatowers) so glowing panes match painted arches 1:1.
  - **Wet granite cobblestone plaza** with EEVEE `Coat Weight=0.42` + noise-driven puddle roughness (`0.055–0.52`).
  - **87 bare forked winter tree silhouettes** replacing all low-poly green ico-sphere crowns.
  - **Mist-pass atmospheric fog** (`start=52 m`, `depth=260 m`, max mix `0.42` → `(0.09, 0.14, 0.21)`) + vertical slate storm sky gradient. **No World `VolumeScatter`** (avoids EEVEE 5.3 black-sky attenuation).
- `stora_torget_native_4k60.mp4` — `3840×2160 @ 60/1 fps`, `240` frames (`4.000 s`), H.264 `yuv420p`, `crf 16`, `+faststart`, **`23.47 MiB`** (`24,612,028` bytes, ~49.2 Mbps).
- `frame_120_4k.png` — Midpoint native 4K still.
- `native_4k60_vs_pixrenderer.png` — Side-by-side comparison vs `pass2_s050_ref_24fps.mp4` (`0.50 ref NB3`).

## Benchmarks (RTX 4070, 12 GB VRAM)

| Stage | Resolution | Samples | Time | s/frame | VRAM Used |
| --- | --- | --- | --- | --- | --- |
| Scene upgrade (`build_native_4k60.py`) | — | — | `0.15 s` | — | — |
| 2-frame bench (frame 1 w/ shader compile) | `3840×2160` | 8 TAA | `2.397 s` | `2.397` | `3,493 / 12,282 MiB` |
| 2-frame bench (frame 120 steady-state) | `3840×2160` | 8 TAA | `1.096 s` | `1.096` | `3,371 / 12,282 MiB` |
| **Full 240-frame render** | **`3840×2160`** | **8 TAA** | **`246.42 s` (4m 06s)** | **`1.027`** | **`3,738 / 12,282 MiB`** |
| H.264 encode (`crf 16`, `medium`, `+faststart`) | `3840×2160` | — | `17.17 s` | — | CPU |

## Honest Visual Verdict

**Native 4K60 Blender + NB3 Tileable Facades** wins decisively on:
- **Zero temporal boil** — rock-solid arched Stenstan windows, balconies, cornices, megatower slits, and live EEVEE puddle reflections locked in true 3D space.
- **Native sharpness & motion fluidity** — true `3840×2160 @ 60 fps` (240 frames) at **`1.027 s/frame`** and **€0/frame**.
- **Scalability** — instant zero-UV reuse across any future OSM Sundsvall block.

**PixRenderer `0.50 ref NB3`** still looks warmer and more painterly in a single still frame because it has:
- Brighter cool-grey storm cloud texture and softer ambient sky bounce lighting across the brick/ochre midtones.
- Hand-painted snow drifts, grate steam, detailed statue figure, clock dial hands, and softer emissives on the kiosk/signs (our Blender hero primitives currently read simpler next to the rich NB3 building textures).

**Next best upgrade (€0, still zero boil):**
1. Add a textured overcast storm sky dome + gentle warm-cool ambient fill (`StormKey` slightly brighter) so midtone brick & ochre facades read closer to the NB3 plate instead of deep twilight.
2. Add crisp clock-dial face texture + slightly softer emissive shaders on `Kiosk_Band` / `Sign_SARSAM` / `LampGlow` so hero props don't clip flat white.
3. Layer `char_4k_composite` (12 fps anime character + 60 fps rain) directly over `stora_torget_native_4k60.mp4`.

## Re-run Commands

```bash
# 1. Extract €0 tileable NB3 facade textures
python3 /run/media/simon/Dunderdisken/Programmering/Anime/shared/textures/stenstan_nb3/extract_tileable_facades.py

# 2. 2-frame 4K benchmark
blender --background /run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/out/stora_torget.blend \
  --python /run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/native_4k60_stora_torget/build_native_4k60.py \
  -- --mode bench --frames 240 --samples 8

# 3. Full 240-frame native 4K60 render + H.264 encode
blender --background /run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/out/stora_torget.blend \
  --python /run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/native_4k60_stora_torget/build_native_4k60.py \
  -- --mode render --frames 240 --fps 60 --samples 8

# 4. Side-by-side comparison PNG
python3 /run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/native_4k60_stora_torget/make_comparison.py
```
