# Sundsvall Future — Three.js Cel-Shaded Stenstan Prototype

Real-time WebGL cel-shaded 3D environment inspired by `NVlabs/nanolize` (`nano-code2video/skill/references/threejs.md`) and grounded in the locked bible frame:
- `projects/002_sundsvall_future/references/final_bible/01_sundsvall_stenstan_LOCKED.jpg`

## Deliverables
- [index.html](index.html) — Self-contained HTML shell with Three.js `0.170.0` importmap (CDN) and collapsible HUD.
- [scene.js](scene.js) — Procedural rainy **Sundsvall Stenstan** corridor with:
  - 4-band stepped cel shading (`MeshToonMaterial` + nearest-filter `DataTexture` ramp)
  - Inverted-hull dark ink outlines (`#131922`) + architectural crease lines (`EdgesGeometry`)
  - Stone-city ochre/red-brick/grey Stenstan facades, arched tungsten-lit windows, verdigris copper turrets & kiosk, clock cupola, striped `SARSAM` awning, horizontal + vertical neon signage (`SARSAM`, `STENSTAN`, `KINO 09`, `CAFÉ 2089`, `24H`)
  - Custom GLSL **stormy overcast sky dome** with stepped cloud bands
  - Custom GLSL **wet cobblestone road** with jittered puddle rain ripples and warm amber/cyan light reflections
  - Elevated **monorail viaduct + animated sky-train**, brutalist background megastructures, exponential fog
  - Animated slanted rain particles, rising steam wisps from the left-foreground grate, soft additive streetlamp glow sprites
  - **2.5D character billboard slots** with parallax (white cat near the grate + distant umbrella pedestrians) and `window.__setCharacterCard(url)` swap hook
  - Deterministic capture API: `window.__renderFrame(t)`, `window.__setCameraPreset(name)`, `window.__setHudVisible(bool)`, plus `nanolize`-compatible `window.initFilm(W, H)`
- [capture.mjs](capture.mjs) — Zero-dependency Node.js headless Chromium CDP renderer (uses Node's built-in `WebSocket` + `ffmpeg`, no `playwright-core` install required).
- `out/` — Verified renders:
  - `out/frame_001.png` (`1280×720`, `t=0.00s`, establishing corridor + cat + kiosk + `SARSAM`)
  - `out/frame_048.png` (`1280×720`, `t=3.92s`, mid-dolly with monorail sky-train crossing overhead)
  - `out/frame_096.png` (`1280×720`, `t=7.92s`, end of loop)
  - `out/threejs_stenstan.mp4` (`1280×720`, 24 fps, 96 frames / 4.0 s, H.264, `3.5 MB`)

## Run Commands

### 1. Interactive Preview (Browser)
Serve the folder over HTTP (required for ES modules) and open in any browser:
```bash
cd /run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/threejs_scene
python3 -m http.server 8765
# Open http://127.0.0.1:8765/
```
Controls:
- **Camera presets:** `Dolly`, `Locked`, `Monorail`, `Cat Low`, `Orbit`
- **Toggles:** Outlines, Rain, 2.5D Cards, Play/Pause
- **Keys:** `H` toggle HUD, `Space` play/pause

### 2. Deterministic Keyframe Stills (Headless Chromium)
```bash
node capture.mjs --stills
```

### 3. Full 96-Frame MP4 Render (Headless Chromium + ffmpeg)
```bash
node capture.mjs
```

### 4. Custom 2.5D Character Card Swap
In DevTools or your capture script:
```js
window.__setCharacterCard('https://.../your_transparent_character_cel.png');
window.__renderFrame(0);
```

### 5. `nanolize` `capture.cjs` Compatibility
`scene.js` exports `window.initFilm = async (W, H) => ({ draw(t), gl })` matching `experiments/tools/nanolize/nano-code2video/skill/references/threejs.md` (`gl.readPixels` → `ffmpeg` pipe). For offline full-quality export with `nanolize`'s `capture.cjs`, install `playwright-core` and `three` locally and point `capture.cjs` at `scene.js`.

## Benchmarks (Measured on This Machine)
| Metric | Value | Notes |
|---|---|---|
| Resolution | `1280×720` | H.264 (`yuv420p`, `-crf 18`, 24 fps) |
| Capture backend | Chromium 159 headless + **SwiftShader (CPU)** | Software WebGL (no GPU flag needed) |
| Avg frame time (CPU) | **256 ms/frame** | `96` frames + `ffmpeg` stitch in **24.6 s** total |
| Estimated GPU frame time | **~4–16 ms/frame (60+ fps)** | On local RTX 4070 with hardware WebGL/Vulkan |
| Output MP4 size | **3.5 MB** | 4.0 s clip |
| Dependencies | **0 npm packages** | Uses CDN `three@0.170.0` + system `chromium` + `ffmpeg` |

## Visual Fidelity vs. Blender (EEVEE / Cycles)

| Aspect | Three.js / WebGL (this prototype) | Blender 5.3 (EEVEE / Cycles + Grease Pencil) |
|---|---|---|
| **Speed / Iteration** | **Instant** (60 fps live preview; 256 ms/frame even on CPU SwiftShader) | Slower (seconds to minutes per frame in Cycles; faster in EEVEE) |
| **Line Art / Inking** | Good basic inverted-hull + `EdgesGeometry` crease lines; no view-angle taper or brushstroke jitter | **Superior** — Grease Pencil / Freestyle / Line Art modifier gives true hand-inked weight & taper |
| **Reflections & Lighting** | Fast stylized GLSL reflections & additive glow sprites; no true global illumination or accurate bounced light | **Superior** — real planar/SSR reflections, volumetric storm fog, accurate shadows, physical color bleeding |
| **Asset Richness** | Great for procedural corridors, clean signage, rain, particles, HUDs, 2.5D parallax cards | **Superior** — sculpted architectural ornament, cloth/hair sims, complex character rigs, kitbashing |
| **Pipeline Simplicity** | **Single HTML + JS file**, trivially deterministic (`window.__renderFrame(t)`), trivial agent editing | Heavier `.blend` state, Python API quirks, MCP setup needed |
| **Offline / Reproducibility** | Needs CDN (or local `three` install) unless vendored | 100% local offline binary |

## Verdict for a Full-Length 90s Cel-Anime Film
- **Best role:** **Rapid previz / animatics, camera blocking, deterministic background plates, and 2.5D parallax establishing shots** (especially rainy neon corridors, moving sky-trains, HUD/screen inserts, and repeatable dolly layouts). You can lock timing, lens focal length, and camera paths in seconds before spending GPU time on hero renders.
- **Not a replacement for Blender / AI key art on hero shots:** Achieving true 90s OVA painted gouache warmth, hand-inked variable-weight outlines, and rich architectural ornament (like `01_sundsvall_stenstan_LOCKED.jpg`) is far better served by **Nano Banana / locked paintings + Blender 5.3 cel/Grease Pencil** for hero environments and **2D rigs / Wan / Kling** for hero character acting.
- **Recommended hybrid use:** Export Three.js camera-dolly frames (`window.__renderFrame(t)`) as crisp structural **depth/layout guides** or clean moving background layers beneath 2D rigged characters (`char_2d_rig`) or img2img/stylization passes.
