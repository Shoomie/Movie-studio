# Reusable Sundsvall 3D Heritage City Pipeline (Blender 5.3.1, €0/frame, 4K 60fps)

This guide documents how to reconstruct **any** district or landmark in Sundsvall (or any city with OpenStreetMap coverage + Wikimedia Commons photos) using the exact modular pipeline proven on **Stora Torget v2**.

- **Target hardware:** RTX 4070 (12 GB VRAM), 62 GB RAM
- **Engine:** Blender 5.3.1 Cycles GPU (`OPTIX`) with AgX color management + `MULTIPLE_SCATTERING` physical daylight
- **Cost:** **€0 per frame** — pure local procedural geometry + PBR shaders, zero paid APIs, zero flat wallpaper
- **Scene build speed:** **~2.5 s** for 103+ buildings (~1.22M verts, ~781k faces in v4) via strictly **O(1) `bmesh`** insertion
- **v4 upgrades:** NVIDIA Warp GPU-simulated fountain waves, plaza raindrop ripples, and cloth rooftop flags + high-res fictional heritage signage + multi-scale fractal lightning arcs with Blender 5.3.1 `Fog Glow` compositor + 15 s synced stereo thunderstorm audio.

---

## Directory Layout

```text
experiments/pipelines/stora_torget_heritage_full/
├── compute_alignment.py           # Step 1: exact OSM street-grid azimuth & basis vectors
├── gis_alignment.json             # Output: azimuth_deg, u_east, v_north, plaza bounds, named buildings
├── fetch_building_refs.py         # Step 2: polite rate-limited Wikimedia Commons multi-angle harvester
├── refs/
│   ├── by_building/<slug>/        # Downloaded CC photos per building + statue
│   ├── by_building/manifest.json  # Source URL, license, author, dimensions, angle notes
│   └── statue_recon/              # Optional drop-in .glb/.gltf/.spz from Colab AI 3D recon
├── builders/
│   ├── __init__.py
│   ├── common.py                  # Shared O(1) bmesh helpers + 30 procedural PBR materials
│   ├── window_materials.py        # Reflective glazing + selective 2700K-3200K warm interiors
│   ├── plaza_and_parks.py         # Rotated plaza, rings, boulevards, parks, lamps, benches, OSM trees
│   ├── foliage_and_props.py       # Instanced branching tree archetypes, planters, benches
│   ├── storefronts_3d.py          # 3D projecting heritage shop vitrines + PNG signage + hero interiors
│   ├── water_features_v4.py       # Tiered stone/bronze fountains + animated arcs/mist + Warp puddle normals
│   ├── flags_and_awnings_v4.py    # Warp cloth-simulated rooftop flags + gust-fluttering awnings
│   ├── storm_atmosphere.py        # Fractal branching lightning, halo, anvil glow, rain & FOG_GLOW compositor
│   ├── facade_hirschska.py        # Hero landmark module (exports HANDLED_IDS + build_*)
│   ├── facade_north_south.py      # North & south hero landmarks module
│   ├── facade_east_west.py        # East/west landmarks + procedural Neo-Renaissance district fallback
│   └── statue_gustav_adolf.py     # Monument module (auto-loads refs/statue_recon/*.glb or procedural)
├── warp_sim/
│   ├── README.md                  # Warp setup & GPU scheduling guide
│   ├── bake_water_ripples.py      # Starter tileable raindrop ripple baker
│   ├── bake_fountain_and_puddles.py # v4 puddle raindrop ripples + circular fountain basin waves
│   ├── bake_flags_cloth.py        # v4 XPBD cloth solver for rooftop flags + gust_envelope.json
│   └── generate_swedish_signs.py  # Pure Pillow high-res heritage shop sign PNG generator
├── generate_storm_audio.py        # 15s 48kHz stereo thunder WAV synced to storm_metadata.json & gusts
├── colab/
│   └── gustav_ii_adolf_3d_recon.ipynb  # Optional Colab notebook (Hunyuan3D-2mv / TRELLIS -> .glb)
├── build_stora_torget_v4.py       # v4 master assembler, 5-still verifier & 15s showcase renderer
├── build_stora_torget_v3.py       # v3 storm baseline
├── build_stora_torget_v2.py       # v2 daylight baseline
└── statue_verify.py               # 4-angle statue close-up turntable renderer
```

