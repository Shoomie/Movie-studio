# Local Environment Audit — RTX 4070 vs. Google Colab CU Blueprint

> Audited: 2026-12-26 (read-only inspection; **zero multi-GB model weights downloaded locally**).

## 1. Hardware & System Baseline

| Component | Local Value | Notes |
| --- | --- | --- |
| **GPU** | NVIDIA GeForce RTX 4070 (12,282 MiB total / 11.6 GB usable PyTorch) | ~10,195 MiB free at idle |
| **NVIDIA Driver** | `620.85.02` | CUDA UMD `13.5` |
| **CUDA Toolkit (`nvcc`)** | **NOT installed** (`nvcc` missing from `PATH`) | Blocks compiling custom CUDA ops (`TRELLIS`, `LivePortrait` Animals `X-Pose`) locally |
| **System RAM** | 62 GiB (57 GiB available at idle) | Plenty for Blender / FFmpeg / CPU preprocessing |
| **CPU Cores** | 16 logical threads | Good for headless rendering & encoding |
| **Disk (`/run/media/simon/Dunderdisken`)** | 1.9 TB total, **1.5 TB free** (23% used) | More than enough for model caches & renders |
| **Disk (`/home`)** | 462 GB total, **336 GB free** (27% used) | Plenty for `~/.config/blender`, `~/.cache/uv` |
| **Blender** | **Blender 5.3.1** (`/usr/bin/blender`, built 2026-12-13) | Config dir `~/.config/blender/5.3/` exists |
| **FFmpeg** | `/usr/bin/ffmpeg` (installed) | Ready for encoding & audio muxing |
| **Node / npm** | `/home/simon/.local/bin/node`, `npm` | Installed |
| **`uv` / `uvx`** | `uv 0.14.0` at `/home/simon/.local/bin/uv` (+ `uvx`) | Ready for `mcp-for-blender` |
| **System Python** | Python `3.14.10` (`/usr/bin/python3`) | Too new for many pinned AI repos; use venvs |

## 2. Python Virtual Environments

### `/run/media/simon/Dunderdisken/Programmering/Anime/.venv`
- **Python:** `3.12.16`
- **Key packages:** `numpy 2.5.5`, `PIL 13.0.0`
- **PyTorch / CUDA:** Not installed (lightweight workspace scripting venv).

### `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/PixRenderer/.venv`
- **Python:** `3.12.16`
- **PyTorch:** `2.16.0+cu132` (`torch.cuda.is_available() == True`, CUDA `13.2`, device `NVIDIA GeForce RTX 4070`, `11.6 GB`)
- **Key packages:** `transformers 5.27.1`, `cv2 5.1.0`, `numpy 2.5.5`
- **Compatibility warning:** `numpy 2.5.5` and `transformers 5.27.1` are far newer than what `LivePortrait` pins (`numpy==1.26.4`, `transformers==4.38.0`). **Do not install `LivePortrait` or `TRELLIS` into `PixRenderer/.venv`.**

## 3. Cloned Repos Audit (`experiments/tools/`)

Total disk currently used (code only, no model weights):

| Repo | Disk | Role | Local RTX 4070 Verdict |
| --- | --- | --- | --- |
| `blender-mcp` (`mcp-for-blender` v2.7.0, addon v2.11) | 5.6 MB | MCP bridge to Blender 5.3.1 | **Ready now** — `uvx` installed; addon explicitly supports Blender 5.3 (slotted actions + SPZ Gaussian splat import) |
| `nanolize` (v1.2) | 133 MB | NVlabs MCP code-simplification server | **Ready (separate env)** — requires `mcp>=2.3,<3`, which conflicts with `blender-mcp`'s `mcp>=1.26.0,<2` |
| `LivePortrait` | 76 MB | Portrait animation (Humans + Animals) | **Humans: Local OK (isolated venv)** / **Animals: Needs `nvcc` or Colab** (`pretrained_weights/` is empty, `.gitkeep` only) |
| `TRELLIS` | 72 MB | Single/multi-image → 3D mesh / GLB / Gaussian splat | **Colab A100/L4 only** — requires ≥ 16 GB VRAM + `nvcc` to compile `diffoctreerast`, `spconv`, `mipgaussian`, `kaolin`, `nvdiffrast`, `flash-attn` |

