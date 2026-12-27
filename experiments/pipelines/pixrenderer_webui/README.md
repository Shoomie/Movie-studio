# Sundsvall PixRenderer Studio (WebUI)

Zero-build, zero-dependency local dual-monitor WebUI for comparing **Blender 3D structure passes** against **PixRenderer neural anime outputs**, tuning render parameters in real time, pushing scenes directly from Blender, and locking Frame 0 style with **Nano Banana 3**.

## Launch Command

```bash
python3 experiments/pipelines/pixrenderer_webui/server.py --port 8765
```

Then open: **http://localhost:8765**

### CLI Options
- `--host` (default `127.0.0.1`)
- `--port` (default `8765`)
- `--verbose` (log every HTTP request to stderr)

## Dual-Monitor Workflow

1. Keep the main studio window on **Monitor 1** (dual viewer + transport + parameter rail).
2. Click **`↗ Pop-out Right Monitor`** in the top bar and drag the clean, borderless preview window to **Monitor 2** — playback, scrubbing, speed, and output video switches stay synced via `BroadcastChannel`.
3. Toggle between **Side-by-Side** and **Split Wipe Overlay** (drag the amber divider handle) for frame-accurate geometry alignment checks.
4. Keyboard shortcuts: `Space` = Play/Pause, `←` / `→` = step 1 frame (24 fps).

## API Schema (Blender Add-on Integration)

| Method & Route | Purpose | Payload / Response |
|---|---|---|
| `GET /api/health` | Health check | `{ok, app, version, workspace, gemini_api_configured}` |
| `GET /api/assets` | Auto-discover MP4s, JPG/PNG plates, `.txt` prompts, `.blend` files | `{videos: [...], images: [...], prompts: [...], blends: [...]}` |
| `GET /api/state` | Current shared scene state (polled by UI every 2s) | `{revision, structure_video, rendered_video, reference_image, frame0_image, blend_path, prompt_path, prompt_text, mode, urls, ...}` |
| `POST /api/load_scene` | **Push scene from Blender Add-on** | `{structure_video, rendered_video, reference_image, frame0_image, blend_path, prompt_path}` |
| `GET /media?path=...` | Allowlisted file streaming with **HTTP 206 byte-range support** | Restricted strictly to workspace root (`.../Anime/`) |
| `POST /api/render` | Start managed `render_pixrenderer_lowvram.py` subprocess | `{structure_video, mode, style_image, prompt, strength, seed, max_frames, fast, crop}` (returns `409` if GPU job already running) |
| `GET /api/job` | Live render status & parsed progress | `{job_id, status, progress: {done, total, percent, elapsed_s, fps, peak_vram_gb}, output_video, logs}` |
| `POST /api/cancel` | Gracefully terminate active render subprocess | `{ok, status, job_id}` |
| `POST /api/nanobanana_lock` | Extract Frame 0 via `ffmpeg` & generate Nano Banana 3 overpaint prompt (or call Gemini API if `generate: true` and `GEMINI_API_KEY` is in `.env`) | `{frame0_path, frame0_url, overpaint_prompt, reference_url, gemini_api_configured}` |
| `POST /api/upload_style_image` | Upload overpainted Frame 0 and lock in as `--first-frame` | JSON `{filename, data_base64}` or raw body + `X-Filename` |

### Example `POST /api/load_scene` from Blender

```json
{
  "structure_video": "experiments/pipelines/stora_torget_gis/out/stora_torget_blender.mp4",
  "rendered_video": "experiments/pipelines/stora_torget_gis/out/stora_torget_pixrenderer_ref.mp4",
  "reference_image": "projects/002_sundsvall_future/references/final_bible/02_sundsvall_stora_torget_LOCKED.jpg",
  "frame0_image": "",
  "blend_path": "experiments/pipelines/stora_torget_gis/out/stora_torget.blend",
  "prompt_path": "experiments/pipelines/stora_torget_gis/prompt_stora_torget_90s.txt"
}
```

## Nano Banana 3 Style-Lock Workflow

1. Select your source **3D Structure MP4** and **Reference Plate**.
2. Click **`✦ Lock Style with Nano Banana 3`**.
3. The server automatically extracts **Frame 0** via `ffmpeg` and generates a geometry-locked overpaint prompt.
4. Either:
   - **API Mode**: if `GEMINI_API_KEY` is configured in workspace `.env`, click **`⚡ Auto-Generate via Gemini API`** (keys are never exposed to the browser or logs), **or**
   - **Manual Mode**: download Frame 0, copy the overpaint prompt into Nano Banana 3, then **drag-and-drop** the finished overpainted PNG/JPG right back into the modal.
5. The uploaded image is immediately saved to `uploads/` and locked in as **`--first-frame`** for your next PixRenderer render.

## Security & GPU Safety

- `/media?path=...` resolves symlinks and strictly rejects any path outside `/run/media/simon/Dunderdisken/Programmering/Anime/` with HTTP `403`.
- Only **one** `PixRenderer` subprocess can run at a time (subsequent `POST /api/render` calls return HTTP `409`).
- `GEMINI_API_KEY` is read server-side from `.env` only when needed and is never returned in API responses or logs.
