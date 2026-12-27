# Shot Routing Decision Matrix — `002_sundsvall_future`

How to allocate every shot of *The Smaller Vessel* (5:00 / 300s) between **$0 local compute (RTX 4070 12 GB)**, **Google Colab CUs (A100/L4)**, and **Kling (paid API credits)**.

## Tier Summary

| Tier | Cost / Hardware | Best For | Key Advantage |
| --- | --- | --- | --- |
| **1. Blender Cel (EEVEE)** | **$0** — Local RTX 4070 | Establishing streets, architectural camera dollies, rain/fog atmosphere, 2.5D cutout parallax | Exact camera control, repeatable, zero hallucinations, Blender 5.3 native SPZ splat import |
| **2. Three.js / WebGL** | **$0** — Local RTX 4070 | Fast interactive blocking, camera pre-vis, stylized background loops, HUD/CRT overlays | Instant real-time iteration & deterministic frame capture (`__renderFrame(t)`) |
| **3. 2D Rig + Rhubarb** | **$0** — Local CPU/GPU | Dialogue beats, breathing/blink holds, lip-sync timing from Gemini TTS WAVs, Nano Banana 3 plate motion | 100% character consistency with locked reference art; instant re-renders on audio tweaks |
| **4. LivePortrait / LTX (local)** | **$0** — Local RTX 4070 (12 GB) | Subtle human facial micro-motion (LivePortrait Humans); short experimental ambient loops (LTX FP8/GGUF) | Free local iteration *(Note: LivePortrait **Animals** needs `nvcc` or Colab)* |
| **5. Wan 2.2 / TRELLIS (Colab CUs)** | **~$0.10–$0.50/shot** — Colab A100/L4 | **Wan 2.2 / Wan-Animate:** 10–15% hero/action I2V shots; **TRELLIS:** Turning Nano Banana 3 plates into reusable 3D GLB / Gaussian splat sets | Breaks the 12 GB VRAM + `nvcc` ceiling without upgrading hardware |
| **6. Kling (Paid API)** | **$$** — Credits | **Only absolute money shots** where bespoke motion quality is irreplaceable | Save 80–90% of budget by reserving Kling for 2–4 signature shots |

---

## Shot-by-Shot Matrix (`projects/002_sundsvall_future/storyboard.md`)

