"""Realistic branching deciduous trees, civic floral planters, and heritage benches
for Stora Torget v3.

All geometry uses pure O(1) bmesh (bm.verts.new / bm.faces.new) and heavy instancing:
  - 4 shared tree archetype mesh data-blocks instanced across all 136 OSM tree positions
  - 2 shared civic granite planter + 3D floral mesh data-blocks instanced across 10 positions
  - 1 shared heritage cast-iron & teak bench mesh data-block instanced across 4 positions

Blender 5.3.1 safe:
  - Uses ShaderNodeMix (data_type='RGBA'), never legacy MixRGB.
  - No bmesh.ops.create_cube in loops; no recalc_face_normals.
"""

from __future__ import annotations

import math
import random
from typing import Any, Sequence

import bmesh
import bpy
from mathutils import Matrix, Vector

from .common import link_obj, uv_to_xy, xy_to_uv


# ---------------------------------------------------------------------------
# Shader helpers (local to this module — does not mutate common.py)
# ---------------------------------------------------------------------------

def _reset_material(name: str) -> tuple[bpy.types.Material, bpy.types.NodeTree, bpy.types.Node]:
    """Get or create a material and reset its node tree to a fresh Principled BSDF."""
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (250, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m, nt, bsdf


def _set_input(node: bpy.types.Node, name: str, value: Any) -> None:
    if name in node.inputs:
        node.inputs[name].default_value = value


def _make_bark_mat(
    name: str,
    col_dark: tuple[float, float, float],
    col_light: tuple[float, float, float],
    storm_mode: bool = False,
) -> bpy.types.Material:
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (4.5, 4.5, 0.9)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 6.5
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.65
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 3.8
    wave.inputs["Distortion"].default_value = 6.0
    wave.inputs["Detail"].default_value = 4.0
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

    mix_fac = nt.nodes.new("ShaderNodeMath")
    mix_fac.operation = "MULTIPLY_ADD"
    mix_fac.inputs[1].default_value = 0.55
    nt.links.new(noise.outputs["Fac"], mix_fac.inputs[0])
    nt.links.new(wave.outputs["Fac"], mix_fac.inputs[2])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (*col_dark, 1.0)
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (*col_light, 1.0)
    nt.links.new(mix_fac.outputs["Value"], ramp.inputs["Fac"])

    if storm_mode:
        # Wet bark darkens slightly and picks up rain sheen
        darken = nt.nodes.new("ShaderNodeMix")
        darken.data_type = "RGBA"
        darken.blend_type = "MULTIPLY"
        darken.inputs["Factor"].default_value = 0.35
        darken.inputs["B"].default_value = (0.48, 0.50, 0.54, 1.0)
        nt.links.new(ramp.outputs["Color"], darken.inputs["A"])
        nt.links.new(darken.outputs["Result"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.58)
        _set_input(bsdf, "Coat Weight", 0.32)
        _set_input(bsdf, "Coat Roughness", 0.14)
    else:
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.86)

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.42
    bump.inputs["Distance"].default_value = 0.03
    nt.links.new(mix_fac.outputs["Value"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_birch_bark_mat(name: str, storm_mode: bool = False) -> bpy.types.Material:
    """Silver-white birch bark with dark horizontal lenticel bands and base fissures."""
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")

    # Stretched horizontal lenticels along Z
    mp_lent = nt.nodes.new("ShaderNodeMapping")
    mp_lent.inputs["Scale"].default_value = (1.1, 1.1, 16.0)
    nt.links.new(tc.outputs["Object"], mp_lent.inputs["Vector"])

    n_lent = nt.nodes.new("ShaderNodeTexNoise")
    n_lent.inputs["Scale"].default_value = 5.5
    n_lent.inputs["Detail"].default_value = 7.0
    n_lent.inputs["Roughness"].default_value = 0.62
    nt.links.new(mp_lent.outputs["Vector"], n_lent.inputs["Vector"])

    ramp_lent = nt.nodes.new("ShaderNodeValToRGB")
    ramp_lent.color_ramp.elements[0].position = 0.38
    ramp_lent.color_ramp.elements[0].color = (0.07, 0.06, 0.055, 1.0)
    e_mid = ramp_lent.color_ramp.elements.new(0.46)
    e_mid.color = (0.42, 0.39, 0.35, 1.0)
    ramp_lent.color_ramp.elements[2].position = 0.54
    ramp_lent.color_ramp.elements[2].color = (0.80, 0.78, 0.74, 1.0)
    nt.links.new(n_lent.outputs["Fac"], ramp_lent.inputs["Fac"])

    # Dark furrowed knots near the lower trunk (z < ~1.5 m)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    mr_base = nt.nodes.new("ShaderNodeMapRange")
    mr_base.inputs["From Min"].default_value = 0.2
    mr_base.inputs["From Max"].default_value = 1.65
    mr_base.inputs["To Min"].default_value = 0.72
    mr_base.inputs["To Max"].default_value = 0.0
    mr_base.clamp = True
    nt.links.new(sep.outputs["Z"], mr_base.inputs["Value"])

    mix_base = nt.nodes.new("ShaderNodeMix")
    mix_base.data_type = "RGBA"
    mix_base.inputs["B"].default_value = (0.10, 0.09, 0.08, 1.0)
    nt.links.new(mr_base.outputs["Result"], mix_base.inputs["Factor"])
    nt.links.new(ramp_lent.outputs["Color"], mix_base.inputs["A"])

    if storm_mode:
        darken = nt.nodes.new("ShaderNodeMix")
        darken.data_type = "RGBA"
        darken.blend_type = "MULTIPLY"
        darken.inputs["Factor"].default_value = 0.28
        darken.inputs["B"].default_value = (0.62, 0.65, 0.70, 1.0)
        nt.links.new(mix_base.outputs["Result"], darken.inputs["A"])
        nt.links.new(darken.outputs["Result"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.50)
        _set_input(bsdf, "Coat Weight", 0.36)
        _set_input(bsdf, "Coat Roughness", 0.12)
    else:
        nt.links.new(mix_base.outputs["Result"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.72)

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.32
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(n_lent.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_leaf_mat(
    name: str,
    col_a: tuple[float, float, float],
    col_b: tuple[float, float, float],
    sss_weight: float = 0.38,
    storm_mode: bool = False,
) -> bpy.types.Material:
    """Botanical deciduous leaf shader with per-instance color variation, SSS translucency,
    and wet-rain specular sheen in storm_mode."""
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    oi = nt.nodes.new("ShaderNodeObjectInfo")

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    # Combine spatial noise with per-instance Random for rich tree-to-tree variation
    comb = nt.nodes.new("ShaderNodeMath")
    comb.operation = "MULTIPLY_ADD"
    comb.inputs[1].default_value = 0.55
    nt.links.new(noise.outputs["Fac"], comb.inputs[0])
    mul_r = nt.nodes.new("ShaderNodeMath")
    mul_r.operation = "MULTIPLY"
    mul_r.inputs[1].default_value = 0.45
    nt.links.new(oi.outputs["Random"], mul_r.inputs[0])
    nt.links.new(mul_r.outputs["Value"], comb.inputs[2])

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.inputs["A"].default_value = (*col_a, 1.0)
    mix_col.inputs["B"].default_value = (*col_b, 1.0)
    nt.links.new(comb.outputs["Value"], mix_col.inputs["Factor"])

    if storm_mode:
        darken = nt.nodes.new("ShaderNodeMix")
        darken.data_type = "RGBA"
        darken.blend_type = "MULTIPLY"
        darken.inputs["Factor"].default_value = 0.28
        darken.inputs["B"].default_value = (0.58, 0.65, 0.68, 1.0)
        nt.links.new(mix_col.outputs["Result"], darken.inputs["A"])
        nt.links.new(darken.outputs["Result"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.24)
        _set_input(bsdf, "Specular IOR Level", 0.62)
        _set_input(bsdf, "Coat Weight", 0.58)
        _set_input(bsdf, "Coat Roughness", 0.08)
    else:
        nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.48)
        _set_input(bsdf, "Specular IOR Level", 0.48)
        _set_input(bsdf, "Coat Weight", 0.14)
        _set_input(bsdf, "Coat Roughness", 0.22)

    _set_input(bsdf, "Subsurface Weight", sss_weight)
    _set_input(bsdf, "Subsurface Scale", 0.05)

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.015
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_granite_planter_mat(name: str, storm_mode: bool = False) -> bpy.types.Material:
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")

    n_macro = nt.nodes.new("ShaderNodeTexNoise")
    n_macro.inputs["Scale"].default_value = 4.5
    n_macro.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], n_macro.inputs["Vector"])

    n_speck = nt.nodes.new("ShaderNodeTexNoise")
    n_speck.inputs["Scale"].default_value = 42.0
    n_speck.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], n_speck.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (0.36, 0.35, 0.33, 1.0)
    mix.inputs["B"].default_value = (0.58, 0.56, 0.52, 1.0)
    nt.links.new(n_speck.outputs["Fac"], mix.inputs["Factor"])

    mix_m = nt.nodes.new("ShaderNodeMix")
    mix_m.data_type = "RGBA"
    mix_m.blend_type = "MULTIPLY"
    mix_m.inputs["Factor"].default_value = 0.28
    nt.links.new(mix.outputs["Result"], mix_m.inputs["A"])
    nt.links.new(n_macro.outputs["Color"], mix_m.inputs["B"])

    if storm_mode:
        wet = nt.nodes.new("ShaderNodeMix")
        wet.data_type = "RGBA"
        wet.blend_type = "MULTIPLY"
        wet.inputs["Factor"].default_value = 0.42
        wet.inputs["B"].default_value = (0.48, 0.50, 0.53, 1.0)
        nt.links.new(mix_m.outputs["Result"], wet.inputs["A"])
        nt.links.new(wet.outputs["Result"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.24)
        _set_input(bsdf, "Coat Weight", 0.72)
        _set_input(bsdf, "Coat Roughness", 0.06)
    else:
        nt.links.new(mix_m.outputs["Result"], bsdf.inputs["Base Color"])
        _set_input(bsdf, "Roughness", 0.52)
        _set_input(bsdf, "Coat Weight", 0.12)
        _set_input(bsdf, "Coat Roughness", 0.20)

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.26
    bump.inputs["Distance"].default_value = 0.015
    nt.links.new(n_speck.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_soil_mat(name: str, storm_mode: bool = False) -> bpy.types.Material:
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 26.0
    n.inputs["Detail"].default_value = 9.0
    n.inputs["Roughness"].default_value = 0.75
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    if storm_mode:
        mix.inputs["A"].default_value = (0.032, 0.022, 0.014, 1.0)
        mix.inputs["B"].default_value = (0.075, 0.052, 0.034, 1.0)
        _set_input(bsdf, "Roughness", 0.30)
        _set_input(bsdf, "Coat Weight", 0.55)
        _set_input(bsdf, "Coat Roughness", 0.10)
    else:
        mix.inputs["A"].default_value = (0.08, 0.055, 0.035, 1.0)
        mix.inputs["B"].default_value = (0.16, 0.11, 0.065, 1.0)
        _set_input(bsdf, "Roughness", 0.90)
    nt.links.new(n.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.48
    bump.inputs["Distance"].default_value = 0.025
    nt.links.new(n.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_petal_mat(
    name: str,
    col_a: tuple[float, float, float],
    col_b: tuple[float, float, float],
    storm_mode: bool = False,
) -> bpy.types.Material:
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 8.0
    n.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (*col_a, 1.0)
    mix.inputs["B"].default_value = (*col_b, 1.0)
    nt.links.new(n.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    _set_input(bsdf, "Roughness", 0.24 if storm_mode else 0.46)
    _set_input(bsdf, "Subsurface Weight", 0.42)
    _set_input(bsdf, "Subsurface Scale", 0.03)
    if storm_mode:
        _set_input(bsdf, "Coat Weight", 0.48)
        _set_input(bsdf, "Coat Roughness", 0.09)
    return m


def _make_bench_iron_mat(name: str, storm_mode: bool = False) -> bpy.types.Material:
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 18.0
    n.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (0.04, 0.045, 0.05, 1.0)
    mix.inputs["B"].default_value = (0.09, 0.095, 0.105, 1.0)
    nt.links.new(n.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    _set_input(bsdf, "Metallic", 0.88)
    if storm_mode:
        _set_input(bsdf, "Roughness", 0.18)
        _set_input(bsdf, "Coat Weight", 0.72)
        _set_input(bsdf, "Coat Roughness", 0.05)
    else:
        _set_input(bsdf, "Roughness", 0.36)
    return m


def _make_bench_teak_mat(name: str, storm_mode: bool = False) -> bpy.types.Material:
    m, nt, bsdf = _reset_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.8, 9.0, 9.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Y"
    wave.inputs["Scale"].default_value = 4.2
    wave.inputs["Distortion"].default_value = 3.5
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    if storm_mode:
        mix.inputs["A"].default_value = (0.14, 0.075, 0.032, 1.0)
        mix.inputs["B"].default_value = (0.28, 0.145, 0.062, 1.0)
        _set_input(bsdf, "Roughness", 0.17)
        _set_input(bsdf, "Coat Weight", 0.80)
        _set_input(bsdf, "Coat Roughness", 0.05)
    else:
        mix.inputs["A"].default_value = (0.22, 0.12, 0.052, 1.0)
        mix.inputs["B"].default_value = (0.40, 0.225, 0.105, 1.0)
        _set_input(bsdf, "Roughness", 0.44)
        _set_input(bsdf, "Coat Weight", 0.22)
        _set_input(bsdf, "Coat Roughness", 0.16)
    nt.links.new(wave.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.01
    nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _build_local_materials(storm_mode: bool) -> dict[str, bpy.types.Material]:
    return {
        "bark_dark": _make_bark_mat("Mat_Bark_DarkFurrow", (0.09, 0.065, 0.045), (0.24, 0.18, 0.125), storm_mode),
        "bark_birch": _make_birch_bark_mat("Mat_Bark_Birch", storm_mode),
        "leaf_linden": _make_leaf_mat("Mat_Leaf_Linden", (0.075, 0.23, 0.055), (0.18, 0.37, 0.095), 0.40, storm_mode),
        "leaf_birch": _make_leaf_mat("Mat_Leaf_Birch", (0.15, 0.33, 0.065), (0.29, 0.47, 0.115), 0.46, storm_mode),
        "leaf_maple": _make_leaf_mat("Mat_Leaf_Maple", (0.085, 0.20, 0.05), (0.19, 0.30, 0.08), 0.34, storm_mode),
        "leaf_elm": _make_leaf_mat("Mat_Leaf_Elm", (0.06, 0.19, 0.045), (0.145, 0.31, 0.075), 0.36, storm_mode),
        "planter_granite": _make_granite_planter_mat("Mat_Planter_Granite", storm_mode),
        "planter_soil": _make_soil_mat("Mat_Planter_Soil", storm_mode),
        "flora_grass": _make_leaf_mat("Mat_Flora_Grass", (0.10, 0.27, 0.06), (0.22, 0.42, 0.10), 0.40, storm_mode),
        "flora_ivy": _make_leaf_mat("Mat_Flora_Ivy", (0.05, 0.18, 0.04), (0.11, 0.28, 0.07), 0.30, storm_mode),
        "flower_geranium": _make_petal_mat("Mat_Flower_Geranium", (0.72, 0.09, 0.09), (0.92, 0.22, 0.14), storm_mode),
        "flower_marigold": _make_petal_mat("Mat_Flower_Marigold", (0.90, 0.48, 0.04), (0.99, 0.74, 0.10), storm_mode),
        "flower_lobelia": _make_petal_mat("Mat_Flower_Lobelia", (0.07, 0.19, 0.74), (0.16, 0.37, 0.92), storm_mode),
        "flower_lavender": _make_petal_mat("Mat_Flower_Lavender", (0.34, 0.18, 0.62), (0.54, 0.34, 0.80), storm_mode),
        "bench_iron": _make_bench_iron_mat("Mat_Bench_Iron", storm_mode),
        "bench_teak": _make_bench_teak_mat("Mat_Bench_Teak", storm_mode),
    }


# ---------------------------------------------------------------------------
# O(1) Geometry Primitives
# ---------------------------------------------------------------------------

def _add_branch_tube(
    bm: bmesh.types.BMesh,
    pts: Sequence[Vector],
    radii: Sequence[float],
    segs: int,
    mat_idx: int = 0,
    cap_tip: bool = True,
    cap_base: bool = False,
) -> None:
    """Emit a smooth tapered tube along a 3D polyline using parallel-transport frames."""
    n_pts = len(pts)
    if n_pts < 2 or segs < 3:
        return

    tangents: list[Vector] = []
    for i in range(n_pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n_pts - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        if t.length < 1e-6:
            t = Vector((0.0, 0.0, 1.0))
        else:
            t = t.normalized()
        tangents.append(t)

    ref = Vector((1.0, 0.0, 0.0)) if abs(tangents[0].x) < 0.85 else Vector((0.0, 1.0, 0.0))
    normal = tangents[0].cross(ref).normalized()
    binormal = tangents[0].cross(normal).normalized()

    rings: list[list[bmesh.types.BMVert]] = []
    for i in range(n_pts):
        t = tangents[i]
        if i > 0:
            normal = (normal - t * normal.dot(t))
            if normal.length < 1e-6:
                ref = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.85 else Vector((0.0, 1.0, 0.0))
                normal = t.cross(ref)
            normal.normalize()
            binormal = t.cross(normal).normalized()
        r = max(0.008, float(radii[i]))
        p = pts[i]
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            offset = (normal * math.cos(a) + binormal * math.sin(a)) * r
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)

    for i in range(n_pts - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_idx
            f.smooth = True

    if cap_base:
        fb = bm.faces.new(list(reversed(rings[0])))
        fb.material_index = mat_idx
    if cap_tip:
        ft = bm.faces.new(rings[-1])
        ft.material_index = mat_idx


def _add_leaf_card(
    bm: bmesh.types.BMesh,
    pos: Vector,
    fwd: Vector,
    up_hint: Vector,
    length: float,
    width: float,
    mat_idx: int = 1,
    fold: float = 0.08,
) -> None:
    """Emit a creased diamond leaf quad (2 crisp angled triangles sharing a midrib fold)."""
    f_dir = fwd.normalized()
    side = f_dir.cross(up_hint)
    if side.length < 1e-5:
        side = f_dir.cross(Vector((1.0, 0.0, 0.0)))
    side.normalize()
    up = side.cross(f_dir).normalized()

    p_base = pos
    p_tip = pos + f_dir * length
    mid = pos + f_dir * (length * 0.44) + up * (length * fold)
    p_left = mid - side * (width * 0.5) + up * (width * 0.14)
    p_right = mid + side * (width * 0.5) + up * (width * 0.14)

    vb = bm.verts.new(p_base)
    vt = bm.verts.new(p_tip)
    vl = bm.verts.new(p_left)
    vr = bm.verts.new(p_right)
    f1 = bm.faces.new((vb, vr, vt, vl))
    f1.material_index = mat_idx
    f1.smooth = False


def _add_leaf_sprig(
    bm: bmesh.types.BMesh,
    origin: Vector,
    direction: Vector,
    rng: random.Random,
    n_leaves: int,
    leaf_len: float,
    leaf_w: float,
    spread: float = 0.55,
    mat_idx: int = 1,
) -> None:
    """Place a layered 3D spray of angled diamond leaves around a twig tip."""
    base_dir = direction.normalized()
    for _ in range(n_leaves):
        jitter = Vector((
            rng.uniform(-spread, spread),
            rng.uniform(-spread, spread),
            rng.uniform(-spread * 0.55, spread * 0.65),
        ))
        pos = origin + jitter
        ldir = (base_dir + Vector((
            rng.uniform(-0.95, 0.95),
            rng.uniform(-0.95, 0.95),
            rng.uniform(-0.55, 0.72),
        ))).normalized()
        up_h = Vector((rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), 1.0))
        l_scale = rng.uniform(0.76, 1.28)
        _add_leaf_card(
            bm,
            pos,
            ldir,
            up_h,
            length=leaf_len * l_scale,
            width=leaf_w * l_scale,
            mat_idx=mat_idx,
            fold=rng.uniform(-0.08, 0.14),
        )


def _ortho_basis(d: Vector) -> tuple[Vector, Vector]:
    dn = d.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(dn.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    u = dn.cross(ref).normalized()
    v = dn.cross(u).normalized()
    return u, v


# ---------------------------------------------------------------------------
# Tree Archetype Builders (4 distinct Nordic deciduous silhouettes)
# ---------------------------------------------------------------------------

def _build_tree_mesh(
    name: str,
    bark_mat: bpy.types.Material,
    leaf_mat: bpy.types.Material,
    seed: int,
    trunk_h: float,
    base_r: float,
    crown_spread: float,
    n_primary: int,
    branch_start_frac: float,
    droop: float,
    leaf_len: float,
    leaf_w: float,
    leaves_per_twig: int,
    curve_amp: float = 0.22,
    double_stem: bool = False,
) -> bpy.types.Mesh:
    """Build one complete organic branching deciduous tree mesh in O(1)."""
    existing = bpy.data.meshes.get(name)
    if existing is not None:
        return existing

    rng = random.Random(seed)
    bm = bmesh.new()

    def grow_main_stem(origin_xy: tuple[float, float], r0: float, height: float, lean_ang: float, lean_mag: float) -> list[Vector]:
        pts: list[Vector] = []
        rads: list[float] = []
        steps = 8
        for i in range(steps):
            t = i / (steps - 1)
            z = -0.10 + (height + 0.10) * t
            bend = math.sin(t * math.pi * 0.9) * curve_amp + t * lean_mag
            x = origin_xy[0] + math.cos(lean_ang) * bend + rng.uniform(-0.04, 0.04) * t
            y = origin_xy[1] + math.sin(lean_ang) * bend + rng.uniform(-0.04, 0.04) * t
            # Pronounced root flare at the bottom two rings
            flare = 1.48 if i == 0 else (1.18 if i == 1 else 1.0)
            r = r0 * flare * ((1.0 - 0.68 * t) ** 0.95)
            pts.append(Vector((x, y, z)))
            rads.append(max(0.035, r))
        _add_branch_tube(bm, pts, rads, segs=8, mat_idx=0, cap_tip=True, cap_base=True)

        # Subtle surface root buttresses anchored into z=-0.08
        n_roots = 4
        for ri in range(n_roots):
            ra = ri * (2.0 * math.pi / n_roots) + rng.uniform(-0.28, 0.28)
            rp = [
                Vector((origin_xy[0] + math.cos(ra) * r0 * 0.65, origin_xy[1] + math.sin(ra) * r0 * 0.65, 0.62)),
                Vector((origin_xy[0] + math.cos(ra) * r0 * 1.15, origin_xy[1] + math.sin(ra) * r0 * 1.15, 0.22)),
                Vector((origin_xy[0] + math.cos(ra) * r0 * 1.85, origin_xy[1] + math.sin(ra) * r0 * 1.85, -0.06)),
            ]
            _add_branch_tube(bm, rp, [r0 * 0.34, r0 * 0.26, r0 * 0.14], segs=5, mat_idx=0, cap_tip=True)
        return pts

    stem_list = []
    if double_stem:
        ang0 = rng.uniform(0.0, 2.0 * math.pi)
        stem_list.append(grow_main_stem((0.0, 0.0), base_r * 0.82, trunk_h * 0.96, ang0, 0.42))
        stem_list.append(grow_main_stem((math.cos(ang0 + math.pi) * 0.18, math.sin(ang0 + math.pi) * 0.18), base_r * 0.66, trunk_h * 0.82, ang0 + math.pi, 0.58))
    else:
        stem_list.append(grow_main_stem((0.0, 0.0), base_r, trunk_h, rng.uniform(0.0, 2.0 * math.pi), 0.18))

    # Grow primary limbs, secondary branches, tertiary twigs, and layered leaf sprays
    for stem_idx, stem_pts in enumerate(stem_list):
        limbs_here = n_primary if stem_idx == 0 else max(3, n_primary // 2 + 1)
        for bi in range(limbs_here):
            frac = branch_start_frac + (1.0 - branch_start_frac) * (bi / max(1, limbs_here - 1)) * 0.88
            idx_f = min(len(stem_pts) - 1, max(1, int(frac * (len(stem_pts) - 1))))
            p0 = stem_pts[idx_f]
            yaw = bi * 2.39996 + rng.uniform(-0.28, 0.28) + stem_idx * 1.4
            elev = rng.uniform(0.38, 0.78) + 0.30 * frac
            limb_len = crown_spread * rng.uniform(0.68, 1.08) * (1.08 - 0.38 * frac)

            dir_p = Vector((
                math.cos(yaw) * math.cos(elev),
                math.sin(yaw) * math.cos(elev),
                math.sin(elev),
            )).normalized()

            p_pts = [p0]
            p_rads = [base_r * (0.44 - 0.18 * frac) * (0.86 if stem_idx > 0 else 1.0)]
            for s in range(1, 5):
                ts = s / 4.0
                sag = droop * (ts ** 2.1) * limb_len
                sway = Vector((rng.uniform(-0.18, 0.18), rng.uniform(-0.18, 0.18), rng.uniform(-0.06, 0.14))) * ts
                p_pts.append(p0 + dir_p * (limb_len * ts) + Vector((0.0, 0.0, -sag)) + sway)
                p_rads.append(max(0.022, p_rads[0] * (1.0 - 0.72 * ts)))
            _add_branch_tube(bm, p_pts, p_rads, segs=6, mat_idx=0, cap_tip=True)

            # Secondary branches branching off each primary limb
            n_sec = rng.randint(2, 3)
            u_vec, v_vec = _ortho_basis(dir_p)
            for si in range(n_sec):
                st = 0.42 + 0.46 * (si / max(1, n_sec - 1))
                sp_idx = min(len(p_pts) - 1, max(1, int(st * (len(p_pts) - 1))))
                sp0 = p_pts[sp_idx]
                s_side = 1.0 if (si % 2 == 0) else -1.0
                s_dir = (
                    dir_p * 0.65
                    + u_vec * (s_side * rng.uniform(0.45, 0.85))
                    + v_vec * rng.uniform(-0.35, 0.45)
                    + Vector((0.0, 0.0, rng.uniform(-0.10, 0.35) - droop * 0.28))
                ).normalized()
                s_len = limb_len * rng.uniform(0.38, 0.58)
                sp_mid = sp0 + s_dir * (s_len * 0.52) + Vector((0.0, 0.0, -droop * 0.22 * s_len))
                sp_end = sp0 + s_dir * s_len + Vector((0.0, 0.0, -droop * 0.52 * s_len))
                sr0 = max(0.018, p_rads[sp_idx] * 0.72)
                _add_branch_tube(bm, [sp0, sp_mid, sp_end], [sr0, sr0 * 0.62, max(0.01, sr0 * 0.32)], segs=4, mat_idx=0, cap_tip=True)

                # Tertiary twigs + leaf sprays
                for ti in range(2):
                    tp0 = sp_mid if ti == 0 else sp_end
                    t_dir = (s_dir + Vector((rng.uniform(-0.55, 0.55), rng.uniform(-0.55, 0.55), rng.uniform(-0.22, 0.38) - droop * 0.35))).normalized()
                    t_len = s_len * rng.uniform(0.35, 0.55)
                    tp_end = tp0 + t_dir * t_len
                    _add_branch_tube(bm, [tp0, tp_end], [max(0.012, sr0 * 0.38), 0.009], segs=3, mat_idx=0, cap_tip=False)
                    _add_leaf_sprig(
                        bm,
                        tp_end,
                        t_dir,
                        rng,
                        n_leaves=leaves_per_twig,
                        leaf_len=leaf_len,
                        leaf_w=leaf_w,
                        spread=0.68,
                        mat_idx=1,
                    )

            # Leaf cluster right at primary limb tip
            _add_leaf_sprig(
                bm,
                p_pts[-1],
                dir_p,
                rng,
                n_leaves=leaves_per_twig + 2,
                leaf_len=leaf_len * 1.05,
                leaf_w=leaf_w * 1.05,
                spread=0.72,
                mat_idx=1,
            )

        # Upper apex crown leader sprig so top silhouette feels full & natural
        apex = stem_pts[-1]
        for ai in range(3):
            a_yaw = ai * (2.0 * math.pi / 3.0) + rng.uniform(-0.3, 0.3)
            a_dir = Vector((math.cos(a_yaw) * 0.45, math.sin(a_yaw) * 0.45, 0.88)).normalized()
            a_end = apex + a_dir * rng.uniform(1.1, 1.8)
            _add_branch_tube(bm, [apex, a_end], [base_r * 0.22, 0.018], segs=4, mat_idx=0, cap_tip=True)
            _add_leaf_sprig(
                bm,
                a_end,
                a_dir,
                rng,
                n_leaves=leaves_per_twig + 3,
                leaf_len=leaf_len,
                leaf_w=leaf_w,
                spread=0.78,
                mat_idx=1,
            )

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(bark_mat)
    mesh.materials.append(leaf_mat)
    return mesh


def _apply_wind_sway(
    obj: bpy.types.Object,
    base_rx: float,
    base_ry: float,
    base_rz: float,
    phase: float,
    amp: float,
    total_frames: int = 300,
    step: int = 15,
) -> None:
    """Keyframe gentle low-amplitude sinusoidal storm wind sway across frames 1..total_frames."""
    frames = list(range(1, total_frames + 1, step))
    if frames[-1] != total_frames:
        frames.append(total_frames)
    w = (2.0 * math.pi) / 110.0  # ~3.7 s primary gust cycle at 30 fps
    for fr in frames:
        t = float(fr - 1)
        gust = 0.65 + 0.35 * math.sin(w * 0.42 * t + phase * 0.7)
        sway_x = amp * gust * (math.sin(w * t + phase) + 0.32 * math.sin(w * 2.1 * t + 1.9 * phase))
        sway_y = amp * 0.78 * gust * (math.cos(w * 0.87 * t + phase * 1.3) + 0.28 * math.sin(w * 2.4 * t + phase))
        sway_z = amp * 0.22 * math.sin(w * 0.65 * t + phase)
        obj.rotation_euler = (base_rx + sway_x, base_ry + sway_y, base_rz + sway_z)
        obj.keyframe_insert(data_path="rotation_euler", frame=fr)


# ---------------------------------------------------------------------------
# High-Detail Civic Granite Planter + 3D Floral Arrangement Builders
# ---------------------------------------------------------------------------

def _add_revolved_profile(
    bm: bmesh.types.BMesh,
    profile_rz: Sequence[tuple[float, float]],
    segs: int,
    mat_idx: int = 0,
    flute_z_range: tuple[float, float] | None = None,
    flute_amp: float = 0.0,
    flute_freq: int = 12,
    cap_bottom: bool = False,
    cap_top: bool = False,
) -> None:
    """Revolve an (r, z) profile around Z with optional vertical architectural fluting."""
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z in profile_rz:
        in_flute = flute_z_range is not None and flute_z_range[0] <= z <= flute_z_range[1]
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            rf = r + (flute_amp * math.cos(flute_freq * a) if in_flute else 0.0)
            ring.append(bm.verts.new((math.cos(a) * rf, math.sin(a) * rf, z)))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_idx
            f.smooth = False
    if cap_bottom:
        fb = bm.faces.new(list(reversed(rings[0])))
        fb.material_index = mat_idx
    if cap_top:
        ft = bm.faces.new(rings[-1])
        ft.material_index = mat_idx


def _add_arching_blade(
    bm: bmesh.types.BMesh,
    base: Vector,
    yaw: float,
    reach: float,
    peak_h: float,
    width: float,
    mat_idx: int,
) -> None:
    """Emit a slender 3-segment arching ornamental grass or fern blade."""
    dx, dy = math.cos(yaw), math.sin(yaw)
    sx, sy = -dy, dx
    pts = [
        (0.0, 0.0, width * 0.5),
        (reach * 0.38, peak_h * 0.88, width * 0.44),
        (reach * 0.78, peak_h * 0.72, width * 0.28),
        (reach * 1.05, peak_h * 0.16, 0.004),
    ]
    rows = []
    for dist, dz, hw in pts:
        c = base + Vector((dx * dist, dy * dist, dz))
        v_l = bm.verts.new(c - Vector((sx * hw, sy * hw, 0.0)))
        v_r = bm.verts.new(c + Vector((sx * hw, sy * hw, 0.0)))
        rows.append((v_l, v_r))
    for i in range(len(rows) - 1):
        f = bm.faces.new((rows[i][0], rows[i][1], rows[i + 1][1], rows[i + 1][0]))
        f.material_index = mat_idx


def _add_blossom_rosette(
    bm: bmesh.types.BMesh,
    center: Vector,
    radius: float,
    n_petals: int,
    tilt_vec: Vector,
    rng: random.Random,
    mat_idx: int,
) -> None:
    """Emit a crisp 3D multi-petal flower blossom cluster (geranium / marigold)."""
    u, v = _ortho_basis(tilt_vec)
    n_dir = tilt_vec.normalized()
    for p in range(n_petals):
        a = p * (2.0 * math.pi / n_petals) + rng.uniform(-0.18, 0.18)
        radial = u * math.cos(a) + v * math.sin(a)
        tang = -u * math.sin(a) + v * math.cos(a)
        cup = rng.uniform(0.18, 0.45)
        p_base = center + n_dir * 0.008
        p_tip = center + radial * radius + n_dir * (radius * cup)
        p_l = center + radial * (radius * 0.56) - tang * (radius * 0.36) + n_dir * (radius * 0.22)
        p_r = center + radial * (radius * 0.56) + tang * (radius * 0.36) + n_dir * (radius * 0.22)
        f = bm.faces.new((bm.verts.new(p_base), bm.verts.new(p_r), bm.verts.new(p_tip), bm.verts.new(p_l)))
        f.material_index = mat_idx


def _add_lavender_spike(
    bm: bmesh.types.BMesh,
    base: Vector,
    direction: Vector,
    height: float,
    rng: random.Random,
    stem_mat_idx: int,
    flower_mat_idx: int,
) -> None:
    """Emit a slender green stem topped with tiered violet-lavender floret whorls."""
    d = direction.normalized()
    mid = base + d * (height * 0.52)
    tip = base + d * height
    _add_branch_tube(bm, [base, mid, tip], [0.011, 0.008, 0.005], segs=4, mat_idx=stem_mat_idx, cap_tip=False)
    for wi in range(4):
        wt = 0.56 + 0.12 * wi
        wc = base + d * (height * wt)
        _add_blossom_rosette(bm, wc, radius=0.048 * (1.0 - 0.12 * wi), n_petals=4, tilt_vec=d + Vector((0, 0, 0.4)), rng=rng, mat_idx=flower_mat_idx)


def _add_trailing_ivy(
    bm: bmesh.types.BMesh,
    rim_pt: Vector,
    outward_dir: Vector,
    length: float,
    rng: random.Random,
    mat_idx: int,
) -> None:
    """Drape a leafy trailing ivy vine organically over the molded granite rim."""
    od = Vector((outward_dir.x, outward_dir.y, 0.0)).normalized()
    pts = [
        rim_pt + Vector((0.0, 0.0, 0.04)),
        rim_pt + od * 0.16 + Vector((0.0, 0.0, 0.03)),
        rim_pt + od * 0.23 + Vector((0.0, 0.0, -length * 0.34)),
        rim_pt + od * 0.20 + Vector((rng.uniform(-0.06, 0.06), rng.uniform(-0.06, 0.06), -length * 0.72)),
        rim_pt + od * 0.18 + Vector((rng.uniform(-0.08, 0.08), rng.uniform(-0.08, 0.08), -length)),
    ]
    _add_branch_tube(bm, pts, [0.011, 0.010, 0.008, 0.007, 0.005], segs=3, mat_idx=mat_idx, cap_tip=False)
    for i in range(1, len(pts)):
        lp = pts[i]
        for side in (-1.0, 1.0):
            tang = Vector((-od.y * side, od.x * side, -0.45)).normalized()
            ldir = (od * 0.55 + tang * 0.55 + Vector((0.0, 0.0, rng.uniform(-0.5, 0.1)))).normalized()
            _add_leaf_card(bm, lp, ldir, Vector((0, 0, 1)), length=0.115, width=0.095, mat_idx=mat_idx, fold=0.12)


def _build_planter_mesh(
    name: str,
    local_mats: dict[str, bpy.types.Material],
    seed: int,
    variant: str = "A",
) -> bpy.types.Mesh:
    """Build a fluted civic granite basin with recessed damp soil and rich 3D florals."""
    existing = bpy.data.meshes.get(name)
    if existing is not None:
        return existing

    rng = random.Random(seed)
    bm = bmesh.new()

    # Material slot mapping:
    # 0 granite, 1 soil, 2 grass, 3 ivy, 4 geranium, 5 marigold, 6 lobelia, 7 lavender
    mat_slots = [
        local_mats["planter_granite"],
        local_mats["planter_soil"],
        local_mats["flora_grass"],
        local_mats["flora_ivy"],
        local_mats["flower_geranium"],
        local_mats["flower_marigold"],
        local_mats["flower_lobelia"],
        local_mats["flower_lavender"],
    ]

    # Stepped drainage plinth + tapered fluted body + projecting molded torus/lip rim
    profile_rz = [
        (0.64, -0.02),
        (0.64, 0.09),
        (0.58, 0.12),
        (0.58, 0.18),
        (0.53, 0.22),
        (0.60, 0.36),
        (0.68, 0.56),
        (0.65, 0.62),
        (0.75, 0.67),
        (0.84, 0.72),
        (0.86, 0.77),
        (0.81, 0.81),
        (0.71, 0.81),
        (0.68, 0.74),
        (0.65, 0.66),
    ]
    _add_revolved_profile(
        bm,
        profile_rz,
        segs=24,
        mat_idx=0,
        flute_z_range=(0.21, 0.58),
        flute_amp=0.024,
        flute_freq=12,
        cap_bottom=True,
        cap_top=False,
    )

    # Recessed dark damp soil mound bed inside the rim
    soil_rings = [
        (0.67, 0.67),
        (0.46, 0.73),
        (0.22, 0.76),
    ]
    _add_revolved_profile(bm, soil_rings, segs=16, mat_idx=1, cap_bottom=False, cap_top=True)

    # 1. Central arching ornamental grasses & sedges
    n_grass = 22
    for i in range(n_grass):
        yaw = i * (2.0 * math.pi / n_grass) + rng.uniform(-0.18, 0.18)
        rr = rng.uniform(0.05, 0.36)
        base = Vector((math.cos(yaw) * rr, math.sin(yaw) * rr, 0.73))
        _add_arching_blade(
            bm,
            base,
            yaw,
            reach=rng.uniform(0.32, 0.56),
            peak_h=rng.uniform(0.34, 0.62),
            width=rng.uniform(0.036, 0.055),
            mat_idx=2,
        )

    # 2. Trailing ivy vines spilling organically over the molded rim
    n_ivy = 7
    for i in range(n_ivy):
        a = i * (2.0 * math.pi / n_ivy) + rng.uniform(-0.22, 0.22)
        rim_pt = Vector((math.cos(a) * 0.66, math.sin(a) * 0.66, 0.78))
        out_dir = Vector((math.cos(a), math.sin(a), 0.0))
        _add_trailing_ivy(bm, rim_pt, out_dir, length=rng.uniform(0.34, 0.58), rng=rng, mat_idx=3)

    # 3. Layered Nordic summer flower clusters
    if variant == "A":
        # Geranium (red/coral) center ring + Marigold (gold) mid ring + Lobelia (cobalt) outer ring
        for i in range(10):
            a = i * (2.0 * math.pi / 10) + rng.uniform(-0.2, 0.2)
            rr = rng.uniform(0.14, 0.32)
            c = Vector((math.cos(a) * rr, math.sin(a) * rr, rng.uniform(0.92, 1.08)))
            stem_b = Vector((c.x * 0.85, c.y * 0.85, 0.73))
            _add_branch_tube(bm, [stem_b, c], [0.012, 0.008], segs=3, mat_idx=2, cap_tip=False)
            _add_blossom_rosette(bm, c, radius=rng.uniform(0.085, 0.115), n_petals=5, tilt_vec=Vector((c.x * 0.5, c.y * 0.5, 1.0)), rng=rng, mat_idx=4)

        for i in range(12):
            a = i * (2.0 * math.pi / 12) + 0.26 + rng.uniform(-0.18, 0.18)
            rr = rng.uniform(0.34, 0.52)
            c = Vector((math.cos(a) * rr, math.sin(a) * rr, rng.uniform(0.86, 0.98)))
            _add_blossom_rosette(bm, c, radius=rng.uniform(0.072, 0.095), n_petals=5, tilt_vec=Vector((c.x * 0.8, c.y * 0.8, 1.0)), rng=rng, mat_idx=5)

        for i in range(14):
            a = i * (2.0 * math.pi / 14) + rng.uniform(-0.15, 0.15)
            rr = rng.uniform(0.50, 0.64)
            c = Vector((math.cos(a) * rr, math.sin(a) * rr, rng.uniform(0.80, 0.90)))
            _add_blossom_rosette(bm, c, radius=rng.uniform(0.060, 0.082), n_petals=4, tilt_vec=Vector((c.x, c.y, 0.85)), rng=rng, mat_idx=6)
    else:
        # Lavender vertical spikes + coral geranium accents + golden marigolds
        for i in range(12):
            a = i * (2.0 * math.pi / 12) + rng.uniform(-0.16, 0.16)
            rr = rng.uniform(0.16, 0.36)
            b = Vector((math.cos(a) * rr, math.sin(a) * rr, 0.73))
            d = Vector((math.cos(a) * 0.26, math.sin(a) * 0.26, 0.96))
            _add_lavender_spike(bm, b, d, height=rng.uniform(0.36, 0.52), rng=rng, stem_mat_idx=2, flower_mat_idx=7)

        for i in range(10):
            a = i * (2.0 * math.pi / 10) + 0.3 + rng.uniform(-0.18, 0.18)
            rr = rng.uniform(0.38, 0.56)
            c = Vector((math.cos(a) * rr, math.sin(a) * rr, rng.uniform(0.84, 0.98)))
            _add_blossom_rosette(bm, c, radius=rng.uniform(0.08, 0.11), n_petals=5, tilt_vec=Vector((c.x * 0.7, c.y * 0.7, 1.0)), rng=rng, mat_idx=4)

        for i in range(10):
            a = i * (2.0 * math.pi / 10) + rng.uniform(-0.18, 0.18)
            rr = rng.uniform(0.50, 0.64)
            c = Vector((math.cos(a) * rr, math.sin(a) * rr, rng.uniform(0.80, 0.90)))
            _add_blossom_rosette(bm, c, radius=rng.uniform(0.068, 0.088), n_petals=5, tilt_vec=Vector((c.x, c.y, 0.85)), rng=rng, mat_idx=5)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for ms in mat_slots:
        mesh.materials.append(ms)
    return mesh


# ---------------------------------------------------------------------------
# Heritage Cast-Iron & Oiled Teak Bench Builder
# ---------------------------------------------------------------------------

def _add_local_box(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    rot_x: float = 0.0,
    mat_idx: int = 0,
) -> None:
    m = (
        Matrix.Translation(center)
        @ Matrix.Rotation(rot_x, 4, "X")
        @ Matrix.Diagonal((size[0] * 0.5, size[1] * 0.5, size[2] * 0.5, 1.0))
    )
    v = [
        bm.verts.new(m @ Vector(c))
        for c in (
            (-1.0, -1.0, -1.0),
            (1.0, -1.0, -1.0),
            (1.0, 1.0, -1.0),
            (-1.0, 1.0, -1.0),
            (-1.0, -1.0, 1.0),
            (1.0, -1.0, 1.0),
            (1.0, 1.0, 1.0),
            (-1.0, 1.0, 1.0),
        )
    ]
    for quad in (
        (v[0], v[3], v[2], v[1]),
        (v[4], v[5], v[6], v[7]),
        (v[0], v[1], v[5], v[4]),
        (v[1], v[2], v[6], v[5]),
        (v[2], v[3], v[7], v[6]),
        (v[3], v[0], v[4], v[7]),
    ):
        f = bm.faces.new(quad)
        f.material_index = mat_idx


def _build_bench_mesh(
    name: str,
    iron_mat: bpy.types.Material,
    teak_mat: bpy.types.Material,
) -> bpy.types.Mesh:
    """Build one heritage cast-iron scrolled bench with slatted oiled teak planks."""
    existing = bpy.data.meshes.get(name)
    if existing is not None:
        return existing

    bm = bmesh.new()
    # Material slots: 0 cast iron, 1 teak wood
    bench_len = 2.08

    # Scrolled cast-iron side frames (left & right) + central support leg
    for idx, x_pos in enumerate((-0.86, 0.0, 0.86)):
        is_end = idx != 1
        r_frame = 0.028 if is_end else 0.022
        # Front curved leg & seat cradle
        front_leg = [
            Vector((x_pos, 0.25, -0.01)),
            Vector((x_pos, 0.28, 0.14)),
            Vector((x_pos, 0.24, 0.30)),
            Vector((x_pos, 0.22, 0.42)),
        ]
        _add_branch_tube(bm, front_leg, [r_frame * 1.15, r_frame, r_frame, r_frame], segs=6, mat_idx=0, cap_tip=True, cap_base=True)

        # Rear curved leg sweeping smoothly into reclined backrest spine
        rear_leg = [
            Vector((x_pos, -0.26, -0.01)),
            Vector((x_pos, -0.29, 0.15)),
            Vector((x_pos, -0.22, 0.36)),
            Vector((x_pos, -0.20, 0.44)),
            Vector((x_pos, -0.25, 0.62)),
            Vector((x_pos, -0.32, 0.84)),
        ]
        _add_branch_tube(bm, rear_leg, [r_frame * 1.15, r_frame, r_frame, r_frame, r_frame * 0.92, r_frame * 0.82], segs=6, mat_idx=0, cap_tip=True, cap_base=True)

        # Curved seat cradle bar
        seat_bar = [
            Vector((x_pos, 0.22, 0.42)),
            Vector((x_pos, 0.06, 0.40)),
            Vector((x_pos, -0.10, 0.39)),
            Vector((x_pos, -0.20, 0.42)),
        ]
        _add_branch_tube(bm, seat_bar, [r_frame * 0.95] * 4, segs=6, mat_idx=0, cap_tip=True)

        if is_end:
            # Ground pad feet
            _add_local_box(bm, (x_pos, 0.25, 0.012), (0.09, 0.09, 0.024), mat_idx=0)
            _add_local_box(bm, (x_pos, -0.26, 0.012), (0.09, 0.09, 0.024), mat_idx=0)
            # Scrolled armrest loop
            arm_pts = [
                Vector((x_pos, -0.24, 0.62)),
                Vector((x_pos, -0.06, 0.64)),
                Vector((x_pos, 0.14, 0.63)),
                Vector((x_pos, 0.25, 0.56)),
                Vector((x_pos, 0.22, 0.42)),
            ]
            _add_branch_tube(bm, arm_pts, [0.024, 0.024, 0.024, 0.022, 0.022], segs=6, mat_idx=0, cap_tip=True)
            # Decorative inner scroll curl beneath seat
            scroll_pts = [
                Vector((x_pos, 0.12, 0.40)),
                Vector((x_pos, 0.02, 0.29)),
                Vector((x_pos, -0.10, 0.30)),
                Vector((x_pos, -0.16, 0.38)),
            ]
            _add_branch_tube(bm, scroll_pts, [0.016] * 4, segs=5, mat_idx=0, cap_tip=True)

    # Under-seat cast-iron longitudinal tie bar
    _add_local_box(bm, (0.0, 0.0, 0.26), (1.72, 0.032, 0.032), mat_idx=0)

    # 5 warm oiled teak seat slats with realistic drainage gaps
    seat_y = [0.21, 0.12, 0.03, -0.06, -0.15]
    seat_z = [0.455, 0.440, 0.432, 0.430, 0.442]
    seat_rx = [0.10, 0.05, 0.0, -0.05, -0.09]
    for y_s, z_s, rx in zip(seat_y, seat_z, seat_rx):
        _add_local_box(bm, (0.0, y_s, z_s), (bench_len, 0.072, 0.032), rot_x=rx, mat_idx=1)

    # 4 contoured backrest slats reclined ~16°
    back_y = [-0.215, -0.242, -0.270, -0.298]
    back_z = [0.56, 0.655, 0.75, 0.845]
    for y_b, z_b in zip(back_y, back_z):
        _add_local_box(bm, (0.0, y_b, z_b), (bench_len, 0.030, 0.074), rot_x=-0.28, mat_idx=1)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(iron_mat)
    mesh.materials.append(teak_mat)
    return mesh


# ---------------------------------------------------------------------------
# Public Builder Entrypoint
# ---------------------------------------------------------------------------

def build_foliage_and_props(
    city: dict[str, Any],
    align: dict[str, Any],
    col: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    storm_mode: bool = False,
) -> list[bpy.types.Object]:
    """Build instanced branching deciduous trees (all 136 OSM positions),
    high-detail civic granite floral planters, and heritage cast-iron/teak benches."""
    del mats  # Module builds its own rich botanical/prop materials without mutating common.py
    created: list[bpy.types.Object] = []

    local_mats = _build_local_materials(storm_mode=storm_mode)
    az = float(align["azimuth_rad"])

    # 1. Build 4 distinct shared Nordic tree archetype meshes
    tree_meshes = [
        _build_tree_mesh(
            "TreeMesh_Linden",
            local_mats["bark_dark"],
            local_mats["leaf_linden"],
            seed=101,
            trunk_h=7.4,
            base_r=0.31,
            crown_spread=3.45,
            n_primary=6,
            branch_start_frac=0.40,
            droop=0.14,
            leaf_len=0.46,
            leaf_w=0.34,
            leaves_per_twig=7,
            curve_amp=0.18,
        ),
        _build_tree_mesh(
            "TreeMesh_Birch",
            local_mats["bark_birch"],
            local_mats["leaf_birch"],
            seed=202,
            trunk_h=8.8,
            base_r=0.22,
            crown_spread=2.70,
            n_primary=6,
            branch_start_frac=0.36,
            droop=0.40,
            leaf_len=0.38,
            leaf_w=0.26,
            leaves_per_twig=8,
            curve_amp=0.32,
            double_stem=True,
        ),
        _build_tree_mesh(
            "TreeMesh_Maple",
            local_mats["bark_dark"],
            local_mats["leaf_maple"],
            seed=303,
            trunk_h=7.6,
            base_r=0.33,
            crown_spread=3.75,
            n_primary=6,
            branch_start_frac=0.36,
            droop=0.10,
            leaf_len=0.50,
            leaf_w=0.40,
            leaves_per_twig=7,
            curve_amp=0.15,
        ),
        _build_tree_mesh(
            "TreeMesh_Elm",
            local_mats["bark_dark"],
            local_mats["leaf_elm"],
            seed=404,
            trunk_h=8.6,
            base_r=0.35,
            crown_spread=3.55,
            n_primary=5,
            branch_start_frac=0.44,
            droop=0.18,
            leaf_len=0.44,
            leaf_w=0.32,
            leaves_per_twig=8,
            curve_amp=0.24,
        ),
    ]
    species_labels = ("Linden", "Birch", "Maple", "Elm")

    # Instance across all 136 OSM tree coordinates
    for idx, tr in enumerate(city.get("trees", [])):
        tx, ty = float(tr["pos"][0]), float(tr["pos"][1])
        rng = random.Random(1888 + idx * 7919)
        sp_idx = idx % 4
        t_mesh = tree_meshes[sp_idx]
        obj = bpy.data.objects.new(f"Tree_{species_labels[sp_idx]}_{idx:03d}", t_mesh)
        obj.location = (tx, ty, 0.0)
        base_rx = rng.uniform(-0.036, 0.036)
        base_ry = rng.uniform(-0.036, 0.036)
        base_rz = rng.uniform(0.0, 2.0 * math.pi)
        obj.rotation_euler = (base_rx, base_ry, base_rz)
        w_scale = rng.uniform(0.84, 1.18)
        h_scale = rng.uniform(0.86, 1.20)
        obj.scale = (w_scale, w_scale, h_scale)
        link_obj(obj, col)

        if storm_mode:
            amp = rng.uniform(0.022, 0.044)
            phase = rng.uniform(0.0, 2.0 * math.pi)
            _apply_wind_sway(obj, base_rx, base_ry, base_rz, phase, amp, total_frames=300, step=15)

        created.append(obj)

    # 2. High-detail civic granite planters (2 shared meshes)
    planter_mesh_a = _build_planter_mesh("PlanterMesh_CivicA", local_mats, seed=701, variant="A")
    planter_mesh_b = _build_planter_mesh("PlanterMesh_CivicB", local_mats, seed=802, variant="B")

    sx_statue, sy_statue = float(align["statue_pos"][0]), float(align["statue_pos"][1])
    su, sv = xy_to_uv(sx_statue, sy_statue, align)
    oct_r = 11.2

    planter_positions_uv: list[tuple[str, float, float, float]] = []
    # Exact 4 octagonal ring positions matching plaza_and_parks.py
    for i in range(4):
        ang = i * (math.pi * 0.5)
        pu = su + math.cos(ang) * (oct_r + 1.8)
        pv = sv + math.sin(ang) * (oct_r + 1.8)
        planter_positions_uv.append((f"Planter_Ring_{i}", pu, pv, az + ang))

    # 6 tasteful flanking planters along the plaza perimeter (clear of lamps, bollards & walkways)
    uv_bounds = align.get("plaza_uv_bounds", {})
    if uv_bounds:
        u_min = float(uv_bounds["u_min"])
        u_max = float(uv_bounds["u_max"])
        v_min = float(uv_bounds["v_min"])
        v_max = float(uv_bounds["v_max"])
    else:
        pc_x, pc_y = float(align["plaza_center"][0]), float(align["plaza_center"][1])
        cu0, cv0 = xy_to_uv(pc_x, pc_y, align)
        hu, hv = float(align["plaza_half_size"][0]), float(align["plaza_half_size"][1])
        u_min, u_max = cu0 - hu, cu0 + hu
        v_min, v_max = cv0 - hv, cv0 + hv

    cu = 0.5 * (u_min + u_max)
    cv = 0.5 * (v_min + v_max)
    flanking_uv = [
        ("Planter_West_S", u_min + 2.6, cv - 10.0, az + 0.4),
        ("Planter_West_N", u_min + 2.6, cv + 10.0, az + 1.1),
        ("Planter_South_W", cu - 11.0, v_min + 2.6, az + 0.7),
        ("Planter_South_E", cu + 11.0, v_min + 2.6, az + 2.2),
        ("Planter_North_W", cu - 11.0, v_max - 2.6, az + 1.6),
        ("Planter_North_E", cu + 11.0, v_max - 2.6, az + 2.8),
    ]
    planter_positions_uv.extend(flanking_uv)

    for idx, (pname, pu, pv, prot) in enumerate(planter_positions_uv):
        px, py = uv_to_xy(pu, pv, align)
        pmesh = planter_mesh_a if (idx % 2 == 0) else planter_mesh_b
        pobj = bpy.data.objects.new(pname, pmesh)
        pobj.location = (px, py, 0.02)
        pobj.rotation_euler = (0.0, 0.0, prot)
        ps = 0.94 + (idx % 3) * 0.05
        pobj.scale = (ps, ps, ps)
        link_obj(pobj, col)
        created.append(pobj)

    # 3. Heritage cast-iron & teak benches at the 4 diagonal octagon positions
    bench_mesh = _build_bench_mesh(
        "BenchMesh_Heritage",
        local_mats["bench_iron"],
        local_mats["bench_teak"],
    )
    for i in range(4):
        bang = i * (math.pi * 0.5) + math.pi * 0.25
        bu = su + math.cos(bang) * (oct_r - 1.6)
        bv = sv + math.sin(bang) * (oct_r - 1.6)
        bx, by = uv_to_xy(bu, bv, align)
        bobj = bpy.data.objects.new(f"Bench_Heritage_{i}", bench_mesh)
        bobj.location = (bx, by, 0.022)
        bobj.rotation_euler = (0.0, 0.0, az + bang + math.pi * 0.5)
        link_obj(bobj, col)
        created.append(bobj)

    return created
