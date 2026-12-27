#!/usr/bin/env python3
"""Dramatic, slower, low-angle heroic 7.0-second Stora Torget pan in Blender 5.3.1.

Reuses the exact scale-accurate `stora_torget_city.json` (103 OSM buildings) and
frames a lower, wider (24mm), more dramatic diagonal dolly across the wet square:
  - Foreground right: Gustav II Adolf statue silhouetted low on its stepped plinth
  - Midground: octagonal green kiosk, 5-globe vintage streetlamps, wet reflections
  - Center/West: Hirschska huset clock cupola & copper turrets
  - Sky: elevated monorail sky-train gliding across brutalist storm megatowers

Renders 168 base frames (7.0 s @ 24 fps) at 1920x1080 + a crisp 3840x2160 frame 0
for Nano Banana 3 style-locking.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

# Reuse the modular OSM builder cleanly
GIS_DIR = Path(__file__).resolve().parents[1] / "stora_torget_gis"
sys.path.insert(0, str(GIS_DIR))
import build_stora_torget_blender as base  # noqa: E402


def setup_dramatic_camera(scene: bpy.types.Scene, col: bpy.types.Collection, frames: int) -> None:
    cam_d = bpy.data.cameras.new("DramaticHeroCam")
    cam_d.lens = 24.0  # Wider theatrical lens for grander scale & taller towers
    cam_d.clip_end = 900.0
    cam = bpy.data.objects.new("DramaticHeroCam", cam_d)
    base.link_obj(cam, col)
    scene.camera = cam

    target = bpy.data.objects.new("DramaticTarget", None)
    base.link_obj(target, col)
    track = cam.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # Low heroic angle, very slow & stately 7-second arc pan past the statue toward Hirschska huset
    cam.location = (22.0, -18.5, 1.85)
    target.location = (-34.0, -7.0, 9.2)
    cam.keyframe_insert(data_path="location", frame=1)
    target.keyframe_insert(data_path="location", frame=1)

    cam.location = (18.5, -10.5, 2.05)
    target.location = (-38.0, 12.5, 11.4)
    cam.keyframe_insert(data_path="location", frame=frames)
    target.keyframe_insert(data_path="location", frame=frames)


def main() -> None:
    t0 = time.perf_counter()
    out_dir = Path("/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_4k60/blender")
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    city_path = GIS_DIR / "data" / "stora_torget_city.json"
    city = json.loads(city_path.read_text(encoding="utf-8"))

    frames = 168  # 7.0 s @ 24 fps
    fps = 24

    base.clear_scene()
    scene = bpy.context.scene
    c_city = base.get_or_create_collection("City_OSM")
    c_hero = base.get_or_create_collection("StoraTorget_Hero")
    c_fx = base.get_or_create_collection("Atmosphere_FX")

    mats = {
        "brick_red_hero": base.make_facade_mat("BrickHero", (0.46, 0.15, 0.11), grid_x=0.26, grid_z=0.26, lit_prob=0.60),
        "brick_red": base.make_facade_mat("BrickRed", (0.35, 0.14, 0.11), lit_prob=0.44),
        "stone_ochre": base.make_facade_mat("StoneOchre", (0.50, 0.39, 0.24), lit_prob=0.48),
        "plaster_cream_hero": base.make_facade_mat("CreamHero", (0.55, 0.49, 0.39), lit_prob=0.52),
        "plaster_cream": base.make_facade_mat("PlasterCream", (0.46, 0.42, 0.35), lit_prob=0.38),
        "stone_warm": base.make_facade_mat("StoneWarm", (0.38, 0.33, 0.27), lit_prob=0.40),
        "stone_slate": base.make_facade_mat("StoneSlate", (0.20, 0.25, 0.31), lit_prob=0.46),
        "megatower": base.make_facade_mat("MegaTower", (0.045, 0.068, 0.098), win_warm=(0.42, 0.88, 1.0), grid_x=0.14, grid_z=0.18, lit_prob=0.24),
        "roof_slate": base.make_bsdf_mat("RoofSlate", (0.08, 0.10, 0.13), roughness=0.40),
        "copper_verdigris": base.make_bsdf_mat("CopperVerdigris", (0.12, 0.34, 0.30), roughness=0.44, metallic=0.38),
        "wet_plaza": base.make_wet_plaza_mat(),
        "stone_plinth": base.make_bsdf_mat("StonePlinth", (0.16, 0.16, 0.17), roughness=0.58),
        "bronze": base.make_bsdf_mat("Bronze", (0.11, 0.17, 0.15), roughness=0.34, metallic=0.88),
        "iron_dark": base.make_bsdf_mat("IronDark", (0.04, 0.05, 0.06), roughness=0.42, metallic=0.78),
        "kiosk_green": base.make_bsdf_mat("KioskGreen", (0.09, 0.24, 0.19), roughness=0.48),
        "concrete_dark": base.make_bsdf_mat("ConcreteDark", (0.12, 0.14, 0.17), roughness=0.52),
        "train_body": base.make_bsdf_mat("TrainBody", (0.20, 0.24, 0.30), roughness=0.32, metallic=0.45),
        "lamp_glow": base.make_bsdf_mat("LampGlow", (1.0, 0.84, 0.52), emission=(1.0, 0.74, 0.36), emission_strength=11.0),
        "clock_glow": base.make_bsdf_mat("ClockGlow", (1.0, 0.90, 0.65), emission=(1.0, 0.82, 0.42), emission_strength=7.5),
        "cyan_neon": base.make_bsdf_mat("CyanNeon", (0.18, 0.94, 1.0), emission=(0.16, 0.90, 1.0), emission_strength=8.5),
        "amber_neon": base.make_bsdf_mat("AmberNeon", (1.0, 0.56, 0.16), emission=(1.0, 0.50, 0.12), emission_strength=7.5),
        "rain": base.make_bsdf_mat("Rain", (0.74, 0.84, 0.94), emission=(0.68, 0.80, 0.94), emission_strength=0.40),
        "tree_bark": base.make_bsdf_mat("TreeBark", (0.09, 0.07, 0.06), roughness=0.86),
        "tree_crown": base.make_bsdf_mat("TreeCrown", (0.08, 0.11, 0.10), roughness=0.80),
    }

    bpy.ops.mesh.primitive_plane_add(size=540.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "Ground_WetPlaza"
    ground.data.materials.append(mats["wet_plaza"])
    base.link_obj(ground, c_city)

    hirschska = None
    for b in city["buildings"]:
        base.extrude_building(b, mats.get(b["palette"], mats["stone_ochre"]), mats["roof_slate"], c_city)
        if "hirsch" in b["name"].lower():
            hirschska = b

    # Only keep bare trunks (no low-poly green ico-spheres that confuse PixRenderer!)
    for i, tr in enumerate(city.get("trees", [])):
        tx, ty = tr["pos"]
        if math.hypot(tx - 21.0, ty + 15.0) < 10.0 or abs(tx) > 120 or abs(ty) > 120:
            continue
        base.add_cyl(f"TreeTrunk_{i}", (tx, ty, 3.0), 0.22, 6.0, mats["tree_bark"], c_city, verts=6)

    for lm in city.get("landmarks", []):
        if lm.get("memorial") == "statue" or "gustav" in lm.get("name", "").lower():
            base.build_statue(tuple(lm["pos"]), c_hero, mats)

    if hirschska is not None:
        base.build_hirschska_cupola(tuple(hirschska["centroid"]), float(hirschska["height"]), c_hero, mats)

    lamp_coords = [
        (-28.0, -24.0, True), (-28.0, -2.0, True), (-28.0, 20.0, True),
        (-10.0, -24.0, False), (8.0, -24.0, True),
        (-8.0, 24.0, True), (12.0, 24.0, False),
    ]
    for i, (lx, ly, lit) in enumerate(lamp_coords):
        base.build_vintage_lamp(f"Lamp_{i}", (lx, ly), c_hero, mats, add_light=lit)

    base.build_kiosk((-26.0, -11.0), c_hero, mats)
    base.add_box("Sign_SARSAM", (-39.5, -18.0, 4.4), (0.3, 5.2, 1.3), mats["amber_neon"], c_hero)
    base.add_box("Sign_CYAN_1", (-39.2, 22.0, 9.2), (0.3, 1.2, 4.2), mats["cyan_neon"], c_hero)
    base.add_box("Sign_CYAN_2", (-24.0, -34.0, 8.6), (1.2, 0.3, 3.8), mats["cyan_neon"], c_hero)

    base.build_monorail_and_train(c_hero, mats, frames)
    base.build_skyline(c_hero, mats)
    base.build_rain(c_fx, mats, frames)

    # Moodier, higher-contrast theatrical lighting
    class _Args:
        res_x, res_y, samples = 1920, 1080, 16
    _Args.fps = fps
    _Args.frames = frames
    base.setup_world_and_render(scene, _Args)
    scene.view_settings.exposure = 0.08
    nt = scene.world.node_tree
    for n in nt.nodes:
        if n.type == "BACKGROUND":
            n.inputs["Color"].default_value = (0.11, 0.17, 0.25, 1.0)
            n.inputs["Strength"].default_value = 1.25

    setup_dramatic_camera(scene, c_hero, frames)

    blend_path = out_dir / "stora_torget_dramatic.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"[build] Dramatic scene ready in {time.perf_counter() - t0:.2f}s -> {blend_path}")

    # 1) Render a razor-sharp 4K Frame 1 for Nano Banana 3 overpainting
    scene.frame_set(1)
    scene.render.resolution_x = 3840
    scene.render.resolution_y = 2160
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(out_dir / "frame_0001_4k.png")
    bpy.ops.render.render(write_still=True)

    # 2) Render full 168-frame 1080p sequence (crisp source for PixRenderer + 4K comparison)
    t_r = time.perf_counter()
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.filepath = str(frames_dir / "frame_####.png")
    bpy.ops.render.render(animation=True)
    render_s = time.perf_counter() - t_r
    print(f"[render] {frames} frames @ 1080p in {render_s:.2f}s ({render_s / frames:.3f} s/frame)")

    mp4_path = out_dir / "stora_torget_dramatic_blender.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-framerate", str(fps),
        "-i", str(frames_dir / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
        "-movflags", "+faststart", str(mp4_path),
    ], check=True)
    print(f"[done] {mp4_path}")


if __name__ == "__main__":
    main()