| Act / Shot | Time | Description | Primary Pipeline | Backup / Upgrade |
| --- | --- | --- | --- | --- |
| **Act I — Shot 1** | 0:00–0:10 | Cat in the rain close-up (slow blink, beads of rain) | **2D Rig + Rhubarb** (blink/rain overlay) *or* **LivePortrait Animals (Colab)** | **Wan 2.2 I2V (Colab)** |
| **Act I — Shot 2** | 0:10–0:26 | Stenstan / Storgatan wide tracking shot + overhead maglev | **Blender Cel (local)** + 2.5D cat card / maglev mesh | **Three.js** for pre-vis |
| **Act I — Shot 3** | 0:26–0:42 | Stora Torget square + wealthy residents under umbrellas | **Blender Cel (local)** with **TRELLIS** props (Colab) + 2.5D silhouettes | **Wan 2.2 I2V (Colab)** for umbrella walk |
| **Act I — Shot 4** | 0:42–0:55 | Sundsvall Resecentrum + gliding autonomous transit pod | **Blender Cel (local)** or **Three.js (local)** | — |
| **Act II — Shot 5** | 0:55–1:07 | Cat reflection in rain-beaded terminal glass | **2D Rig + animated rain shader (local)** | **Wan 2.2 I2V (Colab)** |
| **Act II — Still 1** | 1:07–1:23 | "Graceful Downsizing" clinic (human protagonist, quiet drift) | **2D Rig / parallax drift (local)** + **LivePortrait Humans** (optional micro-blink) | — |
| **Act II — Still 2** | 1:23–1:35 | White cat beneath towering stone walls & Norra Berget | **2D Rig + parallax pull-back (local)** | — |
| **Act II — Shot 6** | 1:35–1:45 | Cat trotting down damp cobblestone slope to Selångersån | **Wan 2.2 I2V (Colab)** (organic quadruped walk) | **Kling** if hero motion needed |
| **Act III — Shot 7** | 1:45–2:05 | Selångersån river embankment + distant Welfare Towers | **Blender Cel (local)** (water reflections + fog) + 2.5D cat | **TRELLIS** church/tower silhouettes |
| **Act III — Silent 1** | 2:05–2:13 | Numbered Welfare Tower corridor dolly (strobing light) | **Blender Cel (local)** — brutalist corridor excels in 3D! | **Three.js** |
| **Act III — Silent 2** | 2:13–2:21 | Frosted glass silhouette + palm pressing weakly | **Wan 2.2 I2V (Colab)** (eerie human hand/body motion) | **Kling** (money shot #1) |
| **Act III — Silent 3** | 2:21–2:29 | Abandoned meal tray + neural visor flickering on slumped arm | **Blender Cel (local)** + procedural visor flicker + 2D plate | **Wan 2.2 I2V (Colab)** |
| **Act III — Silent 4** | 2:29–2:37 | Upward tilt on colossal Welfare Tower facade | **Blender Cel (local)** / **Three.js (local)** | — |
| **Act III — Shot 8** | 2:37–2:55 | Cat rises, shakes raindrop, walks into warm glowing doorway | **Wan 2.2 I2V (Colab)** (door-open lighting shift + cat) | **Kling** (money shot #2) |
| **Act IV — Shot 9** | 2:55–3:15 | Inside the Sanctuary (oscilloscope hum, cat curls up on sofa) | **Blender Cel (local)** + animated oscilloscope texture | **2D Rig** |
| **Act IV — Shot 10** | 3:15–3:45 | Caretaker's healthy hands gently placing riveted neural helmet | **Wan 2.2 I2V (Colab)** (split into 2–3 tight 5s cuts) | **Kling** (money shot #3 — emotional core) |
| **Act V — Shot 11** | 3:45–3:53 | Golden oscilloscope rings dissolving into summer water | **Three.js / FFmpeg shader transition (local)** | — |
| **Act V — Shot 12** | 3:53–4:12 | Human protagonist petting white cat by sunlit waterfront | **Wan 2.2 I2V (Colab)** | **Kling** (optional) |
| **Act V — Shot 13** | 4:12–4:24 | Cat walks to water's edge; human watches with quiet wonder | **LivePortrait Humans (local)** for human wonder + **2D/Blender** | **Wan 2.2 I2V (Colab)** |
| **Act V — Shot 14** | 4:24–4:39 | Cat steps out onto shimmering water toward distant Jesus figure | **Kling (money shot #4 — climax!)** | **Wan 2.2 I2V (Colab)** |
| **Act V — Shot 15** | 4:39–4:46 | Brief reaction cut back to human protagonist | **LivePortrait Humans (local)** or **2D Rig (local)** | — |
| **Act V — Shot 16** | 4:46–5:00 | Final reality reveal: Caretaker's chin/beard tilt + fade out | **2D Rig slow tilt (local)** or **Wan 2.2 I2V (Colab)** | **Kling** if subtle breathing needed |

---

## Budget Allocation Target

- **~65–70% of runtime** → Local `$0` (**Blender Cel + Three.js + 2D Rig/Rhubarb + LivePortrait Humans**)
- **~20–25% of runtime** → **Google Colab CUs** (`Wan 2.2` / `Wan-Animate` I2V + `TRELLIS` 3D set assets)
- **~10% of runtime (3–4 shots)** → **Kling** (only the absolute emotional/motion money shots: Act III Shot 8 doorway / Silent 2 frosted glass, Act IV Shot 10 helmet hands, Act V Shot 14 walking on water)
