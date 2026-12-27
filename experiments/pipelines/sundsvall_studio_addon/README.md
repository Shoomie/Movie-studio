# Sundsvall Studio — PixRenderer Bridge (Blender 5.3.1 Add-on)

A lightweight, single-file Blender 5.3.1 add-on that connects your Sundsvall 3D scenes directly to the local **Sundsvall PixRenderer Studio WebUI** (`http://localhost:8765`).

It adds a **`Sundsvall`** tab to the 3D Viewport sidebar (`N`) with:
- **Open Stora Torget Master Blend** — one-click load of `experiments/pipelines/stora_torget_gis/out/stora_torget.blend`.
- **Export Structure Pass (EEVEE)** — renders the active camera's frame range with `BLENDER_EEVEE` and encodes an H.264 MP4 via `ffmpeg`.
- **Export Frame 0 (Nano Banana 3)** — renders frame 1 as a PNG so you can style-lock the exact composition in Nano Banana 3.
- **Send Scene to WebUI** — POSTs `{structure_video, rendered_video, reference_image, frame0_image, blend_path, prompt_path}` to `{WebUI URL}/api/load_scene`.
- **Open WebUI in Browser** — launches `http://localhost:8765` in your default browser.
- **Load PixRenderer Comparison Overlay** — attaches the `PixRenderer MP4` as a semi-transparent Camera Background Movie with a live **Opacity** slider (and **Front / Back** depth toggle). Check **Also Add to VSE (Side-by-Side)** to place `Structure MP4` and `PixRenderer MP4` side-by-side inside Blender's Video Sequencer.

---

## Blender Add-on vs. MCP (`blender-mcp`)

| | **This Blender Add-on** | **`blender-mcp`** (`experiments/tools/blender-mcp`) |
|---|---|---|
| **Who drives it?** | **You** (buttons & sliders inside Blender's `N`-panel) | **An AI agent** (Claude/Codex/Antigravity calling MCP tools over a socket) |
| **Best for** | Interactive camera tweaking, exporting structure passes, sending scenes to the WebUI, scrubbing overlays in the viewport | Automated scene building, scripted edits, letting an AI inspect and modify `.blend` files remotely |
| **Can you use both?** | Yes! They live side-by-side in Blender with zero conflicts. | Yes! `blender-mcp` listens on its socket while this panel handles your one-click PixRenderer workflow. |

---

## 2-Step Install (Blender 5.3.1)

**Option A — Zip install inside Blender (recommended):**
1. Open Blender 5.3.1 → **Edit → Preferences → Add-ons → Install from Disk...** (top-right dropdown `▾`).
2. Select `experiments/pipelines/sundsvall_studio_addon/sundsvall_pixrenderer_bridge.zip`, then check the box next to **Sundsvall Studio — PixRenderer Bridge**.

**Option B — Helper script:**
```bash
chmod +x experiments/pipelines/sundsvall_studio_addon/install_addon.sh
./experiments/pipelines/sundsvall_studio_addon/install_addon.sh          # copy
# or for live dev edits:
./experiments/pipelines/sundsvall_studio_addon/install_addon.sh --symlink
```
Then enable **Sundsvall Studio — PixRenderer Bridge** in **Edit → Preferences → Add-ons**.

---

## Dual-Monitor Workflow with the WebUI

1. Start the local WebUI (on Monitor 2 or in a second browser window):
   ```bash
   python3 experiments/pipelines/pixrenderer_webui/server.py
   ```
2. Keep **Blender 5.3.1** on **Monitor 1** with the **`Sundsvall`** `N`-panel open:
   - Click **Open Stora Torget Master Blend** (or open your own `.blend`).
   - Adjust camera framing and click **Export Structure MP4** (and optionally **Export Frame 0** for Nano Banana 3 style locking).
   - Click **Send Scene to WebUI** — the WebUI immediately loads your latest `structure_video`, `rendered_video`, `reference_image`, `frame0_image`, `blend_path`, and `prompt_path`.
3. When PixRenderer finishes rendering on Monitor 2, click **Load Overlay** inside Blender to inspect the stylized output right on top of your 3D geometry with the live opacity slider — or enable **Also Add to VSE (Side-by-Side)** to compare both videos in Blender's Video Sequencer.

---

## Files

- `sundsvall_pixrenderer_bridge.py` — Single-file Blender 5.3.1 add-on
- `sundsvall_pixrenderer_bridge.zip` — Ready-to-install archive for Blender's **Install from Disk**
- `install_addon.sh` — Safe copy/symlink installer targeting `~/.config/blender/5.3/scripts/addons/`
- `README.md` — This guide
