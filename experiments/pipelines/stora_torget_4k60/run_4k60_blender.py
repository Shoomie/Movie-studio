#!/usr/bin/env python3
"""Open stora_torget.blend (whose Frame 1 matches frame_0001_nb3_overpaint.jpg pixel-for-pixel!),
hide low-poly ico-sphere tree crowns, extend the slow dramatic pan to 168 frames (7.0 s @ 24 fps),
and render crisp 1080p MP4."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import bpy

OUT_DIR = Path("/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_4k60/locked_7s")
FRAMES_DIR = OUT_DIR / "frames"
FRAMES_DIR.mkdir(parents=True, exist_ok=True)
BLEND_SRC = "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/out/stora_torget.blend"
FRAMES = 168
FPS = 24


def main() -> None:
    bpy.ops.wm.open_mainfile(filepath=BLEND_SRC)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = FRAMES
    scene.render.fps = FPS
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = 16

    # Hide low-poly green tree crowns so PixRenderer reads clean bare trunks
    for obj in bpy.data.objects:
        if obj.name.startswith("TreeCrown_"):
            obj.hide_render = True

    # Keep Frame 1 EXACTLY aligned to frame_0001_nb3_overpaint.jpg, then slower dramatic 7s pan
    cam = bpy.data.objects["StoraTorgetCam"]
    target = bpy.data.objects["CamTarget"]
    for obj in (cam, target):
        if obj.animation_data:
            obj.animation_data_clear()

    cam.location = (32.0, -20.0, 3.0)
    target.location = (-36.0, -14.0, 8.0)
    cam.keyframe_insert(data_path="location", frame=1)
    target.keyframe_insert(data_path="location", frame=1)

    cam.location = (20.5, -5.5, 2.35)
    target.location = (-44.0, 20.0, 11.2)
    cam.keyframe_insert(data_path="location", frame=FRAMES)
    target.keyframe_insert(data_path="location", frame=FRAMES)

    # Stretch monorail train & rain animations smoothly to 168 frames
    for name, p0, p1 in [
        ("Monorail_Train", (-83.0, -78.0, 31.8), (-76.0, 88.0, 32.8)),
        ("Rain_Root", (0.0, 0.0, 0.0), (3.8, 2.2, -34.0)),
    ]:
        o = bpy.data.objects.get(name)
        if o:
            if o.animation_data:
                o.animation_data_clear()
            o.location = p0
            o.keyframe_insert(data_path="location", frame=1)
            o.location = p1
            o.keyframe_insert(data_path="location", frame=FRAMES)

    # Slightly richer dramatic contrast
    scene.view_settings.exposure = 0.14

    t0 = time.perf_counter()
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(FRAMES_DIR / "frame_####.png")
    bpy.ops.render.render(animation=True)
    print(f"[blender] Rendered {FRAMES} frames @ 1080p in {time.perf_counter() - t0:.1f}s")

    mp4 = OUT_DIR / "stora_torget_7s_blender.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-framerate", str(FPS),
        "-i", str(FRAMES_DIR / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
        "-movflags", "+faststart", str(mp4),
    ], check=True)
    print(f"[done] {mp4}")


if __name__ == "__main__":
    main()
