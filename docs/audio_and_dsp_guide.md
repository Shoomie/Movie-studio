# Audio, Voice Acting & Psychoacoustic DSP Guide

Hard-won lessons from building a compelling, emotionally believable anime soundtrack independently of Kling's per-clip audio.

---

## 1. Why Option B (Standalone Audio) Wins for Multi-Scene Films
When a story spans 4–5 separate Kling clips:
- Per-clip Kling voices subtly drift in age, timbre, and room tone between scenes.
- Per-clip Kling music restarts abruptly at every cut.
- **Option B solves both**: Kling renders rich, frame-synced **environmental SFX** (rain, wet footsteps, door latches, CRT hum, VR chimes, sobs, smartphone ringing), while we control **locked character voices**, **continuous ambient room/rain beds**, **unbroken musical score**, and **millisecond-accurate subtitles** in post.

---

## 2. Persistent Acted Voices with `gemini-3.8-flash-tts`
- **Never use flat screen-reader TTS (`edge-tts`, etc.) for emotional drama**: Pitching or slowing down a robotic announcer produces an unengaged, unsympathetic read that breaks immersion instantly.
- **Design once, lock forever (`POST /v1beta/voices`, `store: true`)**:
  - Put immutable traits (age, gender, warmth, vocal texture) inside the voice persona once, save the returned `voice_...` ID in `shared/voices/voices_registry.json`, and reuse it across every scene.
- **Direct every line individually (`speech_metadata.style`)**:
  - Keep persona out of `style`; put **emotion, pace, and intention** in `style` (e.g., `"hurt, emotionally exhausted, voice trembling softly on the verge of tears"` vs. `"soft, hesitant, warm and deeply loving"`).
  - Use inline English angle-bracket tags sparingly for natural human rhythm: `<breath>`, `<sigh>`, `<short pause>`.
- **Always verify with Whisper (`scripts/whisper_align.py`)** right after generation to catch any misread kanji/words and capture exact internal pause timestamps for clean multi-line subtitles.

---

## 3. Psychoacoustic DSP — How to Avoid the "Train Station PA" Trap

### Internal Psychological Memory Echoes (Fights / Regrets)
- **What NOT to do**: Narrow megaphone bandpass (`380–2600Hz`) + discrete `ffmpeg aecho` slapback taps (`140|290|460ms`). That recreates a concrete train-station public-address speaker!
- **What WORKS (Cinema Memory DSP)**:
  1. Start with a genuinely acted, vulnerable/tearful vocal take.
  2. Preserve warm low-mid chest body (`140Hz–1950Hz` gentle 2nd-order Butterworth bandpass — softly rolling off crisp top-end presence without making it thin or tinny).
  3. Convolve with a **smooth, dense stereo pink-noise impulse response** (`2.4–2.6s` RT60, `45ms` soft pre-bloom, low-passed at `1650Hz`, zero discrete delay taps) using `scipy.signal.fftconvolve`.
  4. Blend ~`40%` warm muffled dry + `90%` lush stereo dream tail, and tuck it ~`4–6 dB` below the narrator inside the rain so it feels like a phantom floating *inside the mind*.

### Narrator → Physical Presence Reveal (Same `voice_id`)
- **Narrator scenes**: Keep natural warmth (`highpass 75Hz`, subtle `+2 dB` around `180Hz`) with ~`22%` subtle dark hall convolution tail (`1.1s`).
- **Physical reveal in the room**: Drop the hall tail completely (`0–10%` tight `0.35s` room reflection) and nudge slight proximity warmth — the audience subconsciously feels the voice step out of narration and sit right beside the couch.

### Incoming Phone Call Psychology & Earpiece EQ
- **Script detail**: When someone calls *you* and you answer silently (too choked up to speak), they do **not** say *"Hello?"* (*Moshi moshi?* — which sounds like they are answering *your* outgoing call!). Have them wait half a beat and gently say only *"Honey...?"* (**「……あなた？」**).
- **Phone DSP**: Realistic smartphone receiver bandpass (`340–3300Hz`, 3rd-order), **zero reverb**, subtle warm soft-clipping (`tanh`), gently panned toward the ear holding the phone, ducking background SFX slightly so it lands in hushed intimacy.

---

## 4. Continuity, Score & Mixing
- **Continuous Ambience Bed**: Bridge cuts across outdoor scenes with a single unbroken low-level rain/night-air bed that smoothly crossfades to muffled indoor rain (`lowpass 950Hz`) once the character steps inside.
- **Automatic Sidechain Ducking**: Compute a smoothed `0.35s` envelope of the combined voice track and smoothly dip the musical score by `~4.5 dB` whenever anyone speaks — keeps music lush during silent beats and dialogue effortless to hear.
- **Subtitles**: Style distant memory echoes differently from primary dialogue (e.g., softer off-white italics `Echo` vs. crisp bold white `Main`) so viewers instantly read the psychological layer on sight.