---

## Step-by-Step Workflow for Any New Sundsvall Location

### 1. Export GIS Data & Compute Exact Street-Grid Alignment

1. Pull OSM footprints, streets, plazas, trees, and monuments for the target bounding box into `<district>_osm.json` and `<district>_city.json`.
2. Run `compute_alignment.py` to compute the **exact length-weighted circular mean azimuth** from real street vectors (zero guessed angles!).
   - On Stora Torget, `Torggatan`, `Storgatan`, `Kyrkogatan`, and `Esplanaden` yielded **`-13.4623°`** (`-0.234961 rad`, `R4 = 0.979041`).
   - All ground paving, octagonal rings, boulevards, curbs, benches, and parks are constructed strictly in the `(u_east, v_north)` basis derived from `gis_alignment.json`.

```bash
python3 compute_alignment.py
```

### 2. Harvest Multi-Angle Open-Licensed Reference Photos

Use `fetch_building_refs.py` to politely collect CC-licensed photos from Wikimedia Commons (proper `User-Agent`, rate-limit delay, retries, SHA-1 deduplication):

```bash
# Harvest using a district JSON config or custom queries
python3 fetch_building_refs.py \
  --out-dir refs/by_building \
  --max-per-building 8 \
  --delay 1.5
```

Every image is logged in `refs/by_building/manifest.json` with `source_url`, `license`, `author`, dimensions, and viewing angle notes.

### 3. Build Modular, Photo-Verified 3D Relief Facades

Give each landmark group its own Python module under `builders/` so edits never collide:

- **Visually inspect** each building's real photos before modeling (storey count, window arches vs rectangles, mullions, balconies, stepped gables, turrets, dormers, awnings, brick vs ochre ashlar palette).
- **Use strictly O(1) `bmesh` helpers** from `builders/common.py`:
  - `add_box_o1`, `add_oriented_box_o1`, `add_prism_o1`, `add_quad_o1`, `add_cyl_o1`, `add_uv_sphere_o1`
  - **Never** call `bmesh.ops.create_cube` inside loops or `recalc_face_normals` on large combined meshes.