*(Other cloned repos in `experiments/tools/` owned by `@char-2d-rig`: `iki` 153 MB, `inochi2d` 12 MB, `langcore-live2d-studio` 477 MB, `rhubarb-lip-sync` 231 MB, `bin` 160 MB.)*

### `blender-mcp` → Blender 5.3.1 Specifics
- `pyproject.toml`: `requires-python = ">=3.10"`, deps `mcp>=1.26.0,<2`, `httpx>=0.27.0`.
- `addon.py` (`bl_info` version `(2, 11)`, min Blender `(3, 0, 0)`):
  - Handles Blender 4.4+/5.0+ **slotted actions** when reading F-curves.
  - Explicitly detects **Blender 5.3+** for **native Gaussian splat (`.spz`) import** (World Labs worlds).
- `~/.config/blender/5.3/scripts/addons/` does **not** exist yet; `uvx mcp-for-blender install-addon` will create it and copy `blender_mcp.py`.
- `~/.gemini/antigravity/mcp_config.json` does **not** exist yet; see [setup_blender_mcp.md](file:///run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/video_colab/setup_blender_mcp.md) for the exact snippet.

## 4. VRAM & Disk Requirements Comparison (No Weights Downloaded Locally)

| Tool / Model | Weights Disk | Inference VRAM | Needs `nvcc`? | RTX 4070 (12 GB) | Google Colab (L4 24 GB / A100 40–80 GB) |
| --- | --- | --- | --- | --- | --- |
| **LivePortrait (Humans)** | ~2–3 GB (`KlingTeam/LivePortrait`) | ~2–4 GB | No | **YES** — fast, isolated Python 3.10 venv (`numpy==1.26.4`, `onnxruntime-gpu==1.18.0`) | Overkill (runs cheap locally) |
| **LivePortrait (Animals — cat!)** | ~3–4 GB (includes X-Pose) | ~4–6 GB | **Yes** (`MultiScaleDeformableAttention`) | **Blocked** without CUDA Toolkit (`nvcc`) | **YES** (L4/T4 fast) |
| **TRELLIS (`TRELLIS-image-large`, 1.2B)** | ~8–12 GB (+ VAEs & DINOv2) | **≥ 16 GB** (officially verified A100/A6000) | **Yes** (6 compiled CUDA extensions) | **NO** (11.6 GB VRAM + no `nvcc`) | **YES** — ideal on A100/L4 |
| **LTX-Video / LTX-2.5 (quantized FP8 / GGUF)** | ~12–25 GB (FP8/GGUF) / ~40+ GB (BF16) | 8–12 GB (heavy CPU offload, quantized, short clips) / 24+ GB native | No | **Tight / Experimental** — usable for short 480p–720p tests with FP8/offload | **Better** on L4 (24 GB) or A100 |
| **Wan 2.2 / Wan-Animate (14B I2V)** | ~28–40 GB (BF16) / ~15–20 GB (FP8/GGUF) | 24–40+ GB (14B); ~12 GB only with aggressive 4-bit/CPU offload (very slow) | No (optional `flash-attn`) | **NO** for production speed | **YES** — sweet spot on A100 (40/80 GB) for 10–15% hero shots |

> **Key Takeaway:** Keep `experiments/tools/blender-mcp`, Blender 5.3.1, Three.js, and 2D Rig + Rhubarb **local ($0)**. Only spin up **Google Colab** when you need `Wan 2.2` / `Wan-Animate` hero shots, `TRELLIS` image-to-3D GLB/Gaussian splat assets, or `LivePortrait` Animals mode (for the white cat protagonist).
