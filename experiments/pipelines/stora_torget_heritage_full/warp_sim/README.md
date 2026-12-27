# NVIDIA Warp Integration Guide — Stora Torget / Sundsvall Pipeline

`NVIDIA/warp` is installed and isolated for €0-per-frame, deterministic, GPU-accelerated physics pre-bakes on the **RTX 4070 (12 GB VRAM)**:

- **Repository:** `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/warp`
- **Python venv:** `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/warp/.venv/bin/python`
- **Installed packages:** `warp-lang==1.20.1`, `numpy==2.5.5`, `pillow==13.0.0` (Python 3.12.16)
- **Built-in Warp examples:** `experiments/tools/warp/warp/examples/core/` (`example_fluid.py`, `example_wave.py`, `example_mesh.py`, etc.)

> **GPU Scheduling Rule:** Never run a `--device cuda` Warp bake while a Cycles GPU `OPTIX` render is active on the RTX 4070. Pre-bake first, then render in Blender.

---

## 1. Ready-to-Run Water Ripple Baker (`warp_sim/bake_water_ripples.py`)

Bakes a **tileable** 2D damped wave-equation simulation with interfering concentric raindrop ripples into:
- `out/warp_ripples/height/height_0001.png..` (16-bit grayscale, flat = `0.5`)
- `out/warp_ripples/normal/normal_0001.png..` (8-bit tangent-space RGB normal map)

```bash
cd /run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_heritage_full

/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/warp/.venv/bin/python \
  warp_sim/bake_water_ripples.py \
  --device cuda --res 512 --frames 300 --fps 30 --drops-per-sec 26 \
  --out out/warp_ripples
```

*(For quick CPU tests during an active GPU render, pass `--device cpu --res 256 --frames 30`.)*

### Wiring into Blender 5.3.1
1. Add `ShaderNodeTexImage`, load `normal_0001.png`, set **Source → Image Sequence**, **Frames → 300**, **Cyclic → On**, **Color Space → Non-Color**.
2. Connect UV (`UVMap` scaled cleanly in meters) → `Image Texture` → `ShaderNodeNormalMap` → multiply `Strength` by `PuddleMask` → feed into `Principled BSDF.Coat Normal` (and/or `Normal`).
3. Works identically for **Stora Torget puddles**, **Stadshusparken & Vängåvan fountains**, and **Selångersån river**.

---

## 2. Shipped v4 Warp Bakers & Generators

- **`warp_sim/bake_fountain_and_puddles.py`** — Bakes both tileable periodic raindrop ripples (`out/warp_ripples/`) and circular fountain basin waves with central + satellite splash emitters (`out/warp_fountain/`):
  ```bash
  $WARP_PY warp_sim/bake_fountain_and_puddles.py \
    --mode all --device cuda --res 512 --frames 450 --fps 30 --substeps 4 --warmup-frames 90 --out out
  ```
- **`warp_sim/bake_flags_cloth.py`** — XPBD cloth simulation for pinned rooftop flags with turbulent storm gusts, exporting compressed `.npz` vertex caches + shared `out/warp_flags/gust_envelope.json` (also consumed by `generate_storm_audio.py` to lock wind gusts to the flags):
  ```bash
  $WARP_PY warp_sim/bake_flags_cloth.py \
    --device cuda --frames 450 --fps 30 --substeps 6 --iters 14 --warmup-frames 24 --nx 24 --ny 15 --out out/warp_flags
  ```
- **`warp_sim/generate_swedish_signs.py`** — Pure Python `Pillow` generator producing high-resolution (`1536x256`) original fictional Swedish heritage shop sign PNGs in `out/signs/`.

### Installing Warp on a New Machine
```bash
python3 -m venv .venv
.venv/bin/pip install warp-lang numpy pillow
```
