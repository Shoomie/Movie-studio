# Storyboard — `<Project Title>`

- **Target Runtime**: `~60–90s`
- **Visual Style Bible**: *(e.g. 1990–1995 matte theatrical cel animation, 35mm film grain, zero AI gloss)*
- **World Contrast**: *(e.g. World A = cold rainy cyberpunk future; World B = warm intact present-day memory)*
- **Audio Architecture**: Option B (Kling ambient SFX only + standalone persistent Gemini 3.8 TTS + DSP + continuous score)

---

## Characters & Voices

| Role | Visual Reference Plate | Voice ID (`voices_registry.json`) | Acoustic Treatment |
| --- | --- | --- | --- |
| Protagonist | `references/style_bible_plates/...` | — | — |
| Narrator / Elder | Off-screen (hands only) | `voice_...` | Subtle hall -> dry intimate room |
| Voice B | Off-screen | `voice_...` | Warm convolution dream tail -> dry phone EQ |

---

## Shot-by-Shot Plan

| Scene | Dur | Reference Input | Screen Direction / Camera | Visual Beat & Micro-Acting | Audio / SFX | Dialogue (Original + EN Sub) |
| --- | --- | --- | --- | --- | --- | --- |
| **Scene 1** | `16s` | Direct / 2-panel | Close-up -> wide follow (away) | Opening hook & world reveal | Drizzle, footsteps | JP / EN |
| **Scene 2** | `18s` | 2-panel | Locked -> tight close-up -> follow | Emotional turn & reaction | Rain, monorail | *(Echo)* / Narrator |
| **Scene 3** | `14s` | Direct | Arrival -> threshold | Quiet pause before transition | Keypad, door click | *(Echo)* |
| **Scene 4** | `18s` | Direct | Slow push-in -> hands -> optical dive | Reveal & reality shift | CRT hum, dive chime | Narrator (in-room) |
| **Scene 5** | `18s` | 2-panel | POV -> medium close-up | Payoff & final silence | Sobs, phone ring | Final line |

## Transition Map

- `S1 -> S2`: `0.55s` cross-dissolve (`fade`)
- `S2 -> S3`: `0.45s` cross-dissolve (`fade`) — *ensure no duplicate street beat!*
- `S3 -> S4`: `0.55s` dip-to-black (`fadeblack`)
- `S4 -> S5`: `0.45s` optical cross-dissolve (`fade`)
- `End`: `1.8s` gentle fade-to-black
