"""Build and render a 90s cel-anime 3D Sundsvall Stenstan scene with a 2.5D character card.

Designed for Blender 5.3.1 headless EEVEE (inspired by NVlabs/nanolize's code-to-video
approach), matching the palette and architectural rhythm of:
  projects/002_sundsvall_future/references/final_bible/01_sundsvall_stenstan_LOCKED.jpg

Usage:
  blender --background --python build_stenstan_cel.py -- --frames 96
  blender --background --python build_stenstan_cel.py -- --only-keyframes
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
CARD_IMAGE_PATH = SCRIPT_DIR / "protagonist_card.png"


# ---------------------------------------------------------------------------
# CLI & Scene Utilities
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    p = argparse.ArgumentParser(description="Build and render cel-anime Sundsvall Stenstan.")
    p.add_argument("--out-dir", type=Path, default=SCRIPT_DIR, help="Output directory")
    p.add_argument("--frames", type=int, default=96, help="Total frames (24 fps => 4.0s)")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--samples", type=int, default=20, help="EEVEE TAA render samples")
    p.add_argument("--only-keyframes", action="store_true", help="Render frames 1, 48, 96 only")
    p.add_argument("--no-render", action="store_true", help="Build .blend only without rendering")
    p.add_argument("--save-blend", action="store_true", default=True, help="Save stenstan_cel.blend")
    return p.parse_args(argv)


def reset_scene() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    return scene


def get_or_create_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_obj(obj: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def make_box(
    name: str,
    size: tuple[float, float, float],
    location: tuple[float, float, float],
    col: bpy.types.Collection,
    mat: bpy.types.Material | None = None,
    outline_mat: bpy.types.Material | None = None,
    outline_thickness: float = 0.04,
    bevel_width: float = 0.0,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel_width > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel_width,
            segments=1,
            affect="EDGES",
            clamp_overlap=True,
        )
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = rotation
    link_obj(obj, col)

    if mat is not None:
        obj.data.materials.append(mat)
    if outline_mat is not None and outline_thickness > 0.0:
        add_inverted_hull(obj, outline_mat, outline_thickness)
    return obj


def make_cylinder(
    name: str,
    radius: float,
    depth: float,
    segments: int,
    location: tuple[float, float, float],
    col: bpy.types.Collection,
    mat: bpy.types.Material | None = None,
    outline_mat: bpy.types.Material | None = None,
    outline_thickness: float = 0.025,
    radius_top: float | None = None,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    r2 = radius if radius_top is None else radius_top
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=r2,
        depth=depth,
    )
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = rotation
    link_obj(obj, col)
    if mat is not None:
        obj.data.materials.append(mat)
    if outline_mat is not None and outline_thickness > 0.0:
        add_inverted_hull(obj, outline_mat, outline_thickness)
    return obj


def add_inverted_hull(
    obj: bpy.types.Object,
    outline_mat: bpy.types.Material,
    thickness: float = 0.04,
) -> None:
    """Attach a crisp backface-culled inverted-hull cel outline via Solidify."""
    if len(obj.data.materials) == 0:
        return
    obj.data.materials.append(outline_mat)
    mat_idx = len(obj.data.materials) - 1
    mod = obj.modifiers.new(name="CelOutline", type="SOLIDIFY")
    mod.thickness = thickness
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.use_rim = False
    mod.use_rim_only = False
    mod.material_offset = mat_idx


# ---------------------------------------------------------------------------
# Materials (90s Cel/Toon + Wet Reflections + Ink Outlines)
# ---------------------------------------------------------------------------

def build_ink_outline_material(name: str = "Mat_InkOutline", color=(0.006, 0.008, 0.016, 1.0)) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    geom.location = (-200, 120)

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (40, -120)

    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (40, 80)
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = 1.0

    # Show ink only on flipped backfaces -> 100% reliable inverted hull in EEVEE 5.3.1
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (300, 0)
    nt.links.new(geom.outputs["Backfacing"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_cel_material(
    name: str,
    base_color: tuple[float, float, float],
    shadow_tint: tuple[float, float, float] = (0.14, 0.19, 0.30),
    highlight_tint: tuple[float, float, float] = (1.08, 1.02, 0.94),
    noise_scale: float = 0.0,
    noise_contrast: float = 0.12,
    brick_scale: float = 0.0,
    emission_strength: float = 0.0,
    emission_color: tuple[float, float, float] | None = None,
) -> bpy.types.Material:
    """Create a 3-band stepped cel/toon material using Shader to RGB + ColorRamp."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (950, 0)

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.location = (-350, 220)
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.inputs["Roughness"].default_value = 0.85

    s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-130, 220)
    nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (90, 220)
    cr = ramp.color_ramp
    cr.interpolation = "LINEAR"
    # Tight steps for crisp 90s anime cel shading without harsh aliasing
    cr.elements[0].position = 0.07
    cr.elements[0].color = (*shadow_tint, 1.0)
    cr.elements[1].position = 0.11
    cr.elements[1].color = (0.58, 0.61, 0.68, 1.0)
    e2 = cr.elements.new(0.42)
    e2.color = (0.60, 0.62, 0.68, 1.0)
    e3 = cr.elements.new(0.46)
    e3.color = (*highlight_tint, 1.0)
    nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

    # Base color with optional subtle procedural grit or brick pattern
    color_node_out = None
    if brick_scale > 0.0:
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-1040, -140)
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-860, -140)
        add_xy = nt.nodes.new("ShaderNodeMath")
        add_xy.operation = "ADD"
        add_xy.location = (-700, -80)
        comb = nt.nodes.new("ShaderNodeCombineXYZ")
        comb.location = (-560, -140)
        nt.links.new(tex_coord.outputs["Object"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["X"], add_xy.inputs[0])
        nt.links.new(sep.outputs["Y"], add_xy.inputs[1])
        nt.links.new(add_xy.outputs["Value"], comb.inputs["X"])
        nt.links.new(sep.outputs["Z"], comb.inputs["Y"])

        brick = nt.nodes.new("ShaderNodeTexBrick")
        brick.location = (-380, -140)
        brick.inputs["Scale"].default_value = brick_scale
        brick.inputs["Mortar Size"].default_value = 0.022
        brick.inputs["Mortar Smooth"].default_value = 0.12
        brick.inputs["Brick Width"].default_value = 0.72
        brick.inputs["Row Height"].default_value = 0.28
        c1 = (*base_color, 1.0)
        c2 = (base_color[0] * 0.78, base_color[1] * 0.75, base_color[2] * 0.72, 1.0)
        cm = (base_color[0] * 0.36, base_color[1] * 0.34, base_color[2] * 0.36, 1.0)
        brick.inputs["Color1"].default_value = c1
        brick.inputs["Color2"].default_value = c2
        brick.inputs["Mortar"].default_value = cm
        nt.links.new(comb.outputs["Vector"], brick.inputs["Vector"])
        color_node_out = brick.outputs["Color"]
    elif noise_scale > 0.0:
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-720, -140)
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.location = (-480, -140)
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 3.5
        nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

        mix_n = nt.nodes.new("ShaderNodeMix")
        mix_n.data_type = "RGBA"
        mix_n.location = (-200, -140)
        mix_n.inputs["Factor"].default_value = noise_contrast
        mix_n.inputs[6].default_value = (*base_color, 1.0)
        mix_n.inputs[7].default_value = (
            base_color[0] * 0.58,
            base_color[1] * 0.59,
            base_color[2] * 0.64,
            1.0,
        )
        nt.links.new(noise.outputs["Fac"], mix_n.inputs["Factor"])
        color_node_out = mix_n.outputs[2]

    mult = nt.nodes.new("ShaderNodeMix")
    mult.data_type = "RGBA"
    mult.blend_type = "MULTIPLY"
    mult.location = (410, 80)
    mult.inputs["Factor"].default_value = 1.0
    if color_node_out is not None:
        nt.links.new(color_node_out, mult.inputs[6])
    else:
        mult.inputs[6].default_value = (*base_color, 1.0)
    nt.links.new(ramp.outputs["Color"], mult.inputs[7])

    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (650, 80)
    nt.links.new(mult.outputs[2], em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.0

    if emission_strength > 0.0:
        add_em = nt.nodes.new("ShaderNodeEmission")
        add_em.location = (650, -120)
        ec = base_color if emission_color is None else emission_color
        add_em.inputs["Color"].default_value = (*ec, 1.0)
        add_em.inputs["Strength"].default_value = emission_strength

        add_sh = nt.nodes.new("ShaderNodeAddShader")
        add_sh.location = (800, 0)
        nt.links.new(em.outputs["Emission"], add_sh.inputs[0])
        nt.links.new(add_em.outputs["Emission"], add_sh.inputs[1])
        nt.links.new(add_sh.outputs["Shader"], out.inputs["Surface"])
    else:
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])

    return mat