- **Disjoint ownership:** Each hero module exports `HANDLED_IDS: set[str]`. The master assembler asserts zero overlap and passes the union as `exclude_ids` to the district builder.
- **Core polygon inset tip:** Real OSM polygons can have slightly bowed midpoints (e.g. Hirschska's east midpoint bowed `+0.27 m` outward). Inset core wall prisms `0.45–0.55 m` inward or place glazing/mullions strictly proud of the wall plane so windows are never occluded.
- **Reuse PBR shaders** from `builders/common.py` (`build_material_library()`): running-bond brick, ashlar stone, slate shingles, granite cobbles, verdigris copper, wrought iron, dark reflective glass, striped awnings.

### 4. Reconstruct Sculptural Monuments (Optional Colab Upgrade)

For complex organic sculptures (like **Gustav II Adolfs staty**):

1. Open `colab/gustav_ii_adolf_3d_recon.ipynb` in Google Colab (free/T4 GPU — keeps multi-GB AI weights off local disk).
2. Upload best front/side/back reference photos from `refs/by_building/<statue_slug>/`.
3. Run **Hunyuan3D-2mv** (primary) or **TRELLIS** (fast alternative) to export a watertight, ground-aligned `gustav_ii_adolf.glb`.
4. Drop the `.glb` into `refs/statue_recon/`. `builders/statue_gustav_adolf.py` automatically loads, scales, orients, and seats it on the exact granite pedestal — otherwise falling back to the detailed procedural bronze figure.
5. Verify with `statue_verify.py` (`out/statue_360_verify.png` Front/Left/Back/Right sheet).

### 5. Pre-Bake Physics & Signage (Before Launching Blender GPU Renders)

Run all **NVIDIA Warp** CUDA pre-bakes sequentially FIRST (strictly 1 GPU job at a time), plus the CPU Pillow sign generator:

```bash
WARP_PY=/path/to/warp-venv/bin/python

# 1. Tileable raindrop puddle ripples + circular fountain basin waves (512x512, 450f)
$WARP_PY warp_sim/bake_fountain_and_puddles.py \
  --mode all --device cuda --res 512 --frames 450 --fps 30 --substeps 4 --warmup-frames 90 --out out

# 2. Cloth-simulated rooftop flags + shared gust_envelope.json (450f)
$WARP_PY warp_sim/bake_flags_cloth.py \
  --device cuda --frames 450 --fps 30 --substeps 6 --iters 14 --warmup-frames 24 --nx 24 --ny 15 --out out/warp_flags

# 3. High-res heritage shop signage PNGs -> out/signs/
$WARP_PY warp_sim/generate_swedish_signs.py
```

### 6. Assemble, Verify & Render in Blender 5.3.1 (v4)

```bash
# Build v4 .blend + render 5 verification stills (Cycles GPU OPTIX)
blender --background --python build_stora_torget_v4.py -- \
  --mood storm --render-stills --engine gpu --samples 64 --res 1600x1000 --fps 30 --duration 15.0

# Regenerate 15.0s 48kHz stereo thunder WAV synced to storm_metadata.json & gust_envelope.json
python3 generate_storm_audio.py --metadata out/storm_metadata.json --gust-envelope out/warp_flags/gust_envelope.json

# Render 15-second (450-frame) 1920x1080 30fps showcase pan (~3.7 s/frame on RTX 4070)
blender --background out/stora_torget_heritage_v4.blend --python build_stora_torget_v4.py -- \
  --render-video-only --engine gpu --samples 48 --res 1920x1080 --frame-start 1 --frame-end 450

# Mux video + audio via FFmpeg
ffmpeg -y -framerate 30 -i out/storm_pan_v4_frames/frame_%04d.png -i out/storm_audio_15s.wav \
  -c:v libx264 -profile:v high -pix_fmt yuv420p -crf 17 -movflags +faststart \
  -c:a aac -b:a 192k -shortest out/stora_torget_storm_showcase_v4_15s.mp4
```

**Mandatory Blender 5.3.1 & RTX 4070 Notes:**
- `ShaderNodeTexSky.sky_type = "MULTIPLE_SCATTERING"` and `aerosol_density` (never legacy `"NISHITA"` / `dust_density`).
- `ShaderNodeMix` (`data_type="RGBA"` or `"FLOAT"`, never legacy `MixRGB`).
- Compositor uses `scene.compositing_node_group` (`CompositorNodeTree` + `CompositorNodeGlare` with `Type="Fog Glow"`), not legacy `scene.node_tree`.
- Cycles GPU `OPTIX` with `scene.cycles.denoising_use_gpu = True`, `scene.render.use_persistent_data = True`, `scene.render.image_settings.compression = 10`, fixed `seed = 42`, `use_animated_seed = False`.
- Strictly **1 GPU job at a time** (do not run CUDA Warp bakes concurrently with Cycles GPU renders).

### 7. Shoot Anime & Film Scenes via Layer 2 (`nano-code2video` Pattern)

Once `out/<place>_heritage_v4.blend` is built, do **not** rebuild the city per scene. Copy `experiments/pipelines/shot_template/` (`shot_script.py`, `audio.py`, `render.sh`) for each new scene:

1. Point `SET_BLEND` to your Layer 1 `.blend` and define all camera cuts in one declarative `SHOTS = [(f0, f1, cam_loc, cam_target, lens_mm), ...]` table.
2. Pick `STYLE = "photoreal"` (Cycles GPU `OPTIX`) or `STYLE = "anime_cel"` (EEVEE + Freestyle line-art, ready for toon ramps / painted sky plates / 2D or 3D characters).
3. **Contact-sheet look-dev first:** render 6 keyframes across the film into one `tile=3x2` JPEG and inspect in **1** image view call before launching the full render:
   ```bash
   blender -b --python-exit-code 1 -P shot_script.py -f 15 -f 60 -f 120 -f 180 -f 240 -f 285
   ffmpeg -y -pattern_type glob -i "build/f*.png" -vf "scale=480:-1,tile=3x2" -frames:v 1 -q:v 2 /tmp/lookdev_sheet.jpg
   ```
4. Run `bash render.sh` once end-to-end (`set -euo pipefail`, exact frame/audio-sample parity, zero `-shortest` truncation).
