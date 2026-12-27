# Movie Studio — Real-World 3D City & Storm Pipeline

A lightweight, reproducible repository of scripts, Blender 5.3.1 procedural builders, **NVIDIA Warp** physics pre-bakes, and documentation for reconstructing **real-world plazas, heritage districts, and atmospheric storm scenes** from open GIS data (OpenStreetMap) and open-licensed reference photography (Wikimedia Commons).

- **Cost:** €0 per frame (local procedural geometry + PBR shaders + Cycles GPU `OPTIX`)
- **Zero local place data committed:** Downloaded photos, GIS dumps, `.blend` files, Warp caches, renders, videos, audio masters, and `.env` secrets are intentionally git-ignored.

## Start Here (Real-World 3D Pipeline v4)

- [REUSABLE_CITY_PIPELINE.md](experiments/pipelines/stora_torget_heritage_full/REUSABLE_CITY_PIPELINE.md) — end-to-end architecture, step-by-step workflow for any city/district, v4 module layout, Blender 5.3.1 API notes, and RTX 4070 `OPTIX` settings.
- [warp_sim/README.md](experiments/pipelines/stora_torget_heritage_full/warp_sim/README.md) — setting up `warp-lang` and running the GPU water ripple, fountain wave, cloth flag, and signage generators.

## Directory Layout

```text
Movie-studio/
├── README.md                                 # Overview & quickstart
├── .env.example                              # Environment variable template (never commit .env)
├── docs/                                     # Production, cinematography, lighting & audio DSP guides
├── scripts/                                  # Reusable Python/FFmpeg media utilities
└── experiments/
    └── pipelines/
        ├── stora_torget_heritage_full/       # Primary v4 real-world 3D heritage & storm pipeline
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
