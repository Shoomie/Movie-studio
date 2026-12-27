# Generative Anime Studio

A structured production workspace for directing, illustrating, animating, scoring, and mastering short narrative anime films using **Nano Banana 3** (character & location plates), **Kling 4.5 Preview** (multi-scene animation), **Gemini 3.8 Flash TTS** (persistent acted voices), and **Python/FFmpeg** (psychoacoustic DSP, surgical editing, Whisper subtitle alignment, and delivery).

## Directory Layout

```text
Anime/
├── README.md                         # Studio overview & quickstart
├── .env.example                      # Environment variable template (never commit .env)
├── docs/                             # Craft & technical reference library
│   ├── production_workflow.md        # End-to-end 6-stage film pipeline
│   ├── cinematography_and_directing.md # 80s-90s anime shot grammar, pacing & editing
│   ├── style_bible_and_prompting.md  # Defeating AI gloss, 2-image anchor trick, Kling 4.5 rules
│   └── audio_and_dsp_guide.md        # Persistent Gemini TTS, convolution reverb DSP, ducking & subs
├── shared/                           # Reusable studio assets across projects
│   ├── style_anchors/                # Approved 1990s cel-anime visual anchor frames
│   ├── voices/                       # Registry of persistent Gemini TTS voice IDs (no secrets)
│   ├── sfx_library/                  # Reusable room tones, rain beds & Foley
│   └── templates/                    # Starter templates for new short films
├── scripts/                          # Reusable Python/FFmpeg production tools
│   ├── make_reference_sheet.py       # Build clean watermark-free 16:9 Kling 4.5 sheets
│   ├── inspect_video.py              # Extract opening frames, 1fps sheets & scene-cut timestamps
│   ├── dsp_audio_toolkit.py          # Stereo convolution reverb, memory EQ, phone EQ & ducking
│   ├── whisper_align.py              # Whisper word/phrase timestamp verification
│   └── export_discord.py             # 2-pass H.264 <20 MB (+faststart) Discord exporter
└── projects/
    └── 001_harnosand_future/         # Complete archived production: Härnösand Cyberpunk Future
└── experiments/
    └── pipelines/
        └── stora_torget_heritage_full/ # Reusable real-world 3D city & storm pipeline (v4)
```

## Real-World 3D City & Storm Pipeline (v4)

To reconstruct any real-world plaza, heritage district, or city block in **Blender 5.3.1** (`€0/frame`, Cycles GPU `OPTIX` + **NVIDIA Warp** physics pre-bakes + procedural stereo thunderstorm audio), see:

- [REUSABLE_CITY_PIPELINE.md](experiments/pipelines/stora_torget_heritage_full/REUSABLE_CITY_PIPELINE.md) — end-to-end architecture, v4 modules, Blender 5.3.1 API gotchas, and GPU render settings.
- [warp_sim/README.md](experiments/pipelines/stora_torget_heritage_full/warp_sim/README.md) — setting up `warp-lang` and running the GPU water ripple, fountain wave, cloth flag, and signage generators.

*Note: Local place data (`data/`, `refs/`, `gis_alignment.json`), `.blend` scenes, Warp simulation caches, rendered frames/videos (`out/`), third-party cloned repos (`experiments/tools/`), and `.env` secrets are intentionally git-ignored so this repository stays lightweight and reproducible.*

## Starting a New Project

1. Copy `shared/templates/` into `projects/002_<project_name>/` with `references/`, `raw_renders/`, `audio/`, `scripts/`, and `outputs/`.
2. Draft `storyboard.md` first — lock emotional arc, screen direction, shot durations, and whether you are using **Option B (standalone studio audio)** before generating a single image.
3. Build and visually approve **all Style Bible plates** before spending video credits (see `docs/style_bible_and_prompting.md`).
4. Roll all Kling 4.5 scenes at `480p` draft first, run `scripts/inspect_video.py` on every clip, lock the edit + audio mix, and only upscale final approved clips to `1080p` via `draft_to_final_video`.

## Environment Setup

Copy `.env.example` to `.env` (git-ignored) and set `GEMINI_API_KEY` for `gemini-3.8-flash-tts` / `lyria-3.5`. Kling 4.5 runs through Antigravity's native Kling AI MCP OAuth connection.
