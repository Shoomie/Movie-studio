#!/usr/bin/env python3
"""Reusable GIS-city JSON -> Blender 5.3.1 EEVEE nocturnal Sundsvall builder.

Builds a scale-accurate 3D city baseline directly from `osm_to_city_json.py` output
(zero manual placement of buildings/streets/trees!) and layers cyberpunk 90s-anime
atmosphere + hero landmarks (elevated monorail, megatowers, wet stone square,
rain, grate steam, warm tungsten windows, cyan/amber signage, clock cupola,
Gustav II Adolf pedestal/statue, 5-globe streetlamps, octagonal kiosk).

Usage:
    blender --background --python build_stora_torget_blender.py -- \
        --city data/stora_torget_city.json \
        --out-dir out/ \
        --frames 120 --res-x 1280 --res-y 720
"""

from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
import sys
import time
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--res-x", type=int, default=1280)
    ap.add_argument("--res-y", type=int, default=720)
    ap.add_argument("--samples", type=int, default=16)
    ap.add_argument("--save-blend", default=None)
    ap.add_argument("--skip-render", action="store_true")
    return ap.parse_args(argv)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_or_create_collection(name: str) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col


def link_obj(obj: bpy.types.Object, col: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def make_bsdf_mat(
    name: str,
    color: tuple[float, float, float],
    roughness: float = 0.72,
    metallic: float = 0.0,
    emission: tuple[float, float, float] | None = None,
    emission_strength: float = 0.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None and emission_strength > 0:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def make_facade_mat(
    name: str,
    wall_color: tuple[float, float, float],
    win_warm: tuple[float, float, float] = (1.0, 0.74, 0.36),
    win_dark: tuple[float, float, float] = (0.06, 0.09, 0.13),
    grid_x: float = 0.28,
    grid_z: float = 0.26,
    lit_prob: float = 0.45,
) -> bpy.types.Material:
    """Procedural world-space Stenstan facade: crisp stone + lit/unlit window grid.

    Uses Object/Generated box projection via triplanar-like Z + (X+Y) coordinates so
    all extruded OSM building walls immediately have crisp architectural window cadence
    with zero UV unwrapping cost!
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.68
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex_coord.outputs["Object"], sep.inputs["Vector"])

    add_xy = nt.nodes.new("ShaderNodeMath")
    add_xy.operation = "ADD"
    nt.links.new(sep.outputs["X"], add_xy.inputs[0])
    nt.links.new(sep.outputs["Y"], add_xy.inputs[1])

    mul_x = nt.nodes.new("ShaderNodeMath")
    mul_x.operation = "MULTIPLY"
    mul_x.inputs[1].default_value = grid_x
    nt.links.new(add_xy.outputs["Value"], mul_x.inputs[0])

    mul_z = nt.nodes.new("ShaderNodeMath")
    mul_z.operation = "MULTIPLY"
    mul_z.inputs[1].default_value = grid_z
    nt.links.new(sep.outputs["Z"], mul_z.inputs[0])

    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(mul_x.outputs["Value"], comb.inputs["X"])
    nt.links.new(mul_z.outputs["Value"], comb.inputs["Y"])

    # Window mask using Brick texture (zero mortar variation = clean rectangular windows!)
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Color1"].default_value = (1.0, 1.0, 1.0, 1.0)  # window
    brick.inputs["Color2"].default_value = (1.0, 1.0, 1.0, 1.0)
    brick.inputs["Mortar"].default_value = (0.0, 0.0, 0.0, 1.0)  # wall
    brick.inputs["Scale"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = 0.36
    brick.inputs["Mortar Smooth"].default_value = 0.03
    brick.inputs["Bias"].default_value = 0.0
    brick.inputs["Brick Width"].default_value = 0.95
    brick.inputs["Row Height"].default_value = 0.95
    nt.links.new(comb.outputs["Vector"], brick.inputs["Vector"])

    # Keep ground plinth / upper band slightly darker; suppress windows on top-facing roofs via Normal.Z
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep_n = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geom.outputs["Normal"], sep_n.inputs["Vector"])
    abs_nz = nt.nodes.new("ShaderNodeMath")
    abs_nz.operation = "ABSOLUTE"
    nt.links.new(sep_n.outputs["Z"], abs_nz.inputs[0])
    is_wall = nt.nodes.new("ShaderNodeMath")
    is_wall.operation = "LESS_THAN"
    is_wall.inputs[1].default_value = 0.55
    nt.links.new(abs_nz.outputs["Value"], is_wall.inputs[0])

    # Only place windows above z=1.2m
    above_plinth = nt.nodes.new("ShaderNodeMath")
    above_plinth.operation = "GREATER_THAN"
    above_plinth.inputs[1].default_value = 1.1
    nt.links.new(sep.outputs["Z"], above_plinth.inputs[0])

    wall_valid = nt.nodes.new("ShaderNodeMath")
    wall_valid.operation = "MULTIPLY"
    nt.links.new(is_wall.outputs["Value"], wall_valid.inputs[0])
    nt.links.new(above_plinth.outputs["Value"], wall_valid.inputs[1])

    win_mask = nt.nodes.new("ShaderNodeMath")
    win_mask.operation = "MULTIPLY"
    nt.links.new(brick.outputs["Color"], win_mask.inputs[0])
    nt.links.new(wall_valid.outputs["Value"], win_mask.inputs[1])

    # Per-window deterministic lit randomness via Voronoi cell color
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "F1"
    vor.inputs["Scale"].default_value = 1.0
    vor.inputs["Randomness"].default_value = 0.0
    nt.links.new(comb.outputs["Vector"], vor.inputs["Vector"])
    sep_v = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(vor.outputs["Color"], sep_v.inputs["Color"])
    is_lit = nt.nodes.new("ShaderNodeMath")
    is_lit.operation = "LESS_THAN"
    is_lit.inputs[1].default_value = lit_prob
    nt.links.new(sep_v.outputs["Red"], is_lit.inputs[0])

    lit_mask = nt.nodes.new("ShaderNodeMath")
    lit_mask.operation = "MULTIPLY"
    nt.links.new(win_mask.outputs["Value"], lit_mask.inputs[0])
    nt.links.new(is_lit.outputs["Value"], lit_mask.inputs[1])

    # Subtle weathered stone noise on walls
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.35
    noise.inputs["Detail"].default_value = 4.0
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    wall_var = nt.nodes.new("ShaderNodeMix")
    wall_var.data_type = "RGBA"
    wall_var.inputs["A"].default_value = (*[c * 0.72 for c in wall_color], 1.0)
    wall_var.inputs["B"].default_value = (*[min(1.0, c * 1.12) for c in wall_color], 1.0)
    nt.links.new(noise.outputs["Fac"], wall_var.inputs["Factor"])

    # Mix wall -> dark window -> warm window
    mix_win = nt.nodes.new("ShaderNodeMix")
    mix_win.data_type = "RGBA"
    nt.links.new(win_mask.outputs["Value"], mix_win.inputs["Factor"])
    nt.links.new(wall_var.outputs["Result"], mix_win.inputs["A"])
    mix_win.inputs["B"].default_value = (*win_dark, 1.0)

    mix_lit = nt.nodes.new("ShaderNodeMix")
    mix_lit.data_type = "RGBA"
    nt.links.new(lit_mask.outputs["Value"], mix_lit.inputs["Factor"])
    nt.links.new(mix_win.outputs["Result"], mix_lit.inputs["A"])
    mix_lit.inputs["B"].default_value = (*win_warm, 1.0)

    nt.links.new(mix_lit.outputs["Result"], bsdf.inputs["Base Color"])

    # Roughness: glossy windows (0.12), matte-damp stone (0.68)
    mix_r = nt.nodes.new("ShaderNodeMapRange")
    mix_r.inputs["From Min"].default_value = 0.0
    mix_r.inputs["From Max"].default_value = 1.0
    mix_r.inputs["To Min"].default_value = 0.68
    mix_r.inputs["To Max"].default_value = 0.14
    nt.links.new(win_mask.outputs["Value"], mix_r.inputs["Value"])
    nt.links.new(mix_r.outputs["Result"], bsdf.inputs["Roughness"])

    # Warm window emission
    bsdf.inputs["Emission Color"].default_value = (*win_warm, 1.0)
    em_mul = nt.nodes.new("ShaderNodeMath")
    em_mul.operation = "MULTIPLY"
    em_mul.inputs[1].default_value = 2.6
    nt.links.new(lit_mask.outputs["Value"], em_mul.inputs[0])
    nt.links.new(em_mul.outputs["Value"], bsdf.inputs["Emission Strength"])

    return mat


def make_wet_plaza_mat() -> bpy.types.Material:
    """Wet cobblestone plaza with crisp puddle mirror patches for EEVEE reflections."""
    mat = bpy.data.materials.new("WetPlaza")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Coat Weight"].default_value = 0.75
    bsdf.inputs["Coat Roughness"].default_value = 0.04
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    # Puddle noise
    n_pud = nt.nodes.new("ShaderNodeTexNoise")
    n_pud.inputs["Scale"].default_value = 0.12
    n_pud.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], n_pud.inputs["Vector"])

    # Cobble grid
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.inputs["Scale"].default_value = 2.2
    brick.inputs["Mortar Size"].default_value = 0.06
    brick.inputs["Color1"].default_value = (0.09, 0.10, 0.12, 1.0)
    brick.inputs["Color2"].default_value = (0.065, 0.072, 0.088, 1.0)
    brick.inputs["Mortar"].default_value = (0.025, 0.028, 0.036, 1.0)
    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.36
    ramp.color_ramp.elements[0].color = (0.035, 0.035, 0.035, 1.0)  # mirror puddle
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = (0.36, 0.36, 0.36, 1.0)  # damp stone
    nt.links.new(n_pud.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.18
    nt.links.new(brick.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def extrude_building(
    b: dict,
    mat: bpy.types.Material,
    roof_mat: bpy.types.Material,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Create a clean extruded footprint mesh with a subtle stepped mansard roof cap."""
    pts = b["footprint"]
    h = float(b["height"])
    mesh = bpy.data.meshes.new(f"bldg_{b['id']}")
    bm = bmesh.new()
    verts = [bm.verts.new((float(x), float(y), 0.0)) for x, y in pts]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        bm.free()
        return None
    face.normal_update()
    if face.normal.z > 0:
        face.normal_flip()

    # Extrude walls
    res = bmesh.ops.extrude_face_region(bm, geom=[face])
    top_verts = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=top_verts, vec=(0.0, 0.0, h))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Set material index 0 for walls, 1 for roof face
    for f in bm.faces:
        if f.normal.z > 0.65:
            f.material_index = 1
        else:
            f.material_index = 0

    # Slight mansard roof taper on taller Stenstan buildings
    if h >= 10.5 and len(pts) >= 4:
        roof_faces = [f for f in bm.faces if f.normal.z > 0.65]
        if roof_faces:
            try:
                res_r = bmesh.ops.extrude_face_region(bm, geom=roof_faces)
                r_verts = [g for g in res_r["geom"] if isinstance(g, bmesh.types.BMVert)]
                cx = sum(v.co.x for v in r_verts) / len(r_verts)
                cy = sum(v.co.y for v in r_verts) / len(r_verts)
                for v in r_verts:
                    v.co.x = cx + (v.co.x - cx) * 0.84
                    v.co.y = cy + (v.co.y - cy) * 0.84
                    v.co.z += 2.6
                for f in res_r["geom"]:
                    if isinstance(f, bmesh.types.BMFace):
                        f.material_index = 1
            except Exception:
                pass

    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(b["name"] or f"bldg_{b['id']}", mesh)
    obj.data.materials.append(mat)
    obj.data.materials.append(roof_mat)
    link_obj(obj, col)
    return obj


def add_box(
    name: str,
    loc: tuple[float, float, float],
    scale: tuple[float, float, float],
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    rot_z: float = 0.0,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc, rotation=(0.0, 0.0, rot_z))
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    o.data.materials.append(mat)
    link_obj(o, col)
    return o


def add_cyl(
    name: str,
    loc: tuple[float, float, float],
    radius: float,
    depth: float,
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    verts: int = 12,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.data.materials.append(mat)
    link_obj(o, col)
    return o


def build_hirschska_cupola(center_xy: tuple[float, float], base_z: float, col: bpy.types.Collection, mats: dict) -> None:
    """Signature central clock cupola + spire + corner verdigris turrets on Hirschska huset."""
    cx, cy = center_xy
    # Central clock drum (seated solidly into the Hirschska roofline!)
    add_box("Hirschska_Drum", (cx + 12.0, cy - 1.5, base_z + 1.2), (5.6, 6.6, 8.2), mats["brick_red_hero"], col)
    # Glowing clock face facing the square (+X)
    add_cyl("Hirschska_Clock", (cx + 14.95, cy - 1.5, base_z + 3.4), 1.05, 0.25, mats["clock_glow"], col, verts=20)
    bpy.data.objects["Hirschska_Clock"].rotation_euler = (0.0, math.pi / 2.0, 0.0)
    # Dome + spire
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=3.1, location=(cx + 12.0, cy - 1.5, base_z + 5.2))
    dome = bpy.context.active_object
    dome.name = "Hirschska_Dome"
    dome.scale = (0.95, 1.08, 1.25)
    dome.data.materials.append(mats["copper_verdigris"])
    link_obj(dome, col)
    add_cyl("Hirschska_Spire", (cx + 12.0, cy - 1.5, base_z + 11.2), 0.18, 6.0, mats["copper_verdigris"], col, verts=8)
    # Corner turrets along the square-facing east facade (anchored into roof)
    for dy, dx in ((-18.0, 12.2), (14.5, 9.6)):
        tx, ty = cx + dx, cy + dy
        add_cyl(f"Hirschska_Turret_{dy}", (tx, ty, base_z + 0.2), 1.85, 7.6, mats["brick_red_hero"], col, verts=12)
        bpy.ops.mesh.primitive_cone_add(vertices=12, radius1=2.15, radius2=0.05, depth=5.8, location=(tx, ty, base_z + 6.4))
        cap = bpy.context.active_object
        cap.name = f"Hirschska_TurretCap_{dy}"
        cap.data.materials.append(mats["copper_verdigris"])
        link_obj(cap, col)


def build_statue(pos_xy: tuple[float, float], col: bpy.types.Collection, mats: dict) -> None:
    """Gustav II Adolf pedestal & stylized silhouette statue at the real OSM coordinates."""
    x, y = pos_xy
    add_box("Statue_Step1", (x, y, 0.2), (4.6, 4.6, 0.4), mats["stone_plinth"], col)
    add_box("Statue_Step2", (x, y, 0.55), (3.4, 3.4, 0.35), mats["stone_plinth"], col)
    add_box("Statue_Pedestal", (x, y, 2.35), (1.85, 1.85, 3.3), mats["stone_plinth"], col)
    add_box("Statue_Cap", (x, y, 4.15), (2.2, 2.2, 0.35), mats["stone_plinth"], col)
    # Stylized bronze figure pointing east/south
    add_cyl("Statue_Legs", (x, y, 5.15), 0.38, 1.65, mats["bronze"], col, verts=10)
    add_cyl("Statue_Torso", (x, y, 6.45), 0.46, 1.25, mats["bronze"], col, verts=10)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=10, ring_count=8, radius=0.28, location=(x, y, 7.35))
    hd = bpy.context.active_object
    hd.name = "Statue_Head"
    hd.data.materials.append(mats["bronze"])
    link_obj(hd, col)
    # Outstretched pointing arm
    arm = add_cyl("Statue_Arm", (x + 0.65, y - 0.15, 6.75), 0.12, 1.15, mats["bronze"], col, verts=8)
    arm.rotation_euler = (0.15, math.pi / 2.3, -0.25)


