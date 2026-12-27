#!/usr/bin/env python3
"""Upgrade stora_torget.blend to TRUE ZERO-BOIL Native 4K60 with tileable NB3 facade textures.

Replaces procedural flat square-window shaders with triplanar/box-projected hand-inked
NB3 Stenstan textures (€0, extracted from approved plates), replaces low-poly green
ico-sphere trees with bare forked multi-branch winter silhouettes, adds wet granite
puddle reflections + storm sky gradient + Mist-pass atmospheric depth (NO World
VolumeScatter!), and renders native 3840×2160 @ 60 fps in Blender 5.3.1 EEVEE.

Usage:
    # 1. Build upgraded .blend + 2-frame 4K benchmark
    blender --background <in.blend> --python build_native_4k60.py -- --mode bench

    # 2. Full 4K60 render + H.264 encode + hero midframe PNG
    blender --background <in.blend> --python build_native_4k60.py -- --mode render --frames 240 --samples 8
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

ROOT = Path("/run/media/simon/Dunderdisken/Programmering/Anime")
TEX_DIR = ROOT / "shared/textures/stenstan_nb3"
OUT_DIR = ROOT / "experiments/pipelines/native_4k60_stora_torget"


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["bench", "render"], default="bench")
    ap.add_argument("--frames", type=int, default=240)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--res-x", type=int, default=3840)
    ap.add_argument("--res-y", type=int, default=2160)
    ap.add_argument("--samples", type=int, default=8)
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    return ap.parse_args(argv)


def load_image(fname: str) -> bpy.types.Image:
    path = str(TEX_DIR / fname)
    for im in bpy.data.images:
        if im.filepath == path:
            return im
    im = bpy.data.images.load(path, check_existing=True)
    im.pack()
    return im


def build_triplanar_facade_mat(
    mat: bpy.types.Material,
    img_name: str,
    scale_x: float = 0.088,
    scale_z: float = 0.115,
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
    emit_strength: float = 2.4,
    emit_cool: bool = False,
    roughness_wall: float = 0.68,
    bump_strength: float = 0.22,
) -> None:
    """Replace a material's node tree with zero-UV triplanar box-projected NB3 image texture.

    Selects Object Y when |Normal.X| > |Normal.Y| else Object X as horizontal U, and Object Z
    as vertical V, so EVERY north/south/east/west extruded OSM facade displays crisp horizontal
    arched Stenstan windows with zero UV unwrapping cost and zero AI boil.
    """
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep_p = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geom.outputs["Position"], sep_p.inputs["Vector"])

    sep_n = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geom.outputs["Normal"], sep_n.inputs["Vector"])

    abs_nx = nt.nodes.new("ShaderNodeMath")
    abs_nx.operation = "ABSOLUTE"
    nt.links.new(sep_n.outputs["X"], abs_nx.inputs[0])

    abs_ny = nt.nodes.new("ShaderNodeMath")
    abs_ny.operation = "ABSOLUTE"
    nt.links.new(sep_n.outputs["Y"], abs_ny.inputs[0])

    use_y = nt.nodes.new("ShaderNodeMath")
    use_y.operation = "GREATER_THAN"
    nt.links.new(abs_nx.outputs["Value"], use_y.inputs[0])
    nt.links.new(abs_ny.outputs["Value"], use_y.inputs[1])

    # Choose horizontal axis: Y for X-facing walls, X for Y-facing walls
    mix_u = nt.nodes.new("ShaderNodeMix")
    mix_u.data_type = "FLOAT"
    nt.links.new(use_y.outputs["Value"], mix_u.inputs["Factor"])
    nt.links.new(sep_p.outputs["X"], mix_u.inputs["A"])
    nt.links.new(sep_p.outputs["Y"], mix_u.inputs["B"])

    mul_u = nt.nodes.new("ShaderNodeMath")
    mul_u.operation = "MULTIPLY"
    mul_u.inputs[1].default_value = scale_x
    nt.links.new(mix_u.outputs["Result"], mul_u.inputs[0])

    mul_v = nt.nodes.new("ShaderNodeMath")
    mul_v.operation = "MULTIPLY"
    mul_v.inputs[1].default_value = scale_z
    nt.links.new(sep_p.outputs["Z"], mul_v.inputs[0])

    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(mul_u.outputs["Value"], comb.inputs["X"])
    nt.links.new(mul_v.outputs["Value"], comb.inputs["Y"])

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = load_image(img_name)
    tex.extension = "REPEAT"
    tex.interpolation = "Linear"
    nt.links.new(comb.outputs["Vector"], tex.inputs["Vector"])

    # Subtle per-palette tint while preserving crisp hand-inked NB3 linework
    tint_mix = nt.nodes.new("ShaderNodeMix")
    tint_mix.data_type = "RGBA"
    tint_mix.blend_type = "MULTIPLY"
    tint_mix.inputs["Factor"].default_value = 1.0
    tint_mix.inputs["B"].default_value = (*tint, 1.0)
    nt.links.new(tex.outputs["Color"], tint_mix.inputs["A"])
    nt.links.new(tint_mix.outputs["Result"], bsdf.inputs["Base Color"])

    # Extract lit-window emission mask directly from the painted NB3 image!
    # Warm windows: high R relative to B; cool megatower windows: bright luminance.
    sep_c = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex.outputs["Color"], sep_c.inputs["Color"])
    if emit_cool:
        ramp_em = nt.nodes.new("ShaderNodeMapRange")
        ramp_em.inputs["From Min"].default_value = 0.14
        ramp_em.inputs["From Max"].default_value = 0.42
        nt.links.new(sep_c.outputs["Blue"], ramp_em.inputs["Value"])
        em_mask = ramp_em.outputs["Result"]
        bsdf.inputs["Emission Color"].default_value = (0.48, 0.85, 0.98, 1.0)
        wall_r = 0.28
    else:
        sub_rb = nt.nodes.new("ShaderNodeMath")
        sub_rb.operation = "SUBTRACT"
        nt.links.new(sep_c.outputs["Red"], sub_rb.inputs[0])
        nt.links.new(sep_c.outputs["Blue"], sub_rb.inputs[1])

        ramp_w = nt.nodes.new("ShaderNodeMapRange")
        ramp_w.inputs["From Min"].default_value = 0.18
        ramp_w.inputs["From Max"].default_value = 0.42
        nt.links.new(sub_rb.outputs["Value"], ramp_w.inputs["Value"])

        ramp_l = nt.nodes.new("ShaderNodeMapRange")
        ramp_l.inputs["From Min"].default_value = 0.32
        ramp_l.inputs["From Max"].default_value = 0.72
        nt.links.new(sep_c.outputs["Red"], ramp_l.inputs["Value"])

        mul_em = nt.nodes.new("ShaderNodeMath")
        mul_em.operation = "MULTIPLY"
        nt.links.new(ramp_w.outputs["Result"], mul_em.inputs[0])
        nt.links.new(ramp_l.outputs["Result"], mul_em.inputs[1])
        em_mask = mul_em.outputs["Value"]
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.76, 0.40, 1.0)
        wall_r = roughness_wall

    em_mul = nt.nodes.new("ShaderNodeMath")
    em_mul.operation = "MULTIPLY"
    em_mul.inputs[1].default_value = emit_strength
    nt.links.new(em_mask, em_mul.inputs[0])
    nt.links.new(em_mul.outputs["Value"], bsdf.inputs["Emission Strength"])

    # Glossy window panes, damp stone walls
    r_map = nt.nodes.new("ShaderNodeMapRange")
    r_map.inputs["From Min"].default_value = 0.0
    r_map.inputs["From Max"].default_value = 1.0
    r_map.inputs["To Min"].default_value = wall_r
    r_map.inputs["To Max"].default_value = 0.12
    nt.links.new(em_mask, r_map.inputs["Value"])
    nt.links.new(r_map.outputs["Result"], bsdf.inputs["Roughness"])

    # Subtle bump relief from texture luminance (inked stone joints & arched recesses)
    bw = nt.nodes.new("ShaderNodeRGBToBW")
    nt.links.new(tex.outputs["Color"], bw.inputs["Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_strength
    bump.inputs["Distance"].default_value = 0.04
    nt.links.new(bw.outputs["Val"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def upgrade_roof_mat(mat: bpy.types.Material) -> None:
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.34
    bsdf.inputs["Coat Weight"].default_value = 0.45
    bsdf.inputs["Coat Roughness"].default_value = 0.12
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.14, 0.14, 0.14)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = load_image("roof_slate_dark.png")
    tex.extension = "REPEAT"
    nt.links.new(mp.outputs["Vector"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    bw = nt.nodes.new("ShaderNodeRGBToBW")
    nt.links.new(tex.outputs["Color"], bw.inputs["Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    nt.links.new(bw.outputs["Val"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def upgrade_wet_plaza_mat(mat: bpy.types.Material) -> None:
    """Real wet granite cobblestone NB3 albedo + dynamic EEVEE mirror puddle roughness."""
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Coat Weight"].default_value = 0.42
    bsdf.inputs["Coat Roughness"].default_value = 0.06
    bsdf.inputs["Specular IOR Level"].default_value = 0.58
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.095, 0.095, 0.095)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = load_image("plaza_wet_granite.png")
    tex.extension = "REPEAT"
    nt.links.new(mp.outputs["Vector"], tex.inputs["Vector"])

    # Slight wet darkening while keeping hand-inked granite slabs clearly readable
    darken = nt.nodes.new("ShaderNodeMix")
    darken.data_type = "RGBA"
    darken.blend_type = "MULTIPLY"
    darken.inputs["Factor"].default_value = 1.0
    darken.inputs["B"].default_value = (0.85, 0.87, 0.90, 1.0)
    nt.links.new(tex.outputs["Color"], darken.inputs["A"])
    nt.links.new(darken.outputs["Result"], bsdf.inputs["Base Color"])

    # Puddle mask noise: ~35% crisp mirror puddles mixed with ~65% damp granite slabs
    n_pud = nt.nodes.new("ShaderNodeTexNoise")
    n_pud.inputs["Scale"].default_value = 0.13
    n_pud.inputs["Detail"].default_value = 5.0
    n_pud.inputs["Roughness"].default_value = 0.58
    nt.links.new(tc.outputs["Object"], n_pud.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.49
    ramp.color_ramp.elements[0].color = (0.055, 0.055, 0.055, 1.0)  # wet puddle reflection
    ramp.color_ramp.elements[1].position = 0.67
    ramp.color_ramp.elements[1].color = (0.52, 0.52, 0.52, 1.0)  # damp granite slab
    nt.links.new(n_pud.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])

    # Crisp cobblestone joint relief
    bw = nt.nodes.new("ShaderNodeRGBToBW")
    nt.links.new(tex.outputs["Color"], bw.inputs["Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.34
    bump.inputs["Distance"].default_value = 0.025
    nt.links.new(bw.outputs["Val"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def upgrade_all_materials() -> None:
    mats = bpy.data.materials
    # Classic red-brick Hirschska & red Stenstan facades
    if "BrickHero" in mats:
        build_triplanar_facade_mat(mats["BrickHero"], "facade_red_brick_arched.png", scale_x=0.068, scale_z=0.090, tint=(1.05, 0.98, 0.95), emit_strength=2.8)
    if "BrickRed" in mats:
        build_triplanar_facade_mat(mats["BrickRed"], "facade_red_brick_arched.png", scale_x=0.076, scale_z=0.098, tint=(0.90, 0.85, 0.83), emit_strength=2.1)

    # Ochre / cream / warm stone Stenstan facades
    if "StoneOchre" in mats:
        build_triplanar_facade_mat(mats["StoneOchre"], "facade_ochre_stone_arched.png", scale_x=0.076, scale_z=0.098, tint=(1.02, 0.96, 0.86), emit_strength=2.3)
    if "CreamHero" in mats:
        build_triplanar_facade_mat(mats["CreamHero"], "facade_ochre_stone_arched.png", scale_x=0.072, scale_z=0.096, tint=(1.10, 1.07, 1.00), emit_strength=2.6)
    if "PlasterCream" in mats:
        build_triplanar_facade_mat(mats["PlasterCream"], "facade_ochre_stone_arched.png", scale_x=0.078, scale_z=0.102, tint=(1.00, 0.98, 0.94), emit_strength=1.9)
    if "StoneWarm" in mats:
        build_triplanar_facade_mat(mats["StoneWarm"], "facade_ochre_stone_arched.png", scale_x=0.078, scale_z=0.102, tint=(0.86, 0.81, 0.76), emit_strength=1.9)
    if "StoneSlate" in mats:
        build_triplanar_facade_mat(mats["StoneSlate"], "facade_ochre_stone_arched.png", scale_x=0.078, scale_z=0.102, tint=(0.68, 0.74, 0.82), emit_strength=2.0)

    # Brutalist dark glass megatowers (now world-space Position mapped = true scale!)
    if "MegaTower" in mats:
        build_triplanar_facade_mat(mats["MegaTower"], "megatower_glass_dark.png", scale_x=0.022, scale_z=0.018, tint=(0.82, 0.92, 1.06), emit_strength=1.35, emit_cool=True, bump_strength=0.10)

    # Balance hero emissives so globes/clock/kiosk glow warm amber without blowing out white
    for mname, col, strength in (
        ("LampGlow", (1.0, 0.74, 0.38), 5.0),
        ("ClockGlow", (1.0, 0.80, 0.42), 3.6),
        ("AmberNeon", (1.0, 0.56, 0.16), 4.2),
        ("CyanNeon", (0.20, 0.86, 1.0), 4.8),
    ):
        m = mats.get(mname)
        if m and m.use_nodes:
            bsdf = m.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (*col, 1.0)
                bsdf.inputs["Emission Color"].default_value = (*col, 1.0)
                bsdf.inputs["Emission Strength"].default_value = strength

    # Dark mansard slate roofs
    if "RoofSlate" in mats:
        upgrade_roof_mat(mats["RoofSlate"])

    # Wet granite cobblestone plaza
    if "WetPlaza" in mats:
        upgrade_wet_plaza_mat(mats["WetPlaza"])


def add_branch_segment(
    bm: bmesh.types.BMesh,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    sides: int = 5,
) -> None:
    d = p1 - p0
    length = d.length
    if length < 1e-4:
        return
    z_axis = d.normalized()
    ref = Vector((1.0, 0.0, 0.0)) if abs(z_axis.x) < 0.8 else Vector((0.0, 1.0, 0.0))
    x_axis = z_axis.cross(ref).normalized()
    y_axis = z_axis.cross(x_axis).normalized()
    ring0 = []
    ring1 = []
    for i in range(sides):
        ang = 2.0 * math.pi * i / sides
        offset = x_axis * math.cos(ang) + y_axis * math.sin(ang)
        ring0.append(bm.verts.new(p0 + offset * r0))
        ring1.append(bm.verts.new(p1 + offset * r1))
    for i in range(sides):
        j = (i + 1) % sides
        bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))


def replace_trees_with_bare_branches() -> int:
    """Replace low-poly green ico-sphere crowns with crisp bare forked winter silhouettes."""
    positions: list[tuple[float, float]] = []
    to_remove = []
    for obj in list(bpy.data.objects):
        if obj.name.startswith("TreeTrunk_"):
            positions.append((float(obj.location.x), float(obj.location.y)))
            to_remove.append(obj)
        elif obj.name.startswith("TreeCrown_"):
            to_remove.append(obj)
    for obj in to_remove:
        bpy.data.objects.remove(obj, do_unlink=True)

    bark_mat = bpy.data.materials.get("TreeBark")
    if bark_mat is not None and bark_mat.use_nodes:
        bsdf = bark_mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = (0.055, 0.048, 0.044, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.88

    col = bpy.data.collections.get("City_OSM") or bpy.context.scene.collection
    mesh = bpy.data.meshes.new("BareWinterTrees_Mesh")
    bm = bmesh.new()

    for idx, (tx, ty) in enumerate(positions):
        rng = random.Random(1000 + idx)
        base = Vector((tx, ty, 0.0))
        trunk_h = rng.uniform(3.2, 4.1)
        lean = Vector((rng.uniform(-0.18, 0.18), rng.uniform(-0.18, 0.18), 0.0))
        fork = base + Vector((0.0, 0.0, trunk_h)) + lean
        add_branch_segment(bm, base, fork, rng.uniform(0.20, 0.25), 0.13, sides=6)

        n_limbs = rng.randint(4, 5)
        for li in range(n_limbs):
            az = (2.0 * math.pi * li / n_limbs) + rng.uniform(-0.35, 0.35)
            spread = rng.uniform(1.15, 1.85)
            rise = rng.uniform(1.9, 2.9)
            p1 = fork + Vector((math.cos(az) * spread, math.sin(az) * spread, rise))
            add_branch_segment(bm, fork, p1, 0.095, 0.042, sides=5)

            # Secondary forked twigs for authentic winter anime silhouette
            for ti in range(rng.randint(2, 3)):
                t_az = az + rng.uniform(-0.85, 0.85)
                t_sp = rng.uniform(0.65, 1.25)
                t_rise = rng.uniform(1.0, 1.9)
                start = fork.lerp(p1, rng.uniform(0.55, 1.0))
                p2 = start + Vector((math.cos(t_az) * t_sp, math.sin(t_az) * t_sp, t_rise))
                add_branch_segment(bm, start, p2, 0.036, 0.012, sides=4)

    bm.to_mesh(mesh)
    bm.free()
    trees_obj = bpy.data.objects.new("BareWinterTrees", mesh)
    if bark_mat is not None:
        trees_obj.data.materials.append(bark_mat)
    col.objects.link(trees_obj)
    return len(positions)


def setup_atmosphere_and_compositor(scene: bpy.types.Scene) -> None:
    """Subtle slate-blue storm sky gradient + Mist-pass depth haze (NO World VolumeScatter!)."""
    world = scene.world or bpy.data.worlds.new("StormWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.25
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.14, 0.21, 0.29, 1.0)  # moody storm horizon
    ramp.color_ramp.elements[1].position = 0.42
    ramp.color_ramp.elements[1].color = (0.045, 0.072, 0.118, 1.0)  # deep nocturnal zenith
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])

    # Enable Mist pass for dramatic megatower atmospheric silhouettes
    vl = scene.view_layers[0]
    vl.use_pass_mist = True
    world.mist_settings.use_mist = True
    world.mist_settings.start = 52.0
    world.mist_settings.depth = 260.0
    world.mist_settings.falloff = "QUADRATIC"

    # Blender 5.3 compositor API (supports both 5.x compositing_node_group and legacy node_tree)
    try:
        if hasattr(scene, "compositing_node_group"):
            ng = bpy.data.node_groups.new("FogCompositor", "CompositorNodeTree")
            scene.compositing_node_group = ng
            ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            rl = ng.nodes.new("CompositorNodeRLayers")
            out_n = ng.nodes.new("NodeGroupOutput")
            mist_mul = ng.nodes.new("ShaderNodeMath")
            mist_mul.operation = "MULTIPLY"
            mist_mul.inputs[1].default_value = 0.42
            ng.links.new(rl.outputs["Mist"], mist_mul.inputs[0])

            mix = ng.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.inputs["B"].default_value = (0.09, 0.14, 0.21, 1.0)
            ng.links.new(mist_mul.outputs["Value"], mix.inputs["Factor"])
            ng.links.new(rl.outputs["Image"], mix.inputs["A"])
            ng.links.new(mix.outputs["Result"], out_n.inputs["Image"])
        else:
            scene.use_nodes = True
            cnt = scene.node_tree
            cnt.nodes.clear()
            rl = cnt.nodes.new("CompositorNodeRLayers")
            comp = cnt.nodes.new("CompositorNodeComposite")
            mist_mul = cnt.nodes.new("CompositorNodeMath")
            mist_mul.operation = "MULTIPLY"
            mist_mul.inputs[1].default_value = 0.42
            cnt.links.new(rl.outputs["Mist"], mist_mul.inputs[0])
            mix = cnt.nodes.new("CompositorNodeMixRGB")
            mix.blend_type = "MIX"
            mix.inputs[2].default_value = (0.09, 0.14, 0.21, 1.0)
            cnt.links.new(mist_mul.outputs[0], mix.inputs[0])
            cnt.links.new(rl.outputs["Image"], mix.inputs[1])
            cnt.links.new(mix.outputs[0], comp.inputs["Image"])
        print("[comp] Mist atmospheric fog compositor attached")
    except Exception as exc:
        print(f"[comp] Warning: skipped compositor mist ({exc})")


def retime_animation_to_frames(scene: bpy.types.Scene, frames: int, fps: int) -> None:
    """Scale existing 1..120 keyframes smoothly to 1..frames for silky 60 fps dolly-pan."""
    old_end = float(max(2, scene.frame_end))
    scale = (frames - 1) / (old_end - 1)
    seen = set()
    for obj in bpy.data.objects:
        ad = obj.animation_data
        if not ad or not ad.action:
            continue
        act = ad.action
        if act.name in seen:
            continue
        seen.add(act.name)
        fcurves = []
        if hasattr(act, "fcurves") and len(act.fcurves) > 0:
            fcurves = list(act.fcurves)
        elif hasattr(act, "layers"):
            for layer in act.layers:
                for strip in layer.strips:
                    for cb in getattr(strip, "channelbags", []):
                        fcurves.extend(cb.fcurves)
        for fc in fcurves:
            for kp in fc.keyframe_points:
                kp.co.x = 1.0 + (kp.co.x - 1.0) * scale
                kp.handle_left.x = 1.0 + (kp.handle_left.x - 1.0) * scale
                kp.handle_right.x = 1.0 + (kp.handle_right.x - 1.0) * scale
                kp.interpolation = "LINEAR" if obj.name in ("Monorail_Train", "Rain_Root") else "BEZIER"
            fc.update()

    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = frames


def query_vram() -> str:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader"],
            text=True,
        ).strip()
        return out
    except Exception:
        return "unknown"


def main() -> None:
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    scene = bpy.context.scene
    t0 = time.perf_counter()

    upgrade_all_materials()
    n_trees = replace_trees_with_bare_branches()
    setup_atmosphere_and_compositor(scene)
    retime_animation_to_frames(scene, args.frames, args.fps)

    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = args.res_x
    scene.render.resolution_y = args.res_y
    scene.render.resolution_percentage = 100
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
    scene.view_settings.exposure = 0.28

    # Save upgraded zero-boil .blend file
    blend_path = out_dir / "stora_torget_native_4k60.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    build_s = time.perf_counter() - t0
    print(f"[upgrade] Built native 4K60 scene ({n_trees} bare winter trees, triplanar NB3 facades) in {build_s:.2f}s")
    print(f"[save] {blend_path}")

    if args.mode == "bench":
        # Benchmark 2 frames at native 4K to measure exact s/frame & VRAM
        scene.render.image_settings.file_format = "PNG"
        bench_times = []
        for fi in (1, args.frames // 2):
            scene.frame_set(fi)
            out_png = out_dir / f"bench_frame_{fi:03d}.png"
            scene.render.filepath = str(out_png)
            tb = time.perf_counter()
            bpy.ops.render.render(write_still=True)
            dt = time.perf_counter() - tb
            bench_times.append(dt)
            print(f"[bench] frame {fi:03d} ({args.res_x}x{args.res_y}, {args.samples} spp): {dt:.3f}s | VRAM: {query_vram()}")
        avg = sum(bench_times) / len(bench_times)
        est_240 = avg * 240
        print(f"[bench] avg={avg:.3f} s/frame | est 240f={est_240:.1f}s ({est_240/60:.2f} min) | est 180f={avg*180:.1f}s ({avg*180/60:.2f} min)")
        stats = {
            "mode": "bench",
            "res": f"{args.res_x}x{args.res_y}",
            "samples": args.samples,
            "bench_s": [round(x, 3) for x in bench_times],
            "avg_s_per_frame": round(avg, 3),
            "est_240f_s": round(est_240, 1),
            "vram": query_vram(),
        }
        (out_dir / "bench_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
        return

    # Full native 4K60 render
    t_r = time.perf_counter()
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(frames_dir / "frame_####.png")
    bpy.ops.render.render(animation=True)
    render_s = time.perf_counter() - t_r
    print(f"[render] {args.frames} frames @ {args.res_x}x{args.res_y} in {render_s:.2f}s ({render_s / args.frames:.3f} s/frame) | VRAM: {query_vram()}")

    # Copy midframe PNG
    mid_idx = args.frames // 2
    mid_src = frames_dir / f"frame_{mid_idx:04d}.png"
    mid_dst = out_dir / "frame_120_4k.png"
    if mid_src.exists():
        mid_dst.write_bytes(mid_src.read_bytes())
        print(f"[midframe] {mid_dst}")

    # Encode crisp H.264 4K60 MP4 (crf 16, +faststart)
    mp4_path = out_dir / "stora_torget_native_4k60.mp4"
    cmd = [
        "ffmpeg", "-y", "-framerate", str(args.fps),
        "-i", str(frames_dir / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
        "-preset", "medium", "-movflags", "+faststart", str(mp4_path),
    ]
    subprocess.run(cmd, check=True)
    print(f"[ffmpeg] Wrote {mp4_path}")

    stats = {
        "mode": "render",
        "frames": args.frames,
        "fps": args.fps,
        "res": f"{args.res_x}x{args.res_y}",
        "samples": args.samples,
        "bare_trees": n_trees,
        "build_s": round(build_s, 2),
        "render_s": round(render_s, 2),
        "sec_per_frame": round(render_s / args.frames, 3),
        "vram": query_vram(),
        "mp4_mb": round(mp4_path.stat().st_size / (1024 * 1024), 2),
    }
    (out_dir / "render_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
