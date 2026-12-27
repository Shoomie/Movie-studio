# Stora Torget — PixRenderer Strength & First-Frame Test

Comparison of three PixRenderer streaming runs on the scale-accurate Blender pan (`stora_torget_blender.mp4`, 72 frames @ 24 fps, 1280×704, `seed=7`, reusing cached umT5-XXL embedding `../cache/prompt_bfe5fab5ca06a557.pt`).

## Benchmarks (RTX 4070, 12 GB VRAM, low-VRAM bfloat16 CPU-offload runner)

| Run | Mode | Strength | Frames | Render Time | Avg FPS | Peak VRAM | Output |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| Prior baseline | `--reference-image` (`02_sundsvall_stora_torget_LOCKED.jpg`) | `0.85` | 72 | *(prior run)* | — | — | `../out/stora_torget_pixrenderer_ref.mp4` |
| Creative ref | `--reference-image` (`02_sundsvall_stora_torget_LOCKED.jpg`) | `0.50` | 72 | `152.9s` | `0.47` | `1.86 GB` | `stora_torget_pix_s050.mp4` |
| **NB3 First-Frame** | `--first-frame` (`frame_0001_nb3_overpaint.jpg`) | `0.65` | 72 | `152.3s` | `0.47` | `1.86 GB` | `stora_torget_pix_firstframe.mp4` |

*(Text encode skipped via cache in all new runs; `render_s050.log` and `render_firstframe.log` contain full per-chunk telemetry.)*

## Visual Verdict

1. **`--strength 0.85` vs `0.50` (with `--reference-image`) — Minor delta only.**
   Lowering strength to `0.50` slightly warms the terracotta brick and train glow and loosens puddle reflections/brushwork, **but does NOT escape the Blender proxy geometry**: windows remain blocky squares, trees stay inverted green cones, the clock remains a blank glowing circle, and the monorail stays flat. On `0.50`, window recess shading is actually slightly softer and the statue pedestal shifts greener.
2. **`--first-frame` with Nano Banana 3 overpaint (`--strength 0.65`) — Major breakthrough.**
   Anchoring Frame 1 with the 1:1 perspective-matched hand-inked overpaint (`frame_0001_nb3_overpaint.jpg`) transforms the entire 72-frame pan into cohesive 1990s cel-anime:
   - Arched stone-framed windows, roof dormers, clock hands, and crisp ink linework persist cleanly through frames 36 (`firstframe_mid.png`) and 70 (`firstframe_end.png`).
   - Natural bare autumn branches replace the low-poly balloon/cone trees.
   - Wet granite paving, melting snow, rising grate steam, globe lamps, and the moving monorail track smoothly with the camera pan.
   - **Minor artifact by frame 70:** a thin dark vertical smudge/branch artifact appears just right of the statue plinth, and newly revealed right-edge building detail is slightly looser than the anchored left/center area.

## Artifacts in this folder

- `stora_torget_pix_s050.mp4` / `s050_mid.png` — `--reference-image`, `--strength 0.50` (full-res frame 36)
- `stora_torget_pix_firstframe.mp4` / `firstframe_mid.png` / `firstframe_end.png` — `--first-frame` NB3, `--strength 0.65` (full-res frames 36 & 70)
- `frame_0001_nb3_overpaint.jpg` — Nano Banana 3 layout-locked Frame 1 overpaint (input anchor)
- `strength_085_vs_050.{png,mp4}` — 3-way comparison (`0.85 strict` | `0.50 creative` | `TARGET LOCKED`)
- `comparison_4way.{png,mp4}` — 4-way comparison (`0.85 ref` | `0.50 ref` | `0.65 first-frame NB3` | `NB3 frame0`)
- `render_s050.log`, `render_firstframe.log` — raw runner logs