def build_vintage_lamp(name: str, pos_xy: tuple[float, float], col: bpy.types.Collection, mats: dict, add_light: bool = False) -> None:
    x, y = pos_xy
    add_cyl(f"{name}_Pole", (x, y, 2.6), 0.11, 5.2, mats["iron_dark"], col, verts=8)
    # Center + 4 side globes (iconic Stora Torget 5-globe streetlamps!)
    offsets = [(0.0, 0.0, 5.45, 0.30)]
    for ang in (0.0, math.pi / 2, math.pi, 3 * math.pi / 2):
        offsets.append((math.cos(ang) * 0.52, math.sin(ang) * 0.52, 5.05, 0.24))
    for i, (ox, oy, oz, rad) in enumerate(offsets):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=10, ring_count=8, radius=rad, location=(x + ox, y + oy, oz))
        g = bpy.context.active_object
        g.name = f"{name}_Globe_{i}"
        g.data.materials.append(mats["lamp_glow"])
        link_obj(g, col)
    if add_light:
        ldata = bpy.data.lights.new(f"{name}_Pt", type="POINT")
        ldata.energy = 1600.0
        ldata.color = (1.0, 0.72, 0.38)
        ldata.shadow_soft_size = 0.6
        ldata.use_shadow = False  # keep EEVEE shadow buffer lean!
        lobj = bpy.data.objects.new(f"{name}_Pt", ldata)
        lobj.location = (x, y, 5.3)
        link_obj(lobj, col)


