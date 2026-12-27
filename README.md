# Movie Studio — Real-World 3D City & Storm Pipeline

A lightweight, reproducible repository of scripts, Blender 5.3.1 procedural builders, **NVIDIA Warp** physics pre-bakes, and documentation for reconstructing **real-world plazas, heritage districts, and atmospheric storm scenes** from open GIS data (OpenStreetMap) and open-licensed reference photography (Wikimedia Commons).

- **Cost:** €0 per frame (local procedural geometry + PBR shaders + Cycles GPU `OPTIX`)
- **Zero local place data committed:** Downloaded photos, GIS dumps, `.blend` files, Warp caches, renders, videos, audio masters, and `.env` secrets are intentionally git-ignored.

## Two-Layer Architecture (Real-World 3D Set → Lean Anime Shot Script)

To get the best of real-world accuracy **and** the lean, low-turn filmmaking discipline of [`NVlabs/nanolize`](https://github.com/NVlabs/nanolize) (`nano-code2video/skill`), this studio splits every production into two layers:

1. **Layer 1 — Reusable Real-World 3D Set** (built **once** per location):
   - GIS alignment (`compute_alignment.py`) + Wikimedia photo refs (`fetch_building_refs.py`) + modular O(1) `bmesh` facades + NVIDIA Warp physics pre-bakes (`warp_sim/`) → `out/<place>_heritage.blend`.
   - Zero drift between camera cuts; €0/frame on a single RTX 4070.
2. **Layer 2 — Lean Anime / Film Shot Script** (`experiments/pipelines/shot_template/`, `nano-code2video` style):
   - `shot_script.py` + `audio.py` + `render.sh` — opens `<place>_heritage.blend`, declares one `SHOTS = [(f0, f1, cam_loc, cam_target, lens_mm), ...]` table, switches cleanly between `photoreal` Cycles and `anime_cel` (EEVEE + Freestyle line-art), verifies **one** `tile=3x2` contact-sheet JPEG before rendering, and muxes exact A/V duration with zero `-shortest` hacks.

## Start Here

- [REUSABLE_CITY_PIPELINE.md](experiments/pipelines/stora_torget_heritage_full/REUSABLE_CITY_PIPELINE.md) — Layer 1 end-to-end architecture, v4 modules, Blender 5.3.1 API notes, and RTX 4070 `OPTIX` settings.
- [warp_sim/README.md](experiments/pipelines/stora_torget_heritage_full/warp_sim/README.md) — setting up `warp-lang` and running GPU water ripple, fountain wave, cloth flag, and signage generators.
- [shot_template/render.sh](experiments/pipelines/shot_template/render.sh) — Layer 2 `nano-code2video`-style single-path render driver + contact-sheet look-dev command.

## Directory Layout

```text
Movie-studio/
├── README.md                                 # Overview & two-layer workflow
├── .env.example                              # Environment variable template (never commit .env)
├── docs/                                     # Production, cinematography, lighting & audio DSP guides
├── scripts/                                  # Reusable Python/FFmpeg media utilities
└── experiments/
    └── pipelines/
        ├── shot_template/                    # Layer 2: lean nano-code2video shot_script.py / audio.py / render.sh
        ├── stora_torget_heritage_full/       # Layer 1: v4 real-world 3D heritage & storm pipeline
        │   ├── compute_alignment.py          # Exact OSM street-grid azimuth & basis vectors
        │   ├── fetch_building_refs.py        # Polite rate-limited Wikimedia Commons photo harvester
        │   ├── build_stora_torget_v4.py      # v4 master assembler, 5-still verifier & 15s renderer
        │   ├── generate_storm_audio.py       # 15s 48kHz stereo thunder WAV synced to lightning & gusts
        │   ├── builders/                     # Modular O(1) bmesh city, facade, water, flag & storm builders
        │   ├── warp_sim/                     # NVIDIA Warp GPU bakers & Pillow heritage sign generator
        │   └── colab/                        # Optional Colab notebook for AI 3D statue recon (.glb)
        ├── stora_torget_gis/                 # OSM-to-JSON conversion helpers
        ├── blender_cel/                      # Cel-shading Blender experiments
        ├── depth_projection/                 # Depth-map projection experiments
        └── threejs_scene/                    # Three.js web preview experiment
```

## Quickstart

1. Install **Blender 5.3.1+**, **FFmpeg**, and Python 3 with `numpy` & `pillow`.
2. (Optional, for GPU physics pre-bakes) Create a dedicated venv with **NVIDIA Warp**:
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install warp-lang numpy pillow
   ```
3. Follow [REUSABLE_CITY_PIPELINE.md](experiments/pipelines/stora_torget_heritage_full/REUSABLE_CITY_PIPELINE.md) to:
   - Pull OSM data & run `compute_alignment.py`
   - Harvest reference photos via `fetch_building_refs.py`
   - Run Warp pre-bakes sequentially (`--device cuda`, strictly 1 GPU job at a time)
   - Assemble, verify 5 stills, and render in Blender 5.3.1 Cycles GPU `OPTIX`
   - Generate synced stereo thunderstorm audio and mux with FFmpeg

## Environment Setup

If you use optional audio/AI tools from `scripts/`, copy `.env.example` to `.env` (git-ignored) and fill in your own keys.
