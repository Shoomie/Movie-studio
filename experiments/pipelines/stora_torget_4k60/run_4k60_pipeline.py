#!/usr/bin/env python3
"""Run 3 full 7-second (168f) PixRenderer passes -> optical-flow 60fps -> crisp 4K (3840x2160) exports."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

BASE = Path("/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_4k60")
OUT = BASE / "locked_7s"
OUT.mkdir(parents=True, exist_ok=True)

PY = "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/PixRenderer/.venv/bin/python"
RUNNER = "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/sundsvall_scene/render_pixrenderer_lowvram.py"
PROMPT = "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/prompt_stora_torget_90s.txt"
CACHE = "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/cache"
REF_BIBLE = "/run/media/simon/Dunderdisken/Programmering/Anime/projects/002_sundsvall_future/references/final_bible/02_sundsvall_stora_torget_LOCKED.jpg"
NB3_FRAME0 = "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/out_strength_test/frame_0001_nb3_overpaint.jpg"
STRUCT = str(OUT / "stora_torget_7s_blender.mp4")

def run(cmd: list[str], label: str) -> None:
    t0 = time.perf_counter()
    print(f"\n=== [{label}] ===", flush=True)
    subprocess.run(cmd, check=True)
    print(f"=== [{label}] done in {time.perf_counter() - t0:.1f}s ===", flush=True)

def main() -> None:
    # 1) Render 3 full-7s (168f) PixRenderer passes sequentially (1.86 GB VRAM each, reused CPU prompt cache!)
    p_s085 = OUT / "pass1_s085_ref_24fps.mp4"
    p_s050 = OUT / "pass2_s050_ref_24fps.mp4"
    p_hero = OUT / "pass3_s068_firstframe_nb3_24fps.mp4"

    if not p_s085.exists():
        run([PY, RUNNER, "--structure", STRUCT, "--prompt", PROMPT, "--reference-image", REF_BIBLE,
             "--out", str(p_s085), "--cache-dir", CACHE, "--strength", "0.85", "--seed", "7", "--max-frames", "168"],
            "PixRenderer 0.85 ref (168f)")
    if not p_s050.exists():
        run([PY, RUNNER, "--structure", STRUCT, "--prompt", PROMPT, "--reference-image", NB3_FRAME0,
             "--out", str(p_s050), "--cache-dir", CACHE, "--strength", "0.50", "--seed", "7", "--max-frames", "168"],
            "PixRenderer 0.50 ref NB3 (168f)")
    if not p_hero.exists():
        run([PY, RUNNER, "--structure", STRUCT, "--prompt", PROMPT, "--first-frame", NB3_FRAME0,
             "--out", str(p_hero), "--cache-dir", CACHE, "--strength", "0.68", "--seed", "7", "--max-frames", "168"],
            "PixRenderer 0.68 first-frame NB3 (168f)")

    # 2) Optical-flow interpolate 24->60fps at 1280x704 (fast!), then sharp Lanczos+unsharp upscale to 4K (3840x2160)
    def to_60fps_1080(src: Path, dst: Path) -> None:
        if dst.exists():
            return
        run(["ffmpeg", "-y", "-i", str(src),
             "-vf", "minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
                    "scale=1920:1080:flags=lanczos+accurate_rnd+full_chroma_int,"
                    "unsharp=5:5:0.55:5:5:0.0",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "fast",
             "-movflags", "+faststart", str(dst)],
            f"60fps 1080p {dst.name}")

    # Standalone FULL 4K 60fps HERO video (3840x2160 @ 60 fps)
    hero_4k60 = OUT / "stora_torget_hero_4k60.mp4"
    run(["ffmpeg", "-y", "-i", str(p_hero),
         "-vf", "minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
                "scale=3840:2160:flags=lanczos+accurate_rnd+full_chroma_int,"
                "unsharp=5:5:0.75:5:5:0.0",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "15", "-preset", "medium",
         "-movflags", "+faststart", str(hero_4k60)],
        "Standalone 4K60 HERO")

    # 4-way 4K60 comparison grid (each quadrant is a FULL crisp 1920x1080 @ 60fps!)
    b_60 = OUT / "blender_1080p60.mp4"
    s85_60 = OUT / "s085_1080p60.mp4"
    s50_60 = OUT / "s050_1080p60.mp4"
    hr_60 = OUT / "hero_1080p60.mp4"
    to_60fps_1080(Path(STRUCT), b_60)
    to_60fps_1080(p_s085, s85_60)
    to_60fps_1080(p_s050, s50_60)
    to_60fps_1080(p_hero, hr_60)

    grid_4k60 = OUT / "comparison_4way_4k60.mp4"
    draw = (
        "[0:v]drawbox=x=24:y=24:w=520:h=54:color=black@0.65:t=fill,"
        "drawtext=text='Blender 5.3 EEVEE (7s dramatic pan)':x=40:y=38:fontsize=24:fontcolor=white[v0];"
        "[1:v]drawbox=x=24:y=24:w=540:h=54:color=black@0.65:t=fill,"
        "drawtext=text='PixRenderer ref (strength 0.85)':x=40:y=38:fontsize=24:fontcolor=white[v1];"
        "[2:v]drawbox=x=24:y=24:w=560:h=54:color=black@0.65:t=fill,"
        "drawtext=text='PixRenderer ref NB3 (strength 0.50)':x=40:y=38:fontsize=24:fontcolor=white[v2];"
        "[3:v]drawbox=x=24:y=24:w=620:h=54:color=black@0.65:t=fill,"
        "drawtext=text='PixRenderer FIRST-FRAME NB3 (0.68)':x=40:y=38:fontsize=24:fontcolor=0xFFD166[v3];"
        "[v0][v1][v2][v3]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[out]"
    )
    run(["ffmpeg", "-y",
         "-i", str(b_60), "-i", str(s85_60), "-i", str(s50_60), "-i", str(hr_60),
         "-filter_complex", draw, "-map", "[out]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "medium",
         "-movflags", "+faststart", str(grid_4k60)],
        "4-Way 4K60 Grid")

    # Crisp 4K mid-frame still for instant visual verification
    run(["ffmpeg", "-y", "-ss", "3.5", "-i", str(grid_4k60), "-frames:v", "1", str(OUT / "comparison_4way_4k.png")],
        "Extract 4K comparison mid-frame")
    run(["ffmpeg", "-y", "-ss", "3.5", "-i", str(hero_4k60), "-frames:v", "1", str(OUT / "hero_4k_mid.png")],
        "Extract 4K hero mid-frame")
    print("\nALL 4K60 DELIVERABLES COMPLETE!", flush=True)


if __name__ == "__main__":
    main()