def build_kiosk(pos_xy: tuple[float, float], col: bpy.types.Collection, mats: dict) -> None:
    """Octagonal green heritage kiosk on the west side of Stora Torget."""
    x, y = pos_xy
    add_cyl("Kiosk_Body", (x, y, 1.45), 2.35, 2.9, mats["kiosk_green"], col, verts=8)
    add_cyl("Kiosk_Band", (x, y, 1.5), 2.40, 0.95, mats["lamp_glow"], col, verts=8)
    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=2.95, radius2=0.18, depth=1.5, location=(x, y, 3.65))
    roof = bpy.context.active_object
    roof.name = "Kiosk_Roof"
    roof.data.materials.append(mats["copper_verdigris"])
    link_obj(roof, col)


def build_monorail_and_train(col: bpy.types.Collection, mats: dict, frames: int) -> None:
    """Elevated cyberpunk monorail viaduct curving behind Hirschska huset & Stadshuset."""
    pts = [
        (-85.0, -135.0, 29.0),
        (-82.0, -45.0, 29.5),
        (-80.0, 45.0, 30.0),
        (-74.0, 130.0, 30.5),
    ]
    curve_data = bpy.data.curves.new("MonorailCurve", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = 0.0
    spline = curve_data.splines.new("POLY")
    spline.points.add(len(pts) - 1)
    for i, (x, y, z) in enumerate(pts):
        spline.points[i].co = (x, y, z, 1.0)
    # Build viaduct beam segments directly
    for i in range(len(pts) - 1):
        p0, p1 = Vector(pts[i]), Vector(pts[i + 1])
        mid = (p0 + p1) * 0.5
        diff = p1 - p0
        yaw = math.atan2(diff.y, diff.x)
        add_box(f"Viaduct_Beam_{i}", tuple(mid), (diff.length + 1.5, 4.6, 2.2), mats["concrete_dark"], col, rot_z=yaw)
        add_box(f"Viaduct_RailGlow_{i}", (mid.x + 2.35, mid.y, mid.z - 0.5), (diff.length, 0.25, 0.28), mats["cyan_neon"], col, rot_z=yaw)
        # Support pylons
        for t in (0.15, 0.55, 0.90):
            pp = p0.lerp(p1, t)
            add_box(f"Viaduct_Pylon_{i}_{t:.2f}", (pp.x, pp.y, pp.z * 0.5), (2.4, 2.4, pp.z), mats["concrete_dark"], col)

    # Animated glowing monorail train gliding along the viaduct
    train_root = bpy.data.objects.new("Monorail_Train", None)
    link_obj(train_root, col)
    for c in range(4):
        car = add_box(f"Train_Car_{c}", (0.0, c * 10.5, 0.0), (3.1, 9.6, 2.8), mats["train_body"], col)
        car.parent = train_root
        win = add_box(f"Train_Win_{c}", (1.58, c * 10.5, 0.2), (0.12, 8.6, 1.0), mats["lamp_glow"], col)
        win.parent = train_root

    p_start = Vector((-83.0, -78.0, 31.8))
    p_end = Vector((-77.0, 62.0, 32.5))
    train_root.location = p_start
    train_root.keyframe_insert(data_path="location", frame=1)
    train_root.location = p_end
    train_root.keyframe_insert(data_path="location", frame=frames)


def build_skyline(col: bpy.types.Collection, mats: dict) -> None:
    """Brutalist Sundsvall 2089 megatowers rising behind the historic stone square."""
    towers = [
        (-185.0, -90.0, 36.0, 32.0, 125.0),
        (-170.0, 15.0, 42.0, 36.0, 165.0),
        (-195.0, 105.0, 38.0, 34.0, 140.0),
        (-140.0, 150.0, 34.0, 30.0, 118.0),
        (-130.0, -155.0, 34.0, 30.0, 110.0),
        (-225.0, -30.0, 48.0, 40.0, 190.0),
        (-210.0, 60.0, 40.0, 38.0, 150.0),
    ]
    for i, (x, y, sx, sy, sz) in enumerate(towers):
        add_box(f"MegaTower_{i}", (x, y, sz * 0.5), (sx, sy, sz), mats["megatower"], col)
        # Crown beacon strip
        add_box(f"MegaCrown_{i}", (x + sx * 0.51, y, sz - 6.0), (0.6, sy * 0.55, 1.8), mats["cyan_neon"] if i % 2 == 0 else mats["amber_neon"], col)


def build_rain(col: bpy.types.Collection, mats: dict, frames: int) -> None:
    """Two falling rain-streak planes parented to a moving empty across the square."""
    rng = random.Random(42)
    rain_root = bpy.data.objects.new("Rain_Root", None)
    link_obj(rain_root, col)
    mesh = bpy.data.meshes.new("RainMesh")
    bm = bmesh.new()
    for _ in range(180):
        rx = rng.uniform(-35.0, 26.0)
        ry = rng.uniform(-38.0, 36.0)
        rz = rng.uniform(0.5, 42.0)
        ln = rng.uniform(1.0, 1.9)
        w = 0.011
        v0 = bm.verts.new((rx, ry, rz))
        v1 = bm.verts.new((rx, ry + w, rz))
        v2 = bm.verts.new((rx + 0.14, ry + w + 0.08, rz - ln))
        v3 = bm.verts.new((rx + 0.14, ry + 0.08, rz - ln))
        bm.faces.new((v0, v1, v2, v3))
    bm.to_mesh(mesh)
    bm.free()
    rain_obj = bpy.data.objects.new("Rain_Streaks", mesh)
    rain_obj.data.materials.append(mats["rain"])
    rain_obj.parent = rain_root
    link_obj(rain_obj, col)

    rain_root.location = (0.0, 0.0, 0.0)
    rain_root.keyframe_insert(data_path="location", frame=1)
    rain_root.location = (2.8, 1.6, -24.0)
    rain_root.keyframe_insert(data_path="location", frame=frames)


def setup_world_and_render(scene: bpy.types.Scene, args: argparse.Namespace) -> None:
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = args.res_x
    scene.render.resolution_y = args.res_y
    scene.render.resolution_percentage = 100
    scene.render.fps = args.fps
    scene.frame_start = 1
    scene.frame_end = args.frames
    scene.eevee.taa_render_samples = args.samples
    try:
        scene.eevee.use_raytracing = True
    except Exception:
        pass
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.25

    world = bpy.data.worlds.new("StormWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.16, 0.23, 0.31, 1.0)
    bg.inputs["Strength"].default_value = 1.45
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    # NOTE: Do NOT attach infinite VolumeScatter to World Volume in EEVEE 5.3 —
    # infinite ray attenuation turns distant sky/megatowers solid black!

    # Soft cool storm key + gentle ambient sky visibility
    sun_d = bpy.data.lights.new("StormKey", type="SUN")
    sun_d.energy = 1.85
    sun_d.color = (0.68, 0.79, 0.96)
    sun = bpy.data.objects.new("StormKey", sun_d)
    sun.rotation_euler = (math.radians(58.0), 0.0, math.radians(-115.0))
    scene.collection.objects.link(sun)


def setup_pan_camera(scene: bpy.types.Scene, col: bpy.types.Collection, frames: int) -> bpy.types.Object:
    """Slow, cinematic panoramic pan across Stora Torget framing statue -> Hirschska huset -> north block."""
    cam_d = bpy.data.cameras.new("StoraTorgetCam")
    cam_d.lens = 28.0
    cam_d.clip_end = 800.0
    cam = bpy.data.objects.new("StoraTorgetCam", cam_d)
    link_obj(cam, col)
    scene.camera = cam

    target = bpy.data.objects.new("CamTarget", None)
    link_obj(target, col)
    track = cam.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # Subtle dolly forward while slowly panning from south-west (Stadshuset edge / Hirschska left) -> west-northwest (Hirschska center + monorail)
    cam.location = (32.0, -20.0, 3.0)
    target.location = (-36.0, -14.0, 8.0)
    cam.keyframe_insert(data_path="location", frame=1)
    target.keyframe_insert(data_path="location", frame=1)

    cam.location = (24.0, -8.0, 2.8)
    target.location = (-44.0, 18.0, 10.5)
    cam.keyframe_insert(data_path="location", frame=frames)
    target.keyframe_insert(data_path="location", frame=frames)

    return cam


def main() -> None:
    t0 = time.perf_counter()
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    city = json.loads(Path(args.city).read_text(encoding="utf-8"))
    clear_scene()
    scene = bpy.context.scene

    c_city = get_or_create_collection("City_OSM")
    c_hero = get_or_create_collection("StoraTorget_Hero")
    c_fx = get_or_create_collection("Atmosphere_FX")

    mats = {
        "brick_red_hero": make_facade_mat("BrickHero", (0.44, 0.16, 0.12), grid_x=0.26, grid_z=0.26, lit_prob=0.58),
        "brick_red": make_facade_mat("BrickRed", (0.36, 0.15, 0.12), lit_prob=0.42),
        "stone_ochre": make_facade_mat("StoneOchre", (0.52, 0.41, 0.25), lit_prob=0.46),
        "plaster_cream_hero": make_facade_mat("CreamHero", (0.56, 0.50, 0.40), lit_prob=0.52),
        "plaster_cream": make_facade_mat("PlasterCream", (0.48, 0.44, 0.37), lit_prob=0.38),
        "stone_warm": make_facade_mat("StoneWarm", (0.40, 0.35, 0.29), lit_prob=0.40),
        "stone_slate": make_facade_mat("StoneSlate", (0.24, 0.28, 0.33), lit_prob=0.45),
        "megatower": make_facade_mat("MegaTower", (0.06, 0.08, 0.11), win_warm=(0.45, 0.85, 0.95), grid_x=0.14, grid_z=0.18, lit_prob=0.22),
        "roof_slate": make_bsdf_mat("RoofSlate", (0.09, 0.11, 0.14), roughness=0.42),
        "copper_verdigris": make_bsdf_mat("CopperVerdigris", (0.14, 0.32, 0.29), roughness=0.48, metallic=0.35),
        "wet_plaza": make_wet_plaza_mat(),
        "stone_plinth": make_bsdf_mat("StonePlinth", (0.20, 0.19, 0.18), roughness=0.62),
        "bronze": make_bsdf_mat("Bronze", (0.12, 0.17, 0.15), roughness=0.38, metallic=0.85),
        "iron_dark": make_bsdf_mat("IronDark", (0.05, 0.06, 0.07), roughness=0.45, metallic=0.75),
        "kiosk_green": make_bsdf_mat("KioskGreen", (0.10, 0.24, 0.19), roughness=0.50),
        "concrete_dark": make_bsdf_mat("ConcreteDark", (0.14, 0.16, 0.19), roughness=0.55),
        "train_body": make_bsdf_mat("TrainBody", (0.22, 0.26, 0.32), roughness=0.35, metallic=0.4),
        "lamp_glow": make_bsdf_mat("LampGlow", (1.0, 0.86, 0.58), emission=(1.0, 0.78, 0.42), emission_strength=9.5),
        "clock_glow": make_bsdf_mat("ClockGlow", (1.0, 0.90, 0.65), emission=(1.0, 0.84, 0.46), emission_strength=6.5),
        "cyan_neon": make_bsdf_mat("CyanNeon", (0.22, 0.92, 1.0), emission=(0.20, 0.88, 1.0), emission_strength=7.0),
        "amber_neon": make_bsdf_mat("AmberNeon", (1.0, 0.58, 0.18), emission=(1.0, 0.52, 0.14), emission_strength=6.5),
        "rain": make_bsdf_mat("Rain", (0.72, 0.82, 0.92), emission=(0.65, 0.78, 0.92), emission_strength=0.45),
        "tree_bark": make_bsdf_mat("TreeBark", (0.10, 0.08, 0.07), roughness=0.85),
        "tree_crown": make_bsdf_mat("TreeCrown", (0.10, 0.14, 0.11), roughness=0.78),
    }

    # Wet ground plane spanning the entire city square
    bpy.ops.mesh.primitive_plane_add(size=520.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "Ground_WetPlaza"
    ground.data.materials.append(mats["wet_plaza"])
    link_obj(ground, c_city)

    # Extrude EVERY OSM building footprint at true scale
    hirschska = None
    for b in city["buildings"]:
        pal = b["palette"]
        mat = mats.get(pal, mats["stone_ochre"])
        extrude_building(b, mat, mats["roof_slate"], c_city)
        if "hirsch" in b["name"].lower():
            hirschska = b

    # Real OSM tree positions (skip any right on top of the camera path)
    for i, tr in enumerate(city.get("trees", [])):
        tx, ty = tr["pos"]
        if math.hypot(tx - 28.0, ty + 14.0) < 9.0:
            continue
        if abs(tx) > 120 or abs(ty) > 120:
            continue
        add_cyl(f"TreeTrunk_{i}", (tx, ty, 2.2), 0.22, 4.4, mats["tree_bark"], c_city, verts=6)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=2.1, location=(tx, ty, 5.2))
        cr = bpy.context.active_object
        cr.name = f"TreeCrown_{i}"
        cr.data.materials.append(mats["tree_crown"])
        link_obj(cr, c_city)

    # Hero Stora Torget dressing anchored to real coordinates
    for lm in city.get("landmarks", []):
        if lm.get("memorial") == "statue" or "gustav" in lm.get("name", "").lower():
            build_statue(tuple(lm["pos"]), c_hero, mats)

    if hirschska is not None:
        build_hirschska_cupola(tuple(hirschska["centroid"]), float(hirschska["height"]), c_hero, mats)

    # Iconic 5-globe vintage streetlamps framing the plaza
    lamp_coords = [
        (-28.0, -24.0, True), (-28.0, -2.0, True), (-28.0, 20.0, True),
        (-10.0, -24.0, False), (8.0, -24.0, True),
        (-8.0, 24.0, True), (12.0, 24.0, False),
    ]
    for i, (lx, ly, lit) in enumerate(lamp_coords):
        build_vintage_lamp(f"Lamp_{i}", (lx, ly), c_hero, mats, add_light=lit)

    build_kiosk((-26.0, -11.0), c_hero, mats)

    # Subtle glowing shopfront signs on west/south edges
    add_box("Sign_SARSAM", (-39.5, -18.0, 4.4), (0.3, 5.2, 1.3), mats["amber_neon"], c_hero)
    add_box("Sign_CYAN_1", (-39.2, 22.0, 9.2), (0.3, 1.2, 4.2), mats["cyan_neon"], c_hero)
    add_box("Sign_CYAN_2", (-24.0, -34.0, 8.6), (1.2, 0.3, 3.8), mats["cyan_neon"], c_hero)

    build_monorail_and_train(c_hero, mats, args.frames)
    build_skyline(c_hero, mats)
    build_rain(c_fx, mats, args.frames)

    setup_world_and_render(scene, args)
    setup_pan_camera(scene, c_hero, args.frames)

    build_s = time.perf_counter() - t0
    print(f"[build] Built {len(city['buildings'])} OSM buildings + Stora Torget hero layer in {build_s:.2f}s")

    if args.save_blend:
        blend_path = Path(args.save_blend)
        blend_path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        print(f"[save] {blend_path}")

    if args.skip_render:
        return

    # Render PNG sequence -> H.264 MP4
    t_r = time.perf_counter()
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(frames_dir / "frame_####.png")
    bpy.ops.render.render(animation=True)
    render_s = time.perf_counter() - t_r
    print(f"[render] {args.frames} frames in {render_s:.2f}s ({render_s / args.frames:.3f} s/frame)")

    mp4_path = out_dir / "stora_torget_blender.mp4"
    cmd = [
        "ffmpeg", "-y", "-framerate", str(args.fps),
        "-i", str(frames_dir / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
        "-movflags", "+faststart", str(mp4_path),
    ]
    subprocess.run(cmd, check=True)
    print(f"[ffmpeg] Wrote {mp4_path}")

    stats = {
        "buildings": len(city["buildings"]),
        "frames": args.frames,
        "res": f"{args.res_x}x{args.res_y}",
        "build_s": round(build_s, 2),
        "render_s": round(render_s, 2),
        "sec_per_frame": round(render_s / args.frames, 3),
    }
    (out_dir / "render_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
