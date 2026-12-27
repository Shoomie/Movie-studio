# Style Bible & Prompting Guide

Practical rules learned from iterating photo-to-anime restyling (Nano Banana 3) and multi-image video generation (Kling 4.5 Preview).

---

## 1. Defeating "Photo-Filter Realism" & "AI Gloss"

When restyling real photographs into 1980s–90s cel animation, two failure modes appear repeatedly:

### Failure Mode A: Photographic Background + 2D Character Sticker
- **Cause**: Asking only for *"exact structural fidelity from the photo in anime style"* often preserves raw photographic brick/asphalt/wall textures while only cel-shading the foreground subject.
- **Fix — The 2-Image Anchor Method**:
  1. Always pass **Image 1 = an already-verified 100% hand-drawn 90s cel Style Anchor** (from `shared/style_anchors/`).
  2. Pass **Image 2 = your real photograph** (for architecture/layout/likeness).
  3. Explicitly instruct: *"Completely redraw and hand-paint Image 2 from scratch in the EXACT 100% 2D late-1980s / mid-1990s Japanese theatrical cel-animation style of Image 1 (bold hand-inked black outlines on every structure and object, hand-painted gouache brushwork, subtle 35mm cel film grain, ZERO photographic textures)."*

### Failure Mode B: Glossy "Modern AI Shine" on Skin & Hands
- **Cause**: Default anime prompts produce smooth airbrushed skin gradients, waxy highlights, and overly bright warm peach skin tones that clash violently with gritty 90s backgrounds.
- **Fix — Explicit Matte Celluloid Constraints**:
  - Specify: *"Eliminate ALL smooth airbrushed gradients, ALL waxy/plastic skin shine, and ALL bright specular highlights on cheeks/nose."*
  - Require: *"Strictly flat matte 2-tone cel shadow blocks with crisp dark ink boundaries, subtle raw pen hatching in deep shadows, muted desaturated natural skin tones, dusty analog 35mm film grain, and dim atmospheric lighting matching the scene."*
  - Reference real matte 1990s touchstones: *Ghost in the Shell (1995)*, *Patlabor 2 (1993)*, *Jin-Roh (1999)*, *Monster*.

---

## 2. Grounded Future Remodeling vs. Faithful Memory Worlds

- **Cyberpunk Future (World A)**: Never settle for generic sci-fi skyscrapers in the far background while leaving the foreground untouched. Upgrade **immediate surroundings** while keeping the real architecture recognizable:
  - Wrap steel conduit pipes and junction boxes onto real brick facades and bridge guardrails.
  - Add weathered metal rain canopies, glowing cyan biometric door keypads, steaming street grates, boxy 90s-retro cars, elevated monorails behind historic buildings, and wet neon reflections.
- **Faithful Memory (World B)**: Keep **zero** futuristic elements. Redraw every real object from the room photo (keyboard, desk mat, glass, monitors, bookshelf, mirror, curtains) in the exact same matte 90s cel ink weight, shifting only the **color temperature** from cold slate-rain to warm comforting indoor tungsten.

---

## 3. Kling 4.5 Preview (`kling-video-v4_5_preview`) Prompting Rules

- **Direct `first_image` vs. Stitched Reference Sheet**:
  - If a single plate is literally the exact opening shot of the scene, pass it **directly as `first_image`** (no `REFERENCE SHEET.` prefix, no `workflowSource`). Result: **zero opening sheet frames to trim**.
  - If a scene needs 2–4 distinct locations or character close-ups, stitch a clean **1920×1080 watermark-free sheet** (`scripts/make_reference_sheet.py`), set `workflowSource="kling-45-preview-multi-image-ref-video_m_kling"`, prepend the exact `REFERENCE SHEET.` boundary prefix + deterministic spatial **Panel Map** (`Left column`, `Right column`, `Row 1, 1st from left`), and **always inspect/trim opening frames** afterward.
- **Preventing Sheet Leak**:
  - Never put text labels (`A/B`, `1/2`, subtitles) on a reference sheet.
  - Crop out stray arms, overlapping characters, or cluttered edges from source frames before stitching.
  - Never use a tiny blurry crop as a full-screen opening panel — either generate a dedicated crisp close-up plate or start the scene on the full-resolution wide frame.
- **Option B Audio Discipline**:
  - Explicitly state `STRICTLY NO SPOKEN DIALOGUE, NO HUMAN VOICES, AND NO BACKGROUND MUSIC—pure realistic environmental sound effects only` in every clip when mixing standalone voices/music in post.
  - Always include `No subtitles, no captions, no watermark.` (burn crisp ASS subtitles in post after exact audio alignment).
