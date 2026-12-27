# End-to-End Production Workflow

A 6-stage pipeline engineered for visual, narrative, and sonic consistency across multi-clip generative anime short films.

---

## Stage 1 — Concept, World Contrast & Storyboard
- Define the **emotional turn** (what the audience thinks they are watching at 0:10 vs. what they realize at 1:10).
- Separate visual worlds explicitly if the story spans realities or timelines (e.g., *World A: muted rainy 1995 cyberpunk future* vs. *World B: warm, intact present-day memory*).
- Plan **short, focused scenes (10–20s each)** instead of one monolithic 45s clip:
  - Prevents reference-sheet dilution across too many locations.
  - Lets you re-roll one weak scene cheaply at `480p` without losing the rest.
  - Allows exact frame handoffs and motivated transitions between scenes.
- Lock **dialogue & audio strategy** upfront: for multi-scene films with recurring voices or continuous music, always choose **Option B (Standalone Audio Pipeline)** so Kling focuses 100% on cinematography and ambient SFX while voices and music stay completely consistent across cuts.

## Stage 2 — Visual Bible & Style-Locked Reference Plates
- Gather real-world location/character photos into `references/raw_photos/` and inspect them as a contact sheet.
- Generate **all key plates first** with Nano Banana 3 using a **2-image input** (`Image 1 = locked Style Anchor`, `Image 2 = real photo layout`) — never accept "photographic background + cel character" bleed or glossy digital AI shine.
- Check **scale, anatomy, and framing** on every still before animating:
  - Keep character proportions physically faithful to real furniture/architecture.
  - Avoid awkward static disembodied hands in reference stills — place props (e.g. a headset/helmet) naturally on a surface and let Kling animate the hands reaching in during video generation.

## Stage 3 — Reference Sheets & Kling 4.5 Draft Renders (`480p`)
- Use `scripts/make_reference_sheet.py` for multi-location/multi-character scenes (1920×1080, strictly watermark-free, black outer padding, zero text labels).
- When a single plate *is* the exact opening frame of a scene (e.g., Scene 4 living room), pass it **directly as `first_image`** without a Reference Sheet prefix — this eliminates opening reference-sheet frames completely.
- Always specify **explicit `duration`**, **`resolution="480p"`**, **`aspect_ratio="16:9"`**, and **`imageCount="1"`**.
- For Option B audio, explicitly state in every Kling prompt: `STRICTLY NO SPOKEN DIALOGUE, NO HUMAN VOICES, AND NO BACKGROUND MUSIC—pure realistic environmental sound effects only.`
- Record every returned `generationId` and `workRef` in the project `README.md` (drafts remain eligible for `1080p` upgrade via `draft_to_final_video` for 14 days).

## Stage 4 — Forensic Visual Inspection & Surgical Recut
- Run `scripts/inspect_video.py` on every raw Kling clip immediately after download:
  1. Locate the exact first clean full frame after any Reference Sheet zoom (`opening_36.png`).
  2. Inspect the 1fps contact sheet (`summary.png`) for continuity errors, duplicated locations, or soft opening frames.
  3. Run FFmpeg scene-change detection (`gt(scene,0.28)`) to map exact internal cut timestamps before planning voice cues.
- Remove duplicate transitions (e.g., cutting a redundant street intro when the prior scene already ended on that street).
- Use gentle contemplative speed adjustments (`1.3x–1.6x` slow-down only on silent atmospheric walks/push-ins) if a dramatic narration beat needs extra breathing room.

## Stage 5 — Standalone Studio Audio, DSP & Frame-Locked Subtitles
- Design **persistent custom character voices** once via `gemini-3.8-flash-tts` (`voices.create`, `store=True`) and log their IDs in `shared/voices/voices_registry.json`.
- Direct each line individually with `speech_metadata.style` + inline `<breath>` / `<short pause>` tags.
- Verify every generated WAV with `scripts/whisper_align.py` to catch misreads and extract exact internal pause timestamps for multi-line subtitles.
- Process voices with true psychoacoustic DSP (`scripts/dsp_audio_toolkit.py`):
  - **Narrator vs. In-Scene Character**: Same `voice_id`, shifting from subtle hall presence to dry intimate room acoustics for the reveal.
  - **Internal Memory Echoes**: Warm low-mid bandpass (`140–1950Hz`) + lush stereo **convolution reverb** (`2.4–2.6s` smooth pink-noise tail) — *never* narrow megaphone bandpass or discrete metallic `aecho` delays.
  - **Telephone Receiver**: Clean dry bandpass (`340–3300Hz`), subtle saturation, zero reverb, slight ear-side pan.
- Layer a continuous ambient bed (e.g., outdoor rain → muffled indoor window rain) across scene cuts and apply smooth **sidechain ducking** (`-4 to -5 dB`) on the musical score whenever dialogue speaks.

## Stage 6 — Final Master, `1080p` Upscale & Delivery
- Verify the complete `480p` mastered film end-to-end (visual cuts, emotional beats, subtitle legibility & timing).
- Optionally upscale all approved `480p` drafts to **`1080p`** via Kling's `draft_to_final_video` (preserving exact motion & timing) and re-run the exact same assembly script at `1920×1080`.
- Export a `<20 MB` 2-pass H.264 `+faststart` copy with `scripts/export_discord.py` for Discord sharing while preserving the lossless/high-CRF master.
