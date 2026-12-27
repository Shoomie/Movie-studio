# 2D Anime Character Animation & Lip-Sync Pipeline (`char_2d_rig`)

Prototype pipeline for keeping **Sundsvall Future** characters 100% on-model during dialogue shots without paying for per-frame AI video generation or settling for uncanny 3D characters.

## Deliverables in This Folder

| File | Description |
|---|---|
| `act4_c1_mouth_cues.json` | Rhubarb Lip Sync v1.14.0 JSON output for `act4_c1_welcome.wav` (1.60 s, 10 phoneme cues) |
| `render_2d_lipsync_poc.py` | Python/PIL + FFmpeg PoC renderer: mouth-shape swap, breathing oscillation, micro-camera drift, 90s film grain/vignette, debug HUD, muxed audio |
| `char_2d_lipsync_poc.mp4` | Rendered PoC video (`1344x756`, 24 fps, H.264 + AAC 24 kHz, 1.58 s, ~1.5 MB) |
| `poc_preview.png` | Active-speech preview frame (`t=0.29s`, frame 7, Rhubarb cue `C` — Open vowel) |
| `README.md` | This audit, comparison, and Nano Banana 3 layered-rig upgrade guide |

**Installed CLI binary:**
- `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/bin/rhubarb` (symlink to `Rhubarb-Lip-Sync-1.14.0-Linux/rhubarb`, official GitHub prebuilt release).

**Inputs used (read-only):**
- Dialogue audio: `projects/002_sundsvall_future/audio/voices/act4_c1_welcome.wav` (`pcm_s16le`, 24 kHz mono, 1.60 s)
- Character plate: `projects/002_sundsvall_future/references/final_bible/00_protagonist_human_swedish_man.jpg` (`1344x756`, chosen because `05_caretaker_sanctuary_healthy_LOCKED.jpg` is a cat + hands plate with no human face)

---

## Quick Repo Audit: `iki` vs `langcore-live2d-studio` vs `inochi2d` vs `rhubarb-lip-sync`

Local machine toolchain checked during audit:
- **Present:** `node` v22.14.0, `npm`, `uv`, `python3` (PIL 13.0.0, numpy 2.5.5), `ffmpeg`/`ffprobe`, `cmake`, `g++`, `curl`, `unzip`, `tar`
- **Missing:** `pnpm`, `dmd`, `ldc2`, `dub`

| Repo | Purpose | Local Setup Effort | Required Inputs | Automated / Agentic Rigging | License | Best Role in *Sundsvall Future* |
|---|---|---|---|---|---|---|
| **`rhubarb-lip-sync`** (`DanielSWolf/rhubarb-lip-sync`) | Audio-to-viseme CLI lip-sync analyzer (`A`–`F` basic + `G`, `H`, `X` extended shapes) | **Trivial (done)** — official Linux zip binary works out of the box in `experiments/tools/bin/rhubarb`; no C++ build needed | `.wav` / `.ogg` dialogue audio (+ optional transcript text) | Fully CLI-scriptable (`-f json`) | MIT | **Core timing backbone** for every dialogue line in the film |
| **`iki`** (`zeikar/iki`) | Open-source Live2D alternative: `.iki` JSON format, auto-rigger, WebGL2 runtime (`@ikijs/engine`), MCP server (`@ikijs/mcp`) | **Low** — Node 22+ is already installed (`npx -y @ikijs/mcp`), only needs Chromium for visual pose checks. Does **not** require `pnpm` just to use `@ikijs/mcp` or `@ikijs/engine` | One finished front-facing PNG (bust or full body) **or** separated PNG/PSD layers (`face`, `eye_L`, `eye_R`, `iris_L/R`, `lash_L/R`, `mouth`, `hair_front`, `hair_back`, `body`) | **Yes — strongest turnkey agentic flow.** Ships Claude Code/Codex plugin + MCP tools (`view_illustration_grid`, `cut_layers_from_illustration`, `auto_rig_from_layers`, `render_poses`, `probe_rig`). Optional Nano Banana 3 API split (~$0.40/pass via `GEMINI_API_KEY`) | MIT | **Best fast path for production rigs** (dialogue busts, blinks, breathing, head turns, hair sway) driven by Rhubarb cues |
| **`langcore-live2d-studio`** (`misakago/langcore-live2d-studio`) | Full 47-part Live2D-class WebGL2 Studio + Physics3 + MediaPipe ARKit 52 face tracking + `nb3-live2d-studio` Agent Skill | **Medium** — needs `pnpm` (or `corepack enable pnpm`) for the web studio UI; the 4-pass Nano Banana 3 batch splitter runs via `uv run scripts/nb3-batch-split/batch_split.py` (`uv` is already installed!) | Front-facing character sheet / full-body illustration; splits via 4 Nano Banana 3 passes into 21 starter parts + background, then expanded to 47-part spec | **Yes — best high-detail layer splitter.** Ships `.agents/skills/nb3-live2d-studio/` + `batch_split.py` with SIFT auto-alignment, rear-hair occlusion checks, and copyable mouth/closed-eye prompts | AGPL-3.0-only (check asset terms per pack) | **Best for hero character sheets** (protagonist, major close-ups) when you want full 47-part jelly eyes, bangs cast shadows, and physics pendulums |
| **`inochi2d`** (`Inochi2D/inochi2d`) | Core D-language SDK & puppet format specification (`.inp`/`.inx`) | **High** — requires `ldc2` + `dub` (both missing) to build, and this repo is *only* the SDK library; you also need **Inochi Creator** to rig models | Layered PSD imported into Inochi Creator GUI | **No** — manual GUI rigging in Inochi Creator | BSD-2-Clause | Skip for automated AI film pipeline unless a human rigger wants to polish a puppet manually |

