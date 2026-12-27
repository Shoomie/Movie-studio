# Hybrid 60 fps Environment + 12 fps Anime Character Compositor

CPU-only mixed-cadence anime compositor (Python + Pillow + NumPy + FFmpeg) with zero GPU contention. Demonstrates true **60 fps environment camera & rain + 12 fps stepped anime character (on 5s)** filmmaking using the locked Sundsvall Future plates.

## Deliverables

- [`composite_60env_12char.py`](./composite_60env_12char.py) — reusable CLI compositor streaming raw RGB24 directly to FFmpeg stdin (zero temp PNG frames on disk)
- [`hybrid_60env_12char_demo.mp4`](./hybrid_60env_12char_demo.mp4) — `1920×1080 @ 60 fps`, `3.00 s` (`180` frames), H.264 `yuv420p` + AAC `48 kHz` (`2.98 MB`)
- [`hybrid_preview.png`](./hybrid_preview.png) — hero frame + 4 key moment tiles (`C` talking, `X` blink peak, `F` puckered, `2.40 s` tail rain + blink)
- [`iki_local_check.md`](./iki_local_check.md) — factual Node 22 / offline audit of `experiments/tools/iki` + steps to plug a Nano Banana 3 layered character sheet into `iki`

## Run Commands

Default 1080p60 demo (`1920×1080`, `60 fps` env / `12 fps` char, `3.0 s` with padded rain/room-tone tail):

```bash
python3 experiments/pipelines/char_4k_composite/composite_60env_12char.py
```

Native 4K scaling check (`3840×2160 @ 60 fps`):

```bash
python3 experiments/pipelines/char_4k_composite/composite_60env_12char.py \
  --res 3840x2160 \
  --out-mp4 experiments/pipelines/char_4k_composite/hybrid_60env_12char_4k.mp4 \
  --out-preview experiments/pipelines/char_4k_composite/hybrid_preview_4k.png
```

Useful flags: `--fps 60`, `--char-fps 12`, `--duration 3.0`, `--crf 20`, `--preset medium`, `--no-hud`, `--bg <path>`, `--char <path>`, `--cues <json>`, `--audio <wav>`.

## Measured Benchmark (1080p60, CPU-only)

| Metric | Value |
|---|---|
| Output | `1920×1080 @ 60/1 fps`, `180` frames, `3.000 s`, H.264 + AAC `48 kHz` |
| File size | `2.98 MB` (`3,123,681` bytes, `crf 20`) |
| Render + encode time | `23.14 s` (`7.78 fps` CPU throughput) |
| Total script wall time | `24.29 s` (including asset prep + preview sheet) |
| Peak RSS (child process) | `980.9 MB` (Python + FFmpeg) |
| GPU / VRAM used | `0` (runs cleanly alongside Blender RTX 4070 renders) |

## Visual & Technical Notes

- **60 fps environment layer:** `02_sundsvall_stora_torget_LOCKED.jpg` upscaled to `1.14×` overscan with smooth sub-pixel camera push-in (`1.00× → 1.075×`) and pan (`Image.Transform.EXTENT` bilinear), soft cinematic DoF blur, cool blue-slate atmospheric tint, and two parallax layers of live 60 fps slanted rain streaks (far behind character, near in front).
- **12 fps character layer (on 5s):** Silhouette-masked `00_protagonist_human_swedish_man.jpg` cached strictly on `char_idx = frame_idx // 5`, with subtle cool-rain color grading + rim light, stepped breathing oscillation, two natural blink windows (`0.84–1.07 s` and `2.30–2.53 s`), and Rhubarb lip-sync overlay (`act4_c1_mouth_cues.json`).
- **Known prototype caveat:** Because the source JPEG is an indoor couch plate rather than an alpha-cut character sheet, a tiny sliver of background couch edge remains at the far-left shoulder silhouette. Production shots swap directly to clean RGBA sheets or `iki` transparent cels.

## Plugging Over Native 4K60 Blender Backgrounds

To composite directly over native 4K60 Blender EEVEE plates (e.g. `stora_torget_native_4k60.mp4`):

1. Decode the Blender MP4 background frame-by-frame via an FFmpeg `rawvideo` pipe (instead of transforming a static `bg_over` JPEG), skipping the synthetic camera push since the Blender camera already moves smoothly at 60 fps.
2. Drop in **transparent RGBA 12 fps character cels** exported from either Nano Banana 3 layered sheets or `@ikijs/engine` (`protagonist.iki` rendered headless in `/usr/bin/chromium` at 12 fps, driving `StandardParameter.MouthOpen` from Rhubarb JSON cues).
3. Keep this exact two-layer rain parallax + cool-rain rim light + subtle 35mm grain + vignette + `yuv420p` H.264/AAC pipe (`--res 3840x2160`).
