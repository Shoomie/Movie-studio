#!/usr/bin/env python3
"""Headless Blender 4-angle turntable verifier for the Gustav II Adolf Statue.

Renders:
  - out/statue_verify_front.png  (from East, facing statue front)
  - out/statue_verify_left.png   (from South, viewing statue's anatomical right side)
  - out/statue_verify_back.png   (from West, viewing rear cloak & hat brim)
  - out/statue_verify_right.png  (from North, viewing statue's anatomical left & charter scroll)
  - out/statue_360_verify.png    (2x2 labeled turntable comparison sheet)

Run:
    blender --background --python statue_verify.py
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from builders.statue_gustav_adolf import build_statue_gustav_adolf

CITY_JSON = Path("/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/data/stora_torget_city.json")
ALIGN_JSON = ROOT / "gis_alignment.json"
OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _setup_ground_plinth(col: bpy.types.Collection, cx: float, cy: float) -> None:
    """Simple warm-granite square floor under pedestal for crisp contact shadows."""
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(cx, cy, 0.0))
    plane = bpy.context.active_object
    plane.name = "VerifyGround"
    mat = bpy.data.materials.new("VerifyPlazaGranite")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.48, 0.45, 0.42, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.82
    plane.data.materials.append(mat)
    for c in list(plane.users_collection):
        c.objects.unlink(plane)
    col.objects.link(plane)


def _setup_lighting(scene: bpy.types.Scene) -> None:
    world = bpy.data.worlds.new("StatueVerifyWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.50, 0.65, 0.86, 1.0)
    bg.inputs["Strength"].default_value = 1.15
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Golden-hour key sun raking front-right to bring out carved relief & cloak folds
    sun_d = bpy.data.lights.new("VerifySunKey", type="SUN")
    sun_d.energy = 4.2
    sun_d.color = (1.0, 0.92, 0.80)
    sun_d.angle = math.radians(1.4)
    sun = bpy.data.objects.new("VerifySunKey", sun_d)
    sun.rotation_euler = (math.radians(52.0), 0.0, math.radians(-105.0))
    scene.collection.objects.link(sun)

    # Gentle cool sky fill from opposite side so back & shadow angles read clearly
    fill_d = bpy.data.lights.new("VerifySunFill", type="SUN")
    fill_d.energy = 0.85
    fill_d.color = (0.74, 0.84, 1.0)
    fill_d.angle = math.radians(8.0)
    fill = bpy.data.objects.new("VerifySunFill", fill_d)
    fill.rotation_euler = (math.radians(62.0), 0.0, math.radians(65.0))
    scene.collection.objects.link(fill)


def _render_angle(
    scene: bpy.types.Scene,
    cam: bpy.types.Object,
    tgt: bpy.types.Object,
    pos: tuple[float, float, float],
    look: tuple[float, float, float],
    lens: float,
    out_path: Path,
    res: int = 720,
) -> None:
    cam.location = pos
    tgt.location = look
    cam.data.lens = lens
    scene.render.resolution_x = res
    scene.render.resolution_y = res
    scene.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    city = json.loads(CITY_JSON.read_text(encoding="utf-8")) if CITY_JSON.is_file() else {}
    align = json.loads(ALIGN_JSON.read_text(encoding="utf-8")) if ALIGN_JSON.is_file() else None

    col = bpy.data.collections.new("StatueVerify")
    scene.collection.children.link(col)

    objs = build_statue_gustav_adolf(city, align, col, mats={})
    print(f"[statue_verify] Built {len(objs)} statue objects")

    # Compute statue world center & facing basis
    sx, sy = -3.033, -0.957
    facing_rad = 0.0
    if align:
        if align.get("statue_pos"):
            sx, sy = float(align["statue_pos"][0]), float(align["statue_pos"][1])
        if align.get("u_east"):
            facing_rad = math.atan2(float(align["u_east"][1]), float(align["u_east"][0]))
    elif city.get("landmarks"):
        for lm in city["landmarks"]:
            if lm.get("memorial") == "statue" or "gustav" in lm.get("name", "").lower():
                sx, sy = float(lm["pos"][0]), float(lm["pos"][1])
                break

    _setup_ground_plinth(col, sx, sy)
    _setup_lighting(scene)

    # Fast EEVEE preview so we never contend with Cycles GPU jobs
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 24
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.25

    cam_d = bpy.data.cameras.new("VerifyCam")
    cam_d.clip_end = 500.0
    cam = bpy.data.objects.new("VerifyCam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam

    tgt = bpy.data.objects.new("VerifyTarget", None)
    scene.collection.objects.link(tgt)
    tr = cam.constraints.new(type="TRACK_TO")
    tr.target = tgt
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"

    fwd = Vector((math.cos(facing_rad), math.sin(facing_rad), 0.0))
    right = Vector((fwd.y, -fwd.x, 0.0))  # anatomical right (south)
    dist = 9.4
    cam_z = 3.95
    look_z = 4.25

    views = [
        ("Front", fwd * dist),
        ("Left", right * dist),          # viewer's left angle (south, seeing statue's right side)
        ("Back", -fwd * dist),
        ("Right", -right * dist),        # viewer's right angle (north, seeing statue's left side)
    ]

    imgs = []
    for label, offset in views:
        out_p = OUT_DIR / f"statue_verify_{label.lower()}.png"
        pos = (sx + offset.x, sy + offset.y, cam_z)
        _render_angle(scene, cam, tgt, pos, (sx, sy, look_z), 40.0, out_p, res=720)
        imgs.append(out_p)
        print(f"[statue_verify] Rendered {label} -> {out_p}")

    sheet = OUT_DIR / "statue_360_verify.png"
    subprocess.run([
        "ffmpeg", "-y",
        "-i", str(imgs[0]), "-i", str(imgs[1]),
        "-i", str(imgs[2]), "-i", str(imgs[3]),
        "-filter_complex",
        "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[out]",
        "-map", "[out]", "-frames:v", "1", str(sheet),
    ], check=True)
    print(f"[statue_verify] Saved 2x2 turntable sheet -> {sheet}")


if __name__ == "__main__":
    main()