def build_wet_cobble_material(name: str = "Mat_WetCobble") -> bpy.types.Material:
    """Wet reflective Stenstan cobblestone with crisp puddle mask and bump."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (560, 0)
    bsdf.inputs["Specular IOR Level"].default_value = 0.72
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.65
        bsdf.inputs["Coat Roughness"].default_value = 0.06

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-860, 0)

    # Cobblestone brick texture
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.location = (-480, 220)
    brick.offset = 0.5
    brick.inputs["Scale"].default_value = 2.6
    brick.inputs["Brick Width"].default_value = 0.34
    brick.inputs["Row Height"].default_value = 0.22
    brick.inputs["Mortar Size"].default_value = 0.035
    brick.inputs["Mortar Smooth"].default_value = 0.1
    brick.inputs["Color1"].default_value = (0.10, 0.12, 0.15, 1.0)
    brick.inputs["Color2"].default_value = (0.065, 0.075, 0.10, 1.0)
    brick.inputs["Mortar"].default_value = (0.025, 0.030, 0.042, 1.0)
    nt.links.new(tex_coord.outputs["Object"], brick.inputs["Vector"])

    # Puddle mask (stepped Noise -> mirror puddles vs damp cobbles)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-500, -140)
    noise.inputs["Scale"].default_value = 0.24
    noise.inputs["Detail"].default_value = 4.0
    noise.inputs["Roughness"].default_value = 0.58
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    puddle_ramp = nt.nodes.new("ShaderNodeValToRGB")
    puddle_ramp.location = (-200, -140)
    puddle_ramp.color_ramp.elements[0].position = 0.43
    puddle_ramp.color_ramp.elements[0].color = (0.03, 0.03, 0.03, 1.0)  # glossy puddle
    puddle_ramp.color_ramp.elements[1].position = 0.56
    puddle_ramp.color_ramp.elements[1].color = (0.38, 0.38, 0.38, 1.0)  # damp stone
    nt.links.new(noise.outputs["Fac"], puddle_ramp.inputs["Fac"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (260, -240)
    bump.inputs["Strength"].default_value = 0.28
    bump.inputs["Distance"].default_value = 0.04
    nt.links.new(brick.outputs["Fac"], bump.inputs["Height"])

    # Flatten bump inside puddles
    bump_scale = nt.nodes.new("ShaderNodeMath")
    bump_scale.operation = "MULTIPLY"
    bump_scale.location = (80, -220)
    nt.links.new(puddle_ramp.outputs["Color"], bump_scale.inputs[0])
    bump_scale.inputs[1].default_value = 0.65
    nt.links.new(bump_scale.outputs["Value"], bump.inputs["Strength"])

    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(puddle_ramp.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_emissive_material(name: str, color: tuple[float, float, float], strength: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def build_rain_material(name: str = "Mat_RainStreak") -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.68, 0.80, 0.96, 1.0)
    em.inputs["Strength"].default_value = 1.6
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.16
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_steam_material(name: str = "Mat_Steam") -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")

    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Location"].default_value = (-0.5, -0.5, 0.0)
    mapping.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.2
    noise.inputs["Detail"].default_value = 3.0
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    mult = nt.nodes.new("ShaderNodeMath")
    mult.operation = "MULTIPLY"
    nt.links.new(grad.outputs["Fac"], mult.inputs[0])
    nt.links.new(noise.outputs["Fac"], mult.inputs[1])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.14
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.65
    ramp.color_ramp.elements[1].color = (0.28, 0.28, 0.28, 1.0)
    nt.links.new(mult.outputs["Value"], ramp.inputs["Fac"])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.68, 0.76, 0.84, 1.0)
    em.inputs["Strength"].default_value = 1.2

    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(ramp.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_character_card_material(image_path: Path) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Mat_ProtagonistCard")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (620, 0)

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.location = (-260, 0)
    img = bpy.data.images.load(str(image_path), check_existing=True)
    img.pack()
    tex.image = img
    tex.extension = "CLIP"

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (100, -140)

    # Slight self-lit cel emission keeps the 2.5D anime linework crisp in night fog
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (100, 80)
    em.inputs["Strength"].default_value = 0.88
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])

    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (380, 0)
    nt.links.new(tex.outputs["Alpha"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def create_material_library() -> dict[str, bpy.types.Material]:
    return {
        "ink": build_ink_outline_material(),
        "cobble": build_wet_cobble_material(),
        "sidewalk": build_cel_material("Mat_Sidewalk", (0.14, 0.16, 0.21), noise_scale=1.6, noise_contrast=0.22),
        "granite": build_cel_material("Mat_Granite", (0.18, 0.19, 0.22), noise_scale=2.2, noise_contrast=0.18),
        "ochre": build_cel_material("Mat_Ochre", (0.52, 0.34, 0.15), brick_scale=1.8),
        "brick": build_cel_material("Mat_Brick", (0.38, 0.12, 0.085), brick_scale=2.4),
        "cream": build_cel_material("Mat_Cream", (0.44, 0.39, 0.33), noise_scale=0.9, noise_contrast=0.14),
        "trim": build_cel_material("Mat_Trim", (0.56, 0.50, 0.41), noise_scale=0.6, noise_contrast=0.08),
        "slate": build_cel_material("Mat_SlateRoof", (0.09, 0.12, 0.17), noise_scale=2.8, noise_contrast=0.18),
        "copper": build_cel_material("Mat_Copper", (0.11, 0.31, 0.26), noise_scale=1.6, noise_contrast=0.16),
        "iron": build_cel_material("Mat_Iron", (0.035, 0.042, 0.058)),
        "awning_teal": build_cel_material("Mat_AwningTeal", (0.07, 0.22, 0.21)),
        "awning_red": build_cel_material("Mat_AwningRed", (0.32, 0.085, 0.095)),
        "concrete": build_cel_material("Mat_Concrete", (0.11, 0.15, 0.20), noise_scale=0.7, noise_contrast=0.22),
        "tower": build_cel_material("Mat_Tower", (0.055, 0.078, 0.115), noise_scale=0.35, noise_contrast=0.18),
        "win_dark": build_cel_material("Mat_WinDark", (0.05, 0.085, 0.14)),
        "win_warm": build_emissive_material("Mat_WinWarm", (1.0, 0.58, 0.19), 1.35),
        "win_shop": build_emissive_material("Mat_WinShop", (1.0, 0.68, 0.28), 1.50),
        "lamp_globe": build_emissive_material("Mat_LampGlobe", (1.0, 0.80, 0.42), 2.8),
        "holo_cyan": build_emissive_material("Mat_HoloCyan", (0.06, 0.78, 1.0), 1.95),
        "holo_amber": build_emissive_material("Mat_HoloAmber", (1.0, 0.48, 0.08), 1.75),
        "holo_magenta": build_emissive_material("Mat_HoloMagenta", (1.0, 0.16, 0.48), 1.70),
        "train_win": build_emissive_material("Mat_TrainWin", (1.0, 0.82, 0.48), 2.1),
        "rain": build_rain_material(),
        "steam": build_steam_material(),
    }


# ---------------------------------------------------------------------------
# Geometry Builders
# ---------------------------------------------------------------------------

def build_street(mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> None:
    # Wet cobblestone roadway
    make_box("Street_Road", (9.2, 74.0, 0.2), (0.0, 21.0, -0.1), col, mats["cobble"])

    # Raised granite sidewalks left & right
    for side, label in ((-1, "L"), (1, "R")):
        make_box(
            f"Sidewalk_{label}",
            (3.6, 74.0, 0.22),
            (side * 6.0, 21.0, 0.01),
            col,
            mats["sidewalk"],
            mats["ink"],
            outline_thickness=0.025,
        )
        make_box(
            f"Curb_{label}",
            (0.28, 74.0, 0.24),
            (side * 4.25, 21.0, 0.02),
            col,
            mats["granite"],
            mats["ink"],
            outline_thickness=0.022,
        )

    # Foreground drain grate (left curb edge, matching reference)
    make_box("Drain_Frame", (0.95, 1.35, 0.04), (-2.3, 1.8, 0.01), col, mats["iron"], mats["ink"], 0.015)
    for i in range(6):
        make_box(f"Drain_Bar_{i}", (0.82, 0.06, 0.05), (-2.3, 1.30 + i * 0.20, 0.015), col, mats["granite"])


def build_stenstan_building(
    name: str,
    side: int,
    y_center: float,
    length: float,
    depth: float,
    height: float,
    facade_mat: bpy.types.Material,
    awning_mat: bpy.types.Material,
    mats: dict[str, bpy.types.Material],
    col: bpy.types.Collection,
    has_turret: bool = False,
    seed: int = 1,
) -> None:
    rng = random.Random(seed)
    x_front = side * 7.2
    x_center = x_front + side * (depth * 0.5)
    inward = -side  # points toward street center

    # Main stone mass
    make_box(name, (depth, length, height), (x_center, y_center, height * 0.5), col, facade_mat, mats["ink"], 0.045)

    # Granite plinth
    make_box(
        f"{name}_Plinth",
        (depth + 0.16, length + 0.08, 1.15),
        (x_center, y_center, 0.575),
        col,
        mats["granite"],
        mats["ink"],
        0.03,
    )

    # Ground-floor shopfront windows + awnings
    num_bays = max(2, int(length // 2.8))
    bay_w = length / num_bays
    for b in range(num_bays):
        by = (y_center - length * 0.5) + (b + 0.5) * bay_w
        # Shop glass
        win_mat = mats["win_shop"] if rng.random() > 0.18 else mats["win_dark"]
        make_box(
            f"{name}_ShopWin_{b}",
            (0.14, bay_w * 0.68, 2.35),
            (x_front + inward * 0.06, by, 1.95),
            col,
            win_mat,
            mats["ink"],
            0.025,
        )
        # Shop frame mullions
        make_box(
            f"{name}_ShopFrame_{b}",
            (0.22, bay_w * 0.72, 0.16),
            (x_front + inward * 0.10, by, 3.16),
            col,
            mats["trim"],
        )
        # Awning overhanging sidewalk
        make_box(
            f"{name}_Awning_{b}",
            (1.15, bay_w * 0.78, 0.14),
            (x_front + inward * 0.58, by, 3.38),
            col,
            awning_mat,
            mats["ink"],
            0.022,
            rotation=(0.0, side * 0.36, 0.0),
        )

    # Horizontal stone string courses & top cornice
    floors = max(2, int((height - 3.6) // 3.4))
    for fl in range(floors + 1):
        fz = 3.85 + fl * 3.4
        if fz > height + 0.2:
            break
        proj = 0.36 if fl == floors else 0.18
        make_box(
            f"{name}_Cornice_{fl}",
            (depth + proj * 2.0, length + 0.16, 0.26 if fl == floors else 0.16),
            (x_center, y_center, fz),
            col,
            mats["trim"],
            mats["ink"],
            0.022,
        )

    # Upper-floor windows with cream stone surrounds
    for fl in range(floors):
        wz = 5.45 + fl * 3.4
        if wz + 1.0 > height:
            break
        for b in range(num_bays):
            by = (y_center - length * 0.5) + (b + 0.5) * bay_w
            is_lit = rng.random() < 0.36
            w_mat = mats["win_warm"] if is_lit else mats["win_dark"]
            # Stone surround
            make_box(
                f"{name}_WSurr_{fl}_{b}",
                (0.18, 1.48, 2.28),
                (x_front + inward * 0.08, by, wz),
                col,
                mats["trim"],
                mats["ink"],
                0.018,
            )
            # Pane
            make_box(
                f"{name}_WPane_{fl}_{b}",
                (0.22, 1.12, 1.88),
                (x_front + inward * 0.12, by, wz),
                col,
                w_mat,
            )
            # Center mullion bar
            make_box(
                f"{name}_WMull_{fl}_{b}",
                (0.26, 0.08, 1.90),
                (x_front + inward * 0.15, by, wz),
                col,
                mats["iron"],
            )
            # Occasional wrought-iron balcony
            if fl == 0 and b == 1 and rng.random() < 0.65:
                make_box(
                    f"{name}_BalcBase_{fl}_{b}",
                    (0.95, 2.0, 0.14),
                    (x_front + inward * 0.48, by, wz - 1.10),
                    col,
                    mats["iron"],
                    mats["ink"],
                    0.02,
                )
                make_box(
                    f"{name}_BalcRail_{fl}_{b}",
                    (0.08, 2.0, 0.78),
                    (x_front + inward * 0.92, by, wz - 0.68),
                    col,
                    mats["iron"],
                )

    # Mansard slate roof
    roof_h = 3.1
    make_box(
        f"{name}_Mansard",
        (depth - 0.8, length - 0.3, roof_h),
        (x_center, y_center, height + roof_h * 0.5),
        col,
        mats["slate"],
        mats["ink"],
        0.04,
    )
    # Dormers along mansard edge
    for b in range(0, num_bays, 2):
        by = (y_center - length * 0.5) + (b + 0.5) * bay_w
        make_box(
            f"{name}_Dormer_{b}",
            (0.85, 1.1, 1.45),
            (x_front + inward * 0.15, by, height + 1.2),
            col,
            mats["slate"],
            mats["ink"],
            0.022,
        )

    # Iconic Stenstan copper-green turret cupola
    if has_turret:
        ty = y_center - length * 0.40
        tx = x_front + inward * 0.12
        make_cylinder(
            f"{name}_TurretBase",
            1.45,
            3.8,
            10,
            (tx, ty, height + 1.6),
            col,
            facade_mat,
            mats["ink"],
            0.03,
        )
        make_cylinder(
            f"{name}_TurretDome",
            1.58,
            3.2,
            10,
            (tx, ty, height + 4.9),
            col,
            mats["copper"],
            mats["ink"],
            0.03,
            radius_top=0.14,
        )
        make_cylinder(
            f"{name}_TurretSpire",
            0.08,
            2.2,
            6,
            (tx, ty, height + 7.2),
            col,
            mats["copper"],
        )


def build_far_city_and_viaduct(mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    # Closing Stenstan building at far T-junction (y=46)
    make_box("Far_Stenstan_Main", (26.0, 8.0, 12.2), (0.0, 48.0, 6.1), col, mats["brick"], mats["ink"], 0.05)
    make_box("Far_Stenstan_Cornice", (26.6, 8.4, 0.35), (0.0, 48.0, 12.2), col, mats["trim"], mats["ink"], 0.03)
    make_box("Far_Stenstan_Roof", (25.0, 7.2, 3.0), (0.0, 48.0, 13.7), col, mats["slate"], mats["ink"], 0.04)
    # Far clocktower cupola
    make_box("Far_Tower_Base", (4.6, 4.6, 5.2), (-4.6, 46.8, 14.5), col, mats["cream"], mats["ink"], 0.035)
    make_cylinder(
        "Far_Tower_Dome",
        2.5,
        4.6,
        10,
        (-4.6, 46.8, 19.2),
        col,
        mats["copper"],
        mats["ink"],
        0.03,
        radius_top=0.22,
    )
    # Far lit window grid
    for r in range(3):
        for c in range(7):
            wx = -9.5 + c * 3.1
            wz = 3.2 + r * 3.1
            wmat = mats["win_warm"] if (r + c) % 3 == 0 else mats["win_dark"]
            make_box(f"Far_Win_{r}_{c}", (1.1, 0.25, 1.8), (wx, 43.95, wz), col, wmat)

    # Elevated futuristic monorail viaduct crossing behind rooftops
    make_box(
        "Viaduct_Deck",
        (68.0, 3.2, 1.45),
        (0.0, 38.0, 16.4),
        col,
        mats["concrete"],
        mats["ink"],
        0.06,
        rotation=(0.0, 0.075, 0.0),
    )
    for px in (-18.0, -7.8, 9.2, 22.0):
        pier_h = 16.2 - px * 0.075
        make_box(
            f"Viaduct_Pier_{px}",
            (2.1, 2.2, pier_h),
            (px, 38.0, pier_h * 0.5),
            col,
            mats["concrete"],
            mats["ink"],
            0.05,
        )

    # Animated futuristic monorail train gliding along viaduct
    train_root = bpy.data.objects.new("Monorail_Train", None)
    train_root.location = (-22.0, 37.2, 17.55 + 22.0 * 0.075)
    train_root.rotation_euler = (0.0, 0.075, 0.0)
    link_obj(train_root, col)

    body = make_box("Train_Body", (13.5, 1.8, 1.65), (0.0, 0.0, 0.0), col, mats["concrete"], mats["ink"], 0.04)
    body.parent = train_root
    win_strip = make_box("Train_Windows", (12.2, 1.9, 0.45), (0.0, 0.0, 0.16), col, mats["train_win"])
    win_strip.parent = train_root

    # Towering brutalist megastructures in background mist
    tower_specs = [
        (-20.0, 68.0, 11.0, 10.0, 56.0),
        (-6.0, 76.0, 14.0, 12.0, 68.0),
        (11.0, 70.0, 12.0, 11.0, 60.0),
        (25.0, 66.0, 10.0, 9.0, 48.0),
        (2.0, 92.0, 16.0, 12.0, 74.0),
    ]
    for i, (tx, ty, tw, td, th) in enumerate(tower_specs):
        make_box(f"MegaTower_{i}", (tw, td, th), (tx, ty, th * 0.5), col, mats["tower"], mats["ink"], 0.08)
        # Sparse horizontal cyan accent bands
        for bz in (24.0, 34.0, 44.0):
            if bz < th - 4.0:
                make_box(
                    f"MegaBand_{i}_{int(bz)}",
                    (tw + 0.25, 0.35, 0.42),
                    (tx, ty - td * 0.5 - 0.08, bz),
                    col,
                    mats["holo_cyan"],
                )
    return train_root


def build_lamps_signs_and_wires(mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> None:
    # Classic Stenstan streetlamps lining both curbs
    lamp_ys = (-2.0, 6.5, 15.5, 24.5, 33.5)
    for side, label in ((-1, "L"), (1, "R")):
        for idx, ly in enumerate(lamp_ys):
            lx = side * 4.55
            make_cylinder(f"LampPole_{label}_{idx}", 0.09, 4.7, 8, (lx, ly, 2.35), col, mats["iron"], mats["ink"], 0.015)
            make_cylinder(f"LampBase_{label}_{idx}", 0.19, 0.7, 8, (lx, ly, 0.35), col, mats["iron"], mats["ink"], 0.015)

            mesh = bpy.data.meshes.new(f"LampGlobe_{label}_{idx}")
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=0.29)
            bm.to_mesh(mesh)
            bm.free()
            globe = bpy.data.objects.new(f"LampGlobe_{label}_{idx}", mesh)
            globe.location = (lx, ly, 4.88)
            link_obj(globe, col)
            globe.data.materials.append(mats["lamp_globe"])

            # Warm point light casting pools on wet cobblestones
            ldata = bpy.data.lights.new(f"LampLight_{label}_{idx}", type="POINT")
            ldata.energy = 680.0 if idx < 3 else 480.0
            ldata.color = (1.0, 0.64, 0.26)
            ldata.shadow_soft_size = 0.45
            ldata.use_shadow = idx < 2
            lobj = bpy.data.objects.new(f"LampLight_{label}_{idx}", ldata)
            lobj.location = (lx - side * 0.4, ly, 4.55)
            link_obj(lobj, col)

    # Vertical glowing holographic signage on building facades
    sign_specs = [
        (-1, 5.2, 6.2, 0.25, 0.85, 3.2, "holo_cyan", (0.14, 0.88, 1.0)),
        (1, 3.6, 5.8, 0.25, 0.90, 2.8, "holo_amber", (1.0, 0.62, 0.18)),
        (1, 12.8, 7.0, 0.25, 0.92, 3.6, "holo_cyan", (0.14, 0.90, 1.0)),
        (-1, 16.4, 6.8, 0.25, 0.82, 3.0, "holo_magenta", (1.0, 0.26, 0.56)),
        (1, 22.8, 6.4, 0.25, 0.88, 3.1, "holo_cyan", (0.14, 0.88, 1.0)),
        (-1, 26.2, 7.2, 0.25, 0.85, 2.9, "holo_amber", (1.0, 0.62, 0.18)),
    ]
    for i, (side, sy, sz, thick, sw, sh, mat_key, light_col) in enumerate(sign_specs):
        sx = side * 6.0
        make_box(f"HoloSign_{i}", (sw, thick, sh), (sx, sy, sz), col, mats[mat_key], mats["ink"], 0.025)
        make_box(f"HoloBracket_{i}", (1.15, 0.12, 0.12), (side * 6.6, sy, sz + sh * 0.35), col, mats["iron"])
        make_box(f"HoloBracketB_{i}", (1.15, 0.12, 0.12), (side * 6.6, sy, sz - sh * 0.35), col, mats["iron"])

        ldata = bpy.data.lights.new(f"HoloLight_{i}", type="POINT")
        ldata.energy = 420.0
        ldata.color = light_col
        ldata.shadow_soft_size = 0.6
        ldata.use_shadow = False
        lobj = bpy.data.objects.new(f"HoloLight_{i}", ldata)
        lobj.location = (sx - side * 0.8, sy, sz)
        link_obj(lobj, col)

    # Overhead utility wires crisscrossing the street
    wire_heights = (8.8, 9.6, 10.7, 11.4)
    for i, wy in enumerate((2.0, 10.5, 19.0, 28.0)):
        wz = wire_heights[i % len(wire_heights)]
        curve_data = bpy.data.curves.new(f"Wire_{i}", type="CURVE")
        curve_data.dimensions = "3D"
        curve_data.bevel_depth = 0.022
        spline = curve_data.splines.new("BEZIER")
        spline.bezier_points.add(2)
        pts = [(-7.2, wy, wz), (0.0, wy + 0.6, wz - 0.85), (7.2, wy - 0.4, wz + 0.15)]
        for bp, pt in zip(spline.bezier_points, pts):
            bp.co = pt
            bp.handle_left_type = "AUTO"
            bp.handle_right_type = "AUTO"
        wobj = bpy.data.objects.new(f"Wire_{i}", curve_data)
        wobj.data.materials.append(mats["iron"])
        link_obj(wobj, col)


def build_rain_and_steam(mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> list[bpy.types.Object]:
    """Create 3 layered planes of thin diagonal rain streaks + grate steam."""
    rng = random.Random(42)
    rain_layers: list[bpy.types.Object] = []

    for layer_idx, (y_base, count, w_scale, h_scale) in enumerate(
        ((-3.5, 58, 0.012, 0.55), (3.5, 85, 0.014, 0.68), (13.5, 95, 0.018, 0.82))
    ):
        mesh = bpy.data.meshes.new(f"RainLayer_{layer_idx}")
        bm = bmesh.new()
        for _ in range(count):
            rx = rng.uniform(-7.0, 7.0)
            rz = rng.uniform(0.0, 12.0)
            ry = y_base + rng.uniform(-2.0, 2.0)
            dx = 0.065  # subtle wind slant
            v0 = bm.verts.new((rx, ry, rz))
            v1 = bm.verts.new((rx + w_scale, ry, rz))
            v2 = bm.verts.new((rx + w_scale + dx, ry, rz + h_scale))
            v3 = bm.verts.new((rx + dx, ry, rz + h_scale))
            bm.faces.new((v0, v1, v2, v3))
        bm.to_mesh(mesh)
        bm.free()

        robj = bpy.data.objects.new(f"RainLayer_{layer_idx}", mesh)
        robj.data.materials.append(mats["rain"])
        robj.visible_shadow = False
        link_obj(robj, col)
        rain_layers.append(robj)

    # Steam plume rising above foreground drain grate
    for i, (ox, oy, oz, sz) in enumerate(((-2.3, 1.8, 0.85, 1.85), (-2.1, 2.0, 1.45, 2.25))):
        bpy.ops.mesh.primitive_plane_add(size=sz, location=(ox, oy, oz), rotation=(math.pi * 0.5, 0.0, 0.0))
        sobj = bpy.context.active_object
        sobj.name = f"GrateSteam_{i}"
        sobj.data.materials.append(mats["steam"])
        sobj.visible_shadow = False
        link_obj(sobj, col)

    return rain_layers


def build_character_card(cam_obj: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object | None:
    if not CARD_IMAGE_PATH.exists():
        print(f"WARNING: Card image missing at {CARD_IMAGE_PATH}")
        return None

    mat = build_character_card_material(CARD_IMAGE_PATH)
    # Match image aspect ratio (512 x 615 => height / width = 1.201)
    card_w = 1.38
    card_h = card_w * (615.0 / 512.0)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(1.82, 4.6, 1.22), rotation=(math.pi * 0.5, 0.0, 0.0))
    card = bpy.context.active_object
    card.name = "CharacterCard_Protagonist"
    card.scale = (card_w, card_h, 1.0)
    card.data.materials.append(mat)
    card.visible_shadow = False
    link_obj(card, col)

    # Face camera around vertical Z axis so billboard parallax stays natural
    con = card.constraints.new(type="LOCKED_TRACK")
    con.target = cam_obj
    con.track_axis = "TRACK_Z"
    con.lock_axis = "LOCK_Y"
    return card


# ---------------------------------------------------------------------------
# World, Lighting, Camera & Animation
# ---------------------------------------------------------------------------

def setup_world_and_lighting(scene: bpy.types.Scene, col: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("World_StenstanNight")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (560, 0)

    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (220, 120)
    bg.inputs["Color"].default_value = (0.020, 0.034, 0.058, 1.0)
    bg.inputs["Strength"].default_value = 0.34
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Clamped volumetric mist for moody storm depth without washing out foreground
    vol = nt.nodes.new("ShaderNodeVolumeScatter")
    vol.location = (220, -100)
    vol.inputs["Color"].default_value = (0.28, 0.40, 0.56, 1.0)
    vol.inputs["Density"].default_value = 0.0068
    vol.inputs["Anisotropy"].default_value = 0.42
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])

    # Cool storm skylight/moonlight sun casting clean cel shadow bands
    sun_data = bpy.data.lights.new("Key_MoonStorm", type="SUN")
    sun_data.energy = 1.05
    sun_data.color = (0.58, 0.72, 0.96)
    sun_data.angle = math.radians(3.5)
    sun_obj = bpy.data.objects.new("Key_MoonStorm", sun_data)
    sun_obj.rotation_euler = (math.radians(52.0), math.radians(-18.0), math.radians(38.0))
    link_obj(sun_obj, col)


def setup_camera_and_animation(
    scene: bpy.types.Scene,
    train_root: bpy.types.Object,
    rain_layers: list[bpy.types.Object],
    frames: int,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new("Cam_Main")
    cam_data.lens = 28.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 220.0
    cam_obj = bpy.data.objects.new("Cam_Main", cam_data)
    link_obj(cam_obj, col)
    scene.camera = cam_obj

    # Smooth forward push along the wet street (creates strong parallax past the 2.5D card)
    cam_start = Vector((-0.65, -9.8, 1.85))
    cam_end = Vector((-0.25, -1.6, 1.68))

    target = bpy.data.objects.new("Cam_Target", None)
    target.location = (0.35, 22.0, 4.4)
    link_obj(target, col)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    cam_obj.location = cam_start
    cam_obj.keyframe_insert(data_path="location", frame=1)
    cam_obj.location = cam_end
    cam_obj.keyframe_insert(data_path="location", frame=frames)

    # Slight drift on look target for organic cinematic feel
    target.location = (0.35, 22.0, 4.4)
    target.keyframe_insert(data_path="location", frame=1)
    target.location = (0.55, 24.0, 4.85)
    target.keyframe_insert(data_path="location", frame=frames)

    # Animate monorail train smoothly left -> right across viaduct
    train_root.location = (-24.0, 37.2, 17.55 + 24.0 * 0.075)
    train_root.keyframe_insert(data_path="location", frame=1)
    train_root.location = (18.0, 37.2, 17.55 - 18.0 * 0.075)
    train_root.keyframe_insert(data_path="location", frame=frames)

    # Linear interpolation on motion curves for smooth dolly speed
    for obj in (cam_obj, target, train_root):
        if obj.animation_data and obj.animation_data.action:
            for layer in getattr(obj.animation_data.action, "layers", []):
                for strip in getattr(layer, "strips", []):
                    for bag in getattr(strip, "channelbags", []):
                        for fc in getattr(bag, "fcurves", []):
                            for kp in fc.keyframe_points:
                                kp.interpolation = "LINEAR"

    # Animate rain layers scrolling diagonally downward (looping offset across frames)
    for idx, robj in enumerate(rain_layers):
        speed = 0.22 + idx * 0.05
        for f in range(1, frames + 1):
            t = (f - 1) * speed
            robj.location = (-((t * 0.32) % 1.4), 0.0, -(t % 2.4))
            robj.keyframe_insert(data_path="location", frame=f)

    return cam_obj


def configure_render(scene: bpy.types.Scene, args: argparse.Namespace) -> None:
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.fps = args.fps
    scene.frame_start = 1
    scene.frame_end = args.frames

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"

    eevee = scene.eevee
    eevee.taa_render_samples = args.samples
    eevee.use_raytracing = True
    eevee.use_shadows = True
    eevee.volumetric_start = 1.0
    eevee.volumetric_end = 110.0
    eevee.volumetric_tile_size = "4"
    eevee.volumetric_samples = 32
    eevee.use_volumetric_shadows = False

    # Color management: crisp, moody 90s anime night contrast
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = -0.35
    scene.view_settings.gamma = 1.0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    args = parse_args()
    out_dir = args.out_dir.resolve()
    frames_dir = out_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    scene = reset_scene()
    col_env = get_or_create_collection("Environment")
    col_fx = get_or_create_collection("Atmosphere")
    col_cam = get_or_create_collection("CameraAndLights")

    mats = create_material_library()
    build_street(mats, col_env)

    # Left row (Stenstan stone buildings)
    left_specs = [
        ("Bldg_L0", -1, 1.5, 11.5, 8.0, 13.5, mats["ochre"], mats["awning_teal"], True, 11),
        ("Bldg_L1", -1, 13.2, 11.5, 8.0, 15.0, mats["brick"], mats["awning_red"], False, 12),
        ("Bldg_L2", -1, 25.0, 11.5, 8.0, 13.8, mats["cream"], mats["awning_teal"], True, 13),
        ("Bldg_L3", -1, 36.8, 11.5, 8.0, 12.8, mats["brick"], mats["awning_red"], False, 14),
    ]
    # Right row (Stenstan stone buildings)
    right_specs = [
        ("Bldg_R0", 1, 0.5, 11.5, 8.0, 14.2, mats["ochre"], mats["awning_red"], False, 21),
        ("Bldg_R1", 1, 12.2, 11.5, 8.0, 15.4, mats["brick"], mats["awning_teal"], True, 22),
        ("Bldg_R2", 1, 24.0, 11.5, 8.0, 14.0, mats["ochre"], mats["awning_red"], False, 23),
        ("Bldg_R3", 1, 35.8, 11.5, 8.0, 13.2, mats["cream"], mats["awning_teal"], False, 24),
    ]
    for spec in left_specs + right_specs:
        name, side, yc, length, depth, height, fmat, amat, has_turret, seed = spec
        build_stenstan_building(
            name,
            side,
            yc,
            length,
            depth,
            height,
            fmat,
            amat,
            mats=mats,
            col=col_env,
            has_turret=has_turret,
            seed=seed,
        )

    train_root = build_far_city_and_viaduct(mats, col_env)
    build_lamps_signs_and_wires(mats, col_env)
    rain_layers = build_rain_and_steam(mats, col_fx)
    setup_world_and_lighting(scene, col_cam)
    cam_obj = setup_camera_and_animation(scene, train_root, rain_layers, args.frames, col_cam)
    build_character_card(cam_obj, col_cam)
    configure_render(scene, args)

    build_sec = time.perf_counter() - t0
    if args.save_blend:
        blend_path = out_dir / "stenstan_cel.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        print(f"[build] Saved {blend_path} in {build_sec:.2f}s")

    if args.no_render:
        return

    render_frames = [1, max(1, args.frames // 2), args.frames] if args.only_keyframes else list(range(1, args.frames + 1))
    tr0 = time.perf_counter()
    for f in render_frames:
        scene.frame_set(f)
        out_path = (
            out_dir / f"frame_{f:03d}.png"
            if args.only_keyframes
            else frames_dir / f"frame_{f:04d}.png"
        )
        scene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)

    render_sec = time.perf_counter() - tr0
    spf = render_sec / max(1, len(render_frames))
    stats = {
        "blender_version": bpy.app.version_string,
        "engine": scene.render.engine,
        "resolution": f"{args.width}x{args.height}",
        "samples": args.samples,
        "frames_rendered": len(render_frames),
        "build_seconds": round(build_sec, 3),
        "render_seconds": round(render_sec, 3),
        "seconds_per_frame": round(spf, 3),
        "only_keyframes": args.only_keyframes,
    }
    stats_path = out_dir / ("stats_keyframes.json" if args.only_keyframes else "render_stats.json")
    stats_path.write_text(json.dumps(stats, indent=2) + "\n")
    print(f"[render] Rendered {len(render_frames)} frames in {render_sec:.2f}s ({spf:.3f} s/frame)")


if __name__ == "__main__":
    main()