### Recommendation
**Combine `rhubarb` + `iki` (and borrow `langcore-live2d-studio`'s `batch_split.py` prompts for hard characters):**
1. **Rhubarb CLI** generates frame-accurate JSON mouth cues for every Gemini TTS `.wav` line in <1 second at $0.
2. **`iki`** turns each locked *Sundsvall Future* character plate into a lightweight, MIT-licensed `.iki` rig with standard `MouthOpen`, eye blink, gaze, head turn, and breathing parameters — all scriptable in WebGL2 / headless Chromium or composited via FFmpeg.
3. **`langcore-live2d-studio`**'s `nb3-batch-split` (already runs with `uv`!) is the ideal layer-separation template when a character needs cleaner occlusion fill behind the face, separate irises/lashes, or multi-stage hair physics.

---

## Running Locally

### 1. Generate Rhubarb Lip-Sync Cues
```bash
/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/bin/rhubarb \
  -f json \
  -o experiments/pipelines/char_2d_rig/act4_c1_mouth_cues.json \
  projects/002_sundsvall_future/audio/voices/act4_c1_welcome.wav
```

Sample output (`act4_c1_mouth_cues.json`):
```json
{
  "metadata": { "duration": 1.60 },
  "mouthCues": [
    { "start": 0.00, "end": 0.04, "value": "X" },
    { "start": 0.04, "end": 0.28, "value": "B" },
    { "start": 0.28, "end": 0.35, "value": "C" },
    { "start": 0.35, "end": 0.56, "value": "B" },
    { "start": 0.56, "end": 1.12, "value": "X" },
    { "start": 1.12, "end": 1.25, "value": "A" },
    { "start": 1.25, "end": 1.30, "value": "C" },
    { "start": 1.30, "end": 1.41, "value": "B" },
    { "start": 1.41, "end": 1.55, "value": "F" },
    { "start": 1.55, "end": 1.60, "value": "X" }
  ]
}
```

### 2. Render the 2D Lip-Sync PoC Video
```bash
python3 experiments/pipelines/char_2d_rig/render_2d_lipsync_poc.py
```

Optional flags: `--plate`, `--cues`, `--audio`, `--out`, `--preview`, `--fps`, `--preview-time`.

---

## Upgrade Path: PoC → Real Layered Nano Banana 3 Character Rig

The PoC uses a procedural cel mouth overlay on a flattened JPG. To upgrade a locked *Sundsvall Future* character (like the protagonist) into a film-ready layered rig with blinks, eye darts, hair sway, and drawn visemes:

### Option A — Fast Agentic Rig via `iki` + Nano Banana 3 (~$0.80/character)
1. **Start from a clean front-facing bust plate** (neutral resting mouth, both eyes open with clear lower lid lines).
2. **Generate aligned RGBA layers** using `iki`'s MCP server (`npx -y @ikijs/mcp`) with `GEMINI_API_KEY`:
   - Pass 1 (~$0.40): split body, `face` (bare skin without eyes/mouth), `hair_front`, `hair_back`, clothing/arms, painting in occluded regions.
   - Pass 2 (~$0.40): split eyes/brows into `eye_L/R` (sclera), `iris_L/R`, `lash_L/R`, `brow_L/R`.
   - *(Zero-cost alternative)*: paste `iki`'s 4+6 prompts into the Gemini web app and erase the bottom-right Gemini watermark star from each returned PNG.
3. **Generate a matching mouth kit** (same line weight, ink color, stubble/skin texture): at minimum Rhubarb basic shapes `A, B, C, D, E, F` + idle `X` (optionally `G, H` for close-ups), plus `eye_closed_L/R` for natural blinks.
4. **Auto-rig & verify**: run `auto_rig_from_layers` → `render_poses` in `@ikijs/mcp` to produce `protagonist.iki`.
5. **Drive from Rhubarb JSON**:
   - In a simple FFmpeg/PIL compositor, swap the drawn transparent mouth PNG layers by `mouthCues` timestamps and trigger `eye_closed` blinks every ~3–5 s (with double-blink jitter).
   - Or in `@ikijs/engine` (WebGL2), map each Rhubarb cue to `StandardParameter.MouthOpen` / mouth-width sliders inside the `IkiMotion` tick loop, render transparent PNG frames via headless Chromium, and composite over the Blender Cel / Three.js Stenstan background plates.

### Option B — Full 47-Part Rig via `langcore-live2d-studio` (`nb3-batch-split`)
Use this for hero close-ups where head turns (>15°), bangs cast shadows, and physics matter most:
1. Run the 4-pass splitter from `experiments/tools/langcore-live2d-studio/`:
   ```bash
   uv sync
   uv run scripts/nb3-batch-split/batch_split.py \
     /path/to/front_facing_character.png out/split --workers 8
   ```
   - P1 (`body`) → P2 (`face`) & P3 (`hair`) in parallel → P4 (`eyes`).
   - Built-in SIFT auto-registration snaps drifted/scaled layers back into exact alignment.
   - `check_rear_hair.py` verifies there are no transparent gaps behind the face during head turns.
2. Add the missing mouth kit (`AIUEO` / Rhubarb `A–F, X`) and closed-eye layers using `.agents/skills/nb3-live2d-studio/references/nb3-part-decomposition.md`.
3. Install `pnpm` (`corepack enable pnpm`) to inspect and animate the rig in Studio (`pnpm run dev`), then export frames or drive parameters directly from Rhubarb cues.
