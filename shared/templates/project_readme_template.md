# Project `XXX` — `<Title>`

- **Date**: `YYYY-MM-DD`
- **Status**: `Draft (480p)` / `Final Master (1080p)`
- **Total Runtime**: `XX.Xs`
- **Kling `taskTraceId`**: `<UUIDv7>`

## Concept & Emotional Arc
*(2–3 sentences describing the core narrative turn and visual contrast.)*

## Kling 4.5 Generation Manifest
*(Keep `generationId` and `workRef` so `480p` drafts can be upgraded to `1080p` via `draft_to_final_video` within 14 days.)*

| Scene | Duration | Resolution | `generationId` | Trim Frame (`n`) | Notes |
| --- | --- | --- | --- | --- | --- |
| Scene 1 | `18s` | `480p` | `...` | `0` | ... |

## Audio & Voices
- **TTS Model**: `gemini-3.8-flash-tts`
- **Voices Used**: *(list `voice_...` IDs from `shared/voices/voices_registry.json`)*
- **Score**: *(Lyria 3.5 / custom piano & cello score)*

## Deliverables (`outputs/`)
- `outputs/<name>_480p.mp4` — Master draft
- `outputs/<name>_discord.mp4` — `<20 MB` 2-pass H.264 `+faststart` copy

## Post-Mortem & Lessons Learned
- What worked best:
- What to improve next project:
