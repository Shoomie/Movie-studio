# Tool Setup — Mapsynth, RIFE (Vulkan), Real-ESRGAN (Vulkan)

All tools were built/downloaded on CPU without occupying the RTX 4070 while Blender renders are active.

## Installed Paths

| Tool | Path | Notes |
|---|---|---|
| **Mapsynth** (release binary) | `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/Mapsynth/target/release/mapsynth` | Built with `cargo build --release` (rustc 1.100.1, 17.01s) |
| **Mapsynth** solids example | `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/Mapsynth/target/release/examples/solids` | Used for `mapsynth_solids_wet.png` |
| **rife-ncnn-vulkan** (`20221029`) | `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/bin/rife/rife-ncnn-vulkan` | Official Ubuntu binary; models alongside binary (`rife`, `rife-anime`, `rife-HD`, `rife-UHD`, `rife-v2`..`v4.6`) |
| **realesrgan-ncnn-vulkan** (`v0.2.5.0` / `20220424`) | `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/bin/realesrgan/realesrgan-ncnn-vulkan` | Official Ubuntu binary; models in `models/` (`realesr-animevideov3-x2/x3/x4`, `realesrgan-x4plus-anime`, `realesrgan-x4plus`) |

---

## Generated Sundsvall 1024×1024 Tileable PBR Texture Pack

Root directory: `/run/media/simon/Dunderdisken/Programmering/Anime/shared/textures/mapsynth/`

Every material emits 4 Poly Haven–named **1024×1024** PNG maps: `*_diff_1k.png`, `*_disp_1k.png`, `*_nor_gl_1k.png`, `*_rough_1k.png`.

### Core `mapsynth gen` Materials (seed `7`)

| Material | Output Prefix | Grow Time | Intended Use |
|---|---|---|---|
| `forest_floor` | `forrest_ground_01_*_1k.png` | 0.65s | Act 3/5 Selångersån forest floor |
| `bark` | `bark_willow_*_1k.png` | 1.99s | Selångersån trees |
| `rock_face` | `rock_face_04_*_1k.png` | 1.96s | Sundsvall stone walls & Norra Berget |
| `mud_leaves` | `brown_mud_leaves_01_*_1k.png` | 0.41s | Act 3/5 muddy leaf litter |

### Extra Nordic / Sundsvall Presets (`presets/<name>/`)

| Preset | Directory | Grow Time | Intended Use |
|---|---|---|---|
| `pine_bark` | `presets/pine_bark/` | 1.38s | Nordic pine along Selångersån |
| `bark_willow` | `presets/bark_willow/` | 8.67s | Willow bark (preset engine) |
| `old_stone_wall` | `presets/old_stone_wall/` | 2.86s | Sundsvall stone walls |
| `cliff_side` | `presets/cliff_side/` | 2.04s | Norra Berget cliff faces |
| `brown_mud_leaves_01` | `presets/brown_mud_leaves_01/` | 0.47s | Forest mud & decaying leaves |

### Solids Wet Sheet

- `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/tool_setup/mapsynth_solids_wet.png` (`1440×1440`, 1.8 MB)
- Generated with `--wet 1.0 brick stone pine oak` (4 rows: `pine`, `oak`, `brick`, `stone` × 4 views at 360px each).

---

## Notable Mapsynth Presets (120+ total via `mapsynth list`)

- **Rock / Cliffs:** `rock_face`, `rock_face_03`, `rock_face_04`, `cliff_side`, `dark_rock`, `rock_boulder_cracked`, `rock_boulder_dry`, `quarry_wall`, `worn_rock_natural_01`
- **Stone Walls / Masonry:** `old_stone_wall`, `stone_wall`, `rustic_stone_wall`, `stacked_stone_wall`, `cobblestone_01`, `mossy_cobblestone`, `plastered_stone_wall`, `rock_wall_02`..`rock_wall_17`
- **Bark:** `pine_bark`, `knotted_pine_bark`, `bark_willow`, `bark_willow_02`, `bark_brown_01`, `bark_brown_02`, `tree_bark_03`, `jolcham_oak_bark_01`, `sakura_bark`
- **Forest Floor / Mud / Leaves:** `forest_floor`, `forrest_ground_01`, `forest_ground_04`..`06`, `forest_leaves_03`, `forest_leaves_04`, `leaves_forest_ground`, `dry_decay_leaves`, `winter_leaves`, `brown_mud_leaves_01`, `mud_forest`, `muddy_tracks`, `brown_mud`..`brown_mud_03`
- **Gravel / Pebbles:** `gravel_ground_01`, `gravel_stones`, `rocky_gravel`, `leaf_scattered_gravel`, `river_small_rocks`, `dry_river_pebbles`, `clean_pebbles`

---

## Copy-Paste Commands

### Mapsynth

```bash
MAPSYNTH=/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/Mapsynth/target/release/mapsynth

# List all shipped presets with quality scores
"$MAPSYNTH" list

# Regenerate the 4 core materials at 1024x1024
"$MAPSYNTH" gen --size 1024 --seed 7 --out /path/to/out

# Generate a specific preset (add --stack for curvature/cavity/porosity + masonry ids/sdf)
"$MAPSYNTH" preset old_stone_wall --size 1024 --out /path/to/out
"$MAPSYNTH" preset old_stone_wall --size 1024 --stack --out /path/to/out

# Response cards (dry, damp, puddles, worn, mossy, old+wet)
"$MAPSYNTH" cards old_stone_wall --out /path/to/out

# Solids swatch sheet (wet brick, stone, pine, oak)
cd /run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/Mapsynth
cargo run --release --example solids -- out_wet.png --wet 1.0 brick stone pine oak
```

### `rife-ncnn-vulkan` (GPU Vulkan Frame Interpolation)

Run from inside `experiments/tools/bin/rife/` (or pass `-m` with full path to the model folder).

```bash
RIFE_DIR=/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/bin/rife

# Interpolate a single midpoint frame (t=0.5)
"$RIFE_DIR/rife-ncnn-vulkan" \
  -m "$RIFE_DIR/rife-v4.6" \
  -0 frame_0001.png -1 frame_0002.png -o frame_mid.png

# 2x frame rate on a PNG directory (e.g. 24fps -> 48fps, or use -n for exact target count like 60fps)
"$RIFE_DIR/rife-ncnn-vulkan" \
  -m "$RIFE_DIR/rife-v4.6" \
  -i input_frames/ -o output_frames/

# Anime-tuned model on a directory
"$RIFE_DIR/rife-ncnn-vulkan" \
  -m "$RIFE_DIR/rife-anime" \
  -i input_frames/ -o output_frames/ -u
```

### `realesrgan-ncnn-vulkan` (GPU Vulkan Anime Upscaler)

```bash
ESRGAN_DIR=/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/bin/realesrgan

# Upscale a hero anime still 4x with realesrgan-x4plus-anime
"$ESRGAN_DIR/realesrgan-ncnn-vulkan" \
  -m "$ESRGAN_DIR/models" \
  -n realesrgan-x4plus-anime \
  -s 4 -i hero_in.png -o hero_4x.png

# Fast 2x/3x/4x anime video frame directory upscale
"$ESRGAN_DIR/realesrgan-ncnn-vulkan" \
  -m "$ESRGAN_DIR/models" \
  -n realesr-animevideov3 \
  -s 2 -i frames_in/ -o frames_2x/
```
