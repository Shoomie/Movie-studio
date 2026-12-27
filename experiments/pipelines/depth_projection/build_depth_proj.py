#!/usr/bin/env python3
"""Build and render a 2.5D depth-projected camera-move shot in Blender 5.3.1.

Usage:
  blender --background --python build_depth_proj.py -- \
      --plate <plate.jpg> \
      --depth <depth_map.png> \
      --out-dir <output_dir> \
      [--frames 96] [--fps 24] [--width 1280] [--height 720] [--samples 4]

Uses pure CPU Cycles (zero GPU contention with concurrent PixRenderer jobs).
Preserves 100% of the original painted artwork via unlit Emission shading
and View Transform = Standard.
"""

from __future__ import annotations

import argparse
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

DEFAULT_PLATE = (
    "/run/media/simon/Dunderdisken/Programmering/Anime/"
    "projects/002_sundsvall_future/references/final_bible/"
    "01_sundsvall_stenstan_LOCKED.jpg"
)
SCRIPT_DIR = Path(__file__).resolve().parent


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plate", default=DEFAULT_PLATE)
    p.add_argument("--depth", default=str(SCRIPT_DIR / "depth_map.png"))
    p.add_argument("--out-dir", default=str(SCRIPT_DIR))
    p.add_argument("--frames", type=int, default=96)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--grid-x", type=int, default=288)
    p.add_argument("--grid-y", type=int, default=162)
    p.add_argument("--s-near", type=float, default=0.62, help="Ray scale at depth=1 (near)")
    p.add_argument("--s-far", type=float, default=1.10, help="Ray scale at depth=0 (far)")
    p.add_argument("--save-blend", action="store_true", help="Also save scene.blend")
    return p.parse_args(argv)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def setup_render(scene: bpy.types.Scene, args: argparse.Namespace) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.cycles.diffuse_bounces = 0
    scene.cycles.glossy_bounces = 0
    scene.cycles.transmission_bounces = 0
    scene.cycles.volume_bounces = 0
    scene.cycles.transparent_max_bounces = 16
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False

    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.fps = args.fps
    scene.frame_start = 1
    scene.frame_end = args.frames

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15

    # Standard view transform keeps the Nano Banana 3 painting colors exact!
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    # Solid dark slate world fallback in case anything peeks behind.
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.04, 0.05, 0.07, 1.0)
        bg.inputs["Strength"].default_value = 1.0


