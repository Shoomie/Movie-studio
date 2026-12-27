# 3D → PixRenderer Hybrid Experiments (`pix_hybrid`)

Sequential **3D structure → PixRenderer (`Wan2.2-TI2V-5B` streaming, bf16)** experiments on the RTX 4070 (12 GB VRAM, 62 GB RAM) using the existing low-VRAM CPU-offload runner [`render_pixrenderer_lowvram.py`](../../sundsvall_scene/render_pixrenderer_lowvram.py).

## Inputs & Settings
- **Runner:** `experiments/sundsvall_scene/render_pixrenderer_lowvram.py` (untouched upstream `experiments/PixRenderer`)
- **Prompt:** [`prompt_stenstan_90s.txt`](prompt_stenstan_90s.txt) (cached on CPU once with `umT5-XXL` → `cache/prompt_c89abaa0686814e5.pt`, **206.6 s** one-time)
- **Locked plate:** `projects/002_sundsvall_future/references/final_bible/01_sundsvall_stenstan_LOCKED.jpg` (`1344×756`)
- **Structure A (Three.js):** `experiments/pipelines/threejs_scene/out/threejs_stenstan.mp4` (`1280×720`, 24 fps, 96 frames)
- **Structure B (Blender 5.3 cel):** `experiments/pipelines/blender_cel/stenstan_cel.mp4` (`1280×720`, 24 fps, 96 frames)
- **Common flags:** `--max-frames 48 --crop --seed 7` (crop trims 8 px top/bottom from 1280×720 → 1280×704 with zero stretching; default quality, no `--fast`)

## Benchmarks

| Run | Structure Input | Look Mode | Strength | Frames | Render Time | s / frame | FPS | Peak VRAM | Output |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Exp A** | `threejs_stenstan.mp4` | `--reference-image` | `0.85` | 48 | 112.8 s | **2.35 s** | 0.43 | **1.86 GB** | [`expA_threejs_ref.mp4`](expA_threejs_ref.mp4) |
| **Exp B** | `stenstan_cel.mp4` | `--reference-image` | `0.85` | 48 | 109.0 s | **2.27 s** | 0.44 | **1.86 GB** | [`expB_blender_ref.mp4`](expB_blender_ref.mp4) |
| **Exp C** | `threejs_stenstan.mp4` | `--first-frame` | `0.72` | 48 | 109.6 s | **2.28 s** | 0.44 | **1.86 GB** | [`expC_firstframe.mp4`](expC_firstframe.mp4) |

> **Note:** One-time CPU `umT5-XXL` prompt encoding took **206.6 s** (reused for Exp B & C). All three renders stayed below **1.9 GB VRAM** in full bfloat16.

## Comparison Artifacts
- **2×2 grid video:** [`comparison_grid.mp4`](comparison_grid.mp4) (`1280×704`, 48 frames, 24 fps)
- **2×2 mid-frame snapshot (f24):** [`comparison_frame.png`](comparison_frame.png)
- **Single-frame checks:** `raw_threejs_mid.png`, `raw_blender_mid.png`, `expA_mid.png`, `expB_mid.png`, `expC_f00.png`, `expC_mid.png`
- **Grid builder:** [`build_comparison.py`](build_comparison.py)

## Brutally Honest Visual Verdict

1. **Raw 3D vs. PixRenderer Hybrid:**
   - Raw `threejs_stenstan.mp4` and `stenstan_cel.mp4` both read immediately as low-poly 3D blockouts (flat shading, geometric rain cylinders, solid glowing sign boxes).
   - Running them through PixRenderer at ~**2.3 s/frame** and **1.86 GB VRAM** produces a massive aesthetic upgrade: cohesive wet cobblestones, moody overcast storm fog, warm shopfront bounce, and painterly architectural patina.
2. **Exp A (`Three.js → PixRenderer`, `--reference-image`, `0.85`) vs. Exp B (`Blender → PixRenderer`, `--reference-image`, `0.85`):**
   - **Exp A wins cleanly.** The open Three.js corridor gives PixRenderer deep perspective toward the elevated monorail viaduct and misty megatowers, with sensible sign scale and zero major hallucinations. Its main flaw is slightly softer inkwork and garbled pseudo-text on hanging vertical signs.
   - **Exp B struggles with the Blender layout:** While wet puddle reflections are very nice, the closed brick building at the end kills the futuristic depth, the oversized flat cyan/magenta/yellow rectangles turn into chunky neon banners packed with illegible glyphs, and the floating character cutout billboard on the right sidewalk hallucinates into a dark boxy cart/object sitting in the street.
3. **Exp C (`Three.js → PixRenderer`, `--first-frame`, `0.72`) vs. the Locked Plate (`01_sundsvall_stenstan_LOCKED.jpg`):**
   - **Best overall fidelity to the locked Nano Banana 3 plate.** Rather than inventing a looser street inspired by the plate, Exp C smoothly dollies forward *inside* the exact locked illustration—preserving the verdigris turrets, green octagonal kiosk, blue mailboxes, red/ochre brick facades, monorail viaduct, and distant megatowers while following the Three.js camera push past the foreground white cat.
   - **Trade-offs:** Fine dark ink lines soften noticeably by frame 24 compared to `expC_f00.png`, micro-text (e.g., `SARSAM`) dissolves into painterly strokes, and foreground cobble contrast drops slightly. Still far sharper and more faithful than `--reference-image` for locked establishing shots.

## Recommendation
- **For locked hero plates with slow dolly/push motion:** Use **Exp C** (`--first-frame`, `--strength 0.72`) — or pair with **2.5D depth projection** when you want 100% razor-sharp Nano Banana 3 linework preserved frame-for-frame.
- **For new camera angles with no matching Nano Banana 3 plate:** Use **Exp A** (`Three.js` clean open-corridor blockout + `--reference-image`, `--strength 0.85`). Avoid leaving flat unlit billboard cutouts or oversized solid neon boxes in the structure pass.