def load_depth_samples(depth_path: str) -> tuple[int, int, list[float]]:
    """Load grayscale depth image via Blender API into flat [0..1] floats."""
    img = bpy.data.images.load(depth_path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size[0], img.size[1]
    pixels = img.pixels[:]  # flat RGBA floats, bottom-to-top
    # Take red channel (grayscale).
    depth = [pixels[i * 4] for i in range(w * h)]
    bpy.data.images.remove(img)
    return w, h, depth


def sample_bilinear(buf: list[float], w: int, h: int, u: float, v: float) -> float:
    x = max(0.0, min(float(w - 1), u * (w - 1)))
    y = max(0.0, min(float(h - 1), v * (h - 1)))
    x0 = int(math.floor(x))
    y0 = int(math.floor(y))
    x1 = min(w - 1, x0 + 1)
    y1 = min(h - 1, y0 + 1)
    fx = x - x0
    fy = y - y0
    v00 = buf[y0 * w + x0]
    v10 = buf[y0 * w + x1]
    v01 = buf[y1 * w + x0]
    v11 = buf[y1 * w + x1]
    top = v00 * (1.0 - fx) + v10 * fx
    bot = v01 * (1.0 - fx) + v11 * fx
    return top * (1.0 - fy) + bot * fy


def build_projected_plate(
    scene: bpy.types.Scene,
    plate_path: str,
    depth_w: int,
    depth_h: int,
    depth_buf: list[float],
    cam_origin: Vector,
    plate_w: float,
    plate_h: float,
    grid_x: int,
    grid_y: int,
    s_near: float,
    s_far: float,
) -> bpy.types.Object:
    """Create a ray-displaced 16:9 mesh with exact Emission UV projection."""
    verts = []
    uvs = []
    for iy in range(grid_y + 1):
        v = iy / grid_y
        z0 = (v - 0.5) * plate_h
        for ix in range(grid_x + 1):
            u = ix / grid_x
            x0 = (u - 0.5) * plate_w
            p0 = Vector((x0, 0.0, z0))
            d = sample_bilinear(depth_buf, depth_w, depth_h, u, v)
            s = s_far + (s_near - s_far) * d
            # Displace strictly along the initial camera ray so frame-1 alignment
            # is mathematically 1:1 with the original plate.
            p = cam_origin + (p0 - cam_origin) * s
            verts.append((p.x, p.y, p.z))
            uvs.append((u, v))

    faces = []
    row = grid_x + 1
    for iy in range(grid_y):
        for ix in range(grid_x):
            a = iy * row + ix
            b = a + 1
            c = a + row + 1
            d_idx = a + row
            faces.append((a, b, c, d_idx))

    mesh = bpy.data.meshes.new("StenstanProjectedMesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()

    # Smooth shading keeps displaced gradients silky.
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))

    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_data = uv_layer.data
    for poly in mesh.polygons:
        for loop_idx in poly.loop_indices:
            v_idx = mesh.loops[loop_idx].vertex_index
            uv_data[loop_idx].uv = uvs[v_idx]

    obj = bpy.data.objects.new("StenstanPlate", mesh)
    scene.collection.objects.link(obj)

    # Pure unlit Emission material so lighting never muddies the artwork.
    mat = bpy.data.materials.new("StenstanEmissionMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(plate_path, check_existing=False)
    img.colorspace_settings.name = "sRGB"
    tex.image = img
    tex.extension = "EXTEND"
    tex.interpolation = "Cubic"

    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])

    obj.data.materials.append(mat)
    return obj


def ray_point_on_plate(
    cam_origin: Vector,
    plate_w: float,
    plate_h: float,
    depth_w: int,
    depth_h: int,
    depth_buf: list[float],
    s_near: float,
    s_far: float,
    u: float,
    v: float,
    front_offset: float = 0.0,
) -> Vector:
    p0 = Vector(((u - 0.5) * plate_w, 0.0, (v - 0.5) * plate_h))
    d = sample_bilinear(depth_buf, depth_w, depth_h, u, v)
    s = s_far + (s_near - s_far) * d
    p = cam_origin + (p0 - cam_origin) * s
    ray_dir = (p0 - cam_origin).normalized()
    return p - ray_dir * front_offset


def build_rain_layers(
    scene: bpy.types.Scene,
    cam_origin: Vector,
    plate_w: float,
    plate_h: float,
    frames: int,
) -> None:
    """Create 3 slanted rain layers in front of the plate with parallax speeds."""
    rng = random.Random(42)

    layer_specs = [
        # (name, y_scale, count, streak_len, streak_w, opacity, fall_dist)
        ("Rain_Far", 0.72, 160, 0.72, 0.0055, 0.14, 11.0),
        ("Rain_Mid", 0.54, 120, 0.88, 0.0070, 0.17, 13.5),
        ("Rain_Near", 0.38, 75, 1.12, 0.0085, 0.19, 16.0),
    ]

    tilt_rad = math.radians(-14.5)  # top-right to bottom-left like the plate
    dx_tilt = math.sin(tilt_rad)
    dz_tilt = math.cos(tilt_rad)

    for name, y_scale, count, s_len, s_w, opacity, fall_dist in layer_specs:
        # Build all streaks for this layer in a single mesh for speed.
        verts = []
        faces = []
        uvs = []
        span_x = plate_w * y_scale * 1.55
        span_z = plate_h * y_scale * 1.35
        y_pos = cam_origin.y + (0.0 - cam_origin.y) * y_scale

        # Tile generously in both X and Z so frame 1..96 keep uniform rain density.
        for tile_idx in (-1, 0, 1, 2, 3):
            z_tile_off = tile_idx * span_z
            x_tile_off = -tile_idx * span_z * math.tan(tilt_rad) * 0.65
            for _ in range(count):
                cx = rng.uniform(-span_x * 0.65, span_x * 0.65) + x_tile_off
                cz = rng.uniform(-span_z * 0.5, span_z * 0.5) + z_tile_off
                length = s_len * rng.uniform(0.60, 1.35)
                width = s_w * rng.uniform(0.75, 1.20)

                hx = dx_tilt * length * 0.5
                hz = dz_tilt * length * 0.5
                px = dz_tilt * width * 0.5
                pz = -dx_tilt * width * 0.5

                base = len(verts)
                verts.extend(
                    [
                        (cx - hx - px, y_pos, cz - hz - pz),
                        (cx - hx + px, y_pos, cz - hz + pz),
                        (cx + hx + px, y_pos, cz + hz + pz),
                        (cx + hx - px, y_pos, cz + hz - pz),
                    ]
                )
                faces.append((base, base + 1, base + 2, base + 3))
                uvs.extend([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])

        mesh = bpy.data.meshes.new(name + "Mesh")
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        uv_layer = mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            for li, uv in zip(poly.loop_indices, uvs[poly.index * 4 : poly.index * 4 + 4]):
                uv_layer.data[li].uv = uv

        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        obj.visible_shadow = False

        # Noise-free additive rain streak shader (zero MixShader coin-flip stipple).
        mat = bpy.data.materials.new(name + "Mat")
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tex_coord.outputs["UV"], sep.inputs["Vector"])

        # Vertical taper: soft fade at both ends, bright core.
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        e_mid = ramp.color_ramp.elements.new(0.45)
        e_mid.color = (opacity, opacity, opacity, 1.0)
        ramp.color_ramp.elements[-1].position = 1.0
        ramp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
        nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])

        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (0.72, 0.80, 0.90, 1.0)
        nt.links.new(ramp.outputs["Color"], emit.inputs["Strength"])

        add_sh = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(transp.outputs["BSDF"], add_sh.inputs[0])
        nt.links.new(emit.outputs["Emission"], add_sh.inputs[1])

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(add_sh.outputs["Shader"], out.inputs["Surface"])
        obj.data.materials.append(mat)

        # Animate falling along tilted rain vector (linear motion).
        start_loc = Vector((0.0, 0.0, 0.0))
        end_loc = Vector((dx_tilt * fall_dist, 0.0, -dz_tilt * fall_dist))
        obj.location = start_loc
        obj.keyframe_insert(data_path="location", frame=1)
        obj.location = end_loc
        obj.keyframe_insert(data_path="location", frame=frames)
        if obj.animation_data and obj.animation_data.action:
            for fc in _iter_fcurves(obj.animation_data.action):
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"


def _iter_fcurves(action: bpy.types.Action):
    """Compatible with both Blender 4.x and Blender 5.x layered actions."""
    if hasattr(action, "fcurves"):
        return action.fcurves
    curves = []
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    curves.extend(bag.fcurves)
    return curves


def make_soft_steam_material(name: str, base_alpha: float) -> tuple[bpy.types.Material, bpy.types.Node]:
    """Soft procedural steam puff material; returns (material, strength_value_node)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Location"].default_value = (-0.5, -0.5, 0.0)
    mapping.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])

    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    mult_n = nt.nodes.new("ShaderNodeMath")
    mult_n.operation = "MULTIPLY"
    nt.links.new(grad.outputs["Fac"], mult_n.inputs[0])
    nt.links.new(noise.outputs["Fac"], mult_n.inputs[1])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.08
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(mult_n.outputs["Value"], ramp.inputs["Fac"])

    alpha_val = nt.nodes.new("ShaderNodeValue")
    alpha_val.outputs[0].default_value = base_alpha

    mult_a = nt.nodes.new("ShaderNodeMath")
    mult_a.operation = "MULTIPLY"
    nt.links.new(ramp.outputs["Color"], mult_a.inputs[0])
    nt.links.new(alpha_val.outputs[0], mult_a.inputs[1])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (0.76, 0.82, 0.88, 1.0)
    nt.links.new(mult_a.outputs["Value"], emit.inputs["Strength"])

    # Use AddShader for silky-smooth, zero-stipple rising steam at low sample counts.
    add_sh = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(transp.outputs["BSDF"], add_sh.inputs[0])
    nt.links.new(emit.outputs["Emission"], add_sh.inputs[1])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(add_sh.outputs["Shader"], out.inputs["Surface"])
    return mat, alpha_val


def build_storm_grate_steam(
    scene: bpy.types.Scene,
    cam_origin: Vector,
    plate_w: float,
    plate_h: float,
    depth_w: int,
    depth_h: int,
    depth_buf: list[float],
    s_near: float,
    s_far: float,
    frames: int,
) -> None:
    """Rising, drifting animated steam puffs directly over the storm grate."""
    # Storm grate center in UV (bottom-left origin): u ≈ 0.375, v ≈ 0.115
    grate_pos = ray_point_on_plate(
        cam_origin, plate_w, plate_h, depth_w, depth_h, depth_buf,
        s_near, s_far, u=0.378, v=0.115, front_offset=0.32,
    )

    rng = random.Random(7)
    num_puffs = 10
    for i in range(num_puffs):
        phase = i / num_puffs
        mesh = bpy.data.meshes.new(f"SteamPuffMesh_{i}")
        hw = 0.55
        verts = [(-hw, 0.0, -hw), (hw, 0.0, -hw), (hw, 0.0, hw), (-hw, 0.0, hw)]
        mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
        uv_layer = mesh.uv_layers.new(name="UVMap")
        for li, uv in zip(mesh.polygons[0].loop_indices, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            uv_layer.data[li].uv = uv

        obj = bpy.data.objects.new(f"SteamPuff_{i}", mesh)
        scene.collection.objects.link(obj)
        obj.visible_shadow = False

        mat, alpha_node = make_soft_steam_material(f"SteamMat_{i}", 0.0)
        obj.data.materials.append(mat)

        drift_x = rng.uniform(0.65, 1.35)
        rise_z = rng.uniform(0.85, 1.45)
        base_scale = rng.uniform(0.80, 1.25)
        peak_alpha = rng.uniform(0.08, 0.13)
        rot_z0 = rng.uniform(-0.4, 0.4)
        cycles = 1.6

        for f in range(1, frames + 1, 3):
            t_norm = (f - 1) / max(frames - 1, 1)
            life = (phase + t_norm * cycles) % 1.0
            # Fade in fast, drift upward-right, expand softly, fade out.
            alpha = math.sin(life * math.pi) ** 1.35 * peak_alpha
            sc = base_scale * (0.65 + life * 1.45)
            pos = grate_pos + Vector(
                (
                    drift_x * life + math.sin(life * 5.0 + i) * 0.09,
                    -0.05 * life,
                    rise_z * life,
                )
            )
            obj.location = pos
            obj.scale = (sc * 1.25, 1.0, sc * 0.85)
            obj.rotation_euler = (0.0, rot_z0 + life * 0.55, 0.0)
            alpha_node.outputs[0].default_value = alpha

            obj.keyframe_insert(data_path="location", frame=f)
            obj.keyframe_insert(data_path="scale", frame=f)
            obj.keyframe_insert(data_path="rotation_euler", frame=f)
            alpha_node.outputs[0].keyframe_insert(data_path="default_value", frame=f)


def build_flickering_glows(
    scene: bpy.types.Scene,
    cam_origin: Vector,
    plate_w: float,
    plate_h: float,
    depth_w: int,
    depth_h: int,
    depth_buf: list[float],
    s_near: float,
    s_far: float,
    frames: int,
) -> None:
    """Soft additive flickering warm/cyan glow accents locked onto scene lights."""
    # (name, u, v, radius, color_rgb, base_strength, flicker_amp, freq)
    accents = [
        ("Glow_CyanKiosk", 0.062, 0.470, 0.34, (0.20, 0.95, 0.90), 0.16, 0.08, 1.9),
        ("Glow_CyanSignMid", 0.562, 0.548, 0.38, (0.22, 0.88, 1.00), 0.15, 0.08, 2.7),
        ("Glow_PinkNeonLeft", 0.141, 0.520, 0.34, (0.72, 0.55, 1.00), 0.10, 0.06, 3.1),
        ("Glow_LampLeft", 0.171, 0.785, 0.42, (1.00, 0.84, 0.52), 0.14, 0.04, 1.2),
        ("Glow_StreetLamp", 0.331, 0.415, 0.28, (1.00, 0.82, 0.50), 0.14, 0.04, 1.5),
        ("Glow_SarsamWindow", 0.915, 0.330, 0.85, (1.00, 0.76, 0.38), 0.09, 0.03, 0.9),
        ("Glow_ViaductTrain", 0.460, 0.742, 0.48, (1.00, 0.88, 0.62), 0.11, 0.05, 2.2),
    ]

    for idx, (name, u, v, radius, rgb, base_s, amp, freq) in enumerate(accents):
        pos = ray_point_on_plate(
            cam_origin, plate_w, plate_h, depth_w, depth_h, depth_buf,
            s_near, s_far, u=u, v=v, front_offset=0.14,
        )
        mesh = bpy.data.meshes.new(name + "Mesh")
        verts = [(-radius, 0.0, -radius), (radius, 0.0, -radius), (radius, 0.0, radius), (-radius, 0.0, radius)]
        mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
        uv_layer = mesh.uv_layers.new(name="UVMap")
        for li, uv in zip(mesh.polygons[0].loop_indices, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            uv_layer.data[li].uv = uv

        obj = bpy.data.objects.new(name, mesh)
        obj.location = pos
        obj.visible_shadow = False
        scene.collection.objects.link(obj)

        mat = bpy.data.materials.new(name + "Mat")
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Location"].default_value = (-0.5, -0.5, 0.0)
        mapping.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
        nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])

        grad = nt.nodes.new("ShaderNodeTexGradient")
        grad.gradient_type = "QUADRATIC_SPHERE"
        nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])

        strength_val = nt.nodes.new("ShaderNodeValue")
        strength_val.outputs[0].default_value = base_s

        mult = nt.nodes.new("ShaderNodeMath")
        mult.operation = "MULTIPLY"
        nt.links.new(grad.outputs["Fac"], mult.inputs[0])
        nt.links.new(strength_val.outputs[0], mult.inputs[1])

        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        nt.links.new(mult.outputs["Value"], emit.inputs["Strength"])

        add_sh = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(transp.outputs["BSDF"], add_sh.inputs[0])
        nt.links.new(emit.outputs["Emission"], add_sh.inputs[1])

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(add_sh.outputs["Shader"], out.inputs["Surface"])
        obj.data.materials.append(mat)

        # Gentle organic flicker.
        for f in range(1, frames + 1, 2):
            t = (f - 1) / 24.0
            flick = (
                0.65 * math.sin(t * freq * math.pi * 2.0 + idx * 1.3)
                + 0.35 * math.sin(t * freq * 3.7 * math.pi + idx * 2.1)
            )
            strength_val.outputs[0].default_value = max(0.02, base_s + amp * flick)
            strength_val.outputs[0].keyframe_insert(data_path="default_value", frame=f)


def build_camera(scene: bpy.types.Scene, cam_origin: Vector, frames: int) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = 53.0  # slightly tighter than 50mm for safe parallax overscan
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0

    cam_obj = bpy.data.objects.new("Camera", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # Subtle target empty near the mid-street vanishing point.
    target = bpy.data.objects.new("CamTarget", None)
    scene.collection.objects.link(target)

    # Gentle cinematic dolly-in + subtle micro-pan left->right (keeps cat & grate in frame).
    cam_start = Vector((cam_origin.x - 0.36, cam_origin.y + 0.30, cam_origin.z + 0.06))
    cam_end = Vector((cam_origin.x + 0.38, cam_origin.y + 2.35, cam_origin.z - 0.02))
    tgt_start = Vector((-0.22, 0.0, -0.06))
    tgt_end = Vector((0.18, 0.0, -0.10))

    cam_obj.location = cam_start
    cam_obj.keyframe_insert(data_path="location", frame=1)
    cam_obj.location = cam_end
    cam_obj.keyframe_insert(data_path="location", frame=frames)

    target.location = tgt_start
    target.keyframe_insert(data_path="location", frame=1)
    target.location = tgt_end
    target.keyframe_insert(data_path="location", frame=frames)

    # Smooth ease-in-out cinematic curve.
    for obj in (cam_obj, target):
        if obj.animation_data and obj.animation_data.action:
            for fc in _iter_fcurves(obj.animation_data.action):
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER"
                    kp.handle_left_type = "AUTO_CLAMPED"
                    kp.handle_right_type = "AUTO_CLAMPED"

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    return cam_obj


def encode_mp4(frames_dir: Path, out_mp4: Path, fps: int) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-framerate",
        str(fps),
        "-i",
        str(frames_dir / "frame_%03d.png"),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    print("[render] Encoding MP4:", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main() -> None:
    t0 = time.perf_counter()
    args = parse_args()
    out_dir = Path(args.out_dir)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    clear_scene()
    scene = bpy.context.scene
    setup_render(scene, args)

    plate_w, plate_h = 16.0, 9.0
    # Distance for 50mm lens on 36mm sensor to exactly frame 16.0 units wide.
    cam_dist = (plate_w * 0.5) * (50.0 / 18.0)
    cam_origin = Vector((0.0, -cam_dist, 0.0))

    depth_w, depth_h, depth_buf = load_depth_samples(args.depth)
    print(f"[build] Loaded depth map {args.depth} ({depth_w}x{depth_h})")

    build_projected_plate(
        scene,
        args.plate,
        depth_w,
        depth_h,
        depth_buf,
        cam_origin,
        plate_w,
        plate_h,
        args.grid_x,
        args.grid_y,
        args.s_near,
        args.s_far,
    )
    build_storm_grate_steam(
        scene,
        cam_origin,
        plate_w,
        plate_h,
        depth_w,
        depth_h,
        depth_buf,
        args.s_near,
        args.s_far,
        args.frames,
    )
    build_flickering_glows(
        scene,
        cam_origin,
        plate_w,
        plate_h,
        depth_w,
        depth_h,
        depth_buf,
        args.s_near,
        args.s_far,
        args.frames,
    )
    build_rain_layers(scene, cam_origin, plate_w, plate_h, args.frames)
    build_camera(scene, cam_origin, args.frames)

    if args.save_blend:
        blend_path = out_dir / "depth_proj_stenstan.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        print(f"[build] Saved {blend_path}")

    scene.render.filepath = str(frames_dir / "frame_")
    print(
        f"[render] Rendering {args.frames} frames ({args.width}x{args.height}, "
        f"{args.samples} samples, Cycles CPU)..."
    )
    bpy.ops.render.render(animation=True)

    # Copy key frames to out_dir with clean names.
    for src_idx, dst_name in ((1, "frame_001.png"), (args.frames // 2, "frame_048.png"), (args.frames, "frame_096.png")):
        src = frames_dir / f"frame_{src_idx:04d}.png"
        dst = out_dir / dst_name
        if src.exists():
            dst.write_bytes(src.read_bytes())

    # Rename frame_0001.png -> frame_001.png pattern for ffmpeg.
    for f in range(1, args.frames + 1):
        src4 = frames_dir / f"frame_{f:04d}.png"
        dst3 = frames_dir / f"frame_{f:03d}.png"
        if src4.exists():
            os.replace(src4, dst3)

    out_mp4 = out_dir / "depth_proj_stenstan.mp4"
    encode_mp4(frames_dir, out_mp4, args.fps)

    elapsed = time.perf_counter() - t0
    print(f"[done] Rendered {out_mp4} in {elapsed:.2f}s")


if __name__ == "__main__":
    main()
