"""Ornate tiered heritage fountains, animated running water, and Warp normal-map
wiring for Stora Torget Heritage v4 (Blender 5.3.1 safe).

Features:
  - Builds 3 sculpted granite & patinated-bronze tiered fountains using pure O(1) bmesh:
      1. Stadshusparken tiered fountain (inside the real OSM-derived 8.2 m stone ring)
      2. Vängåvan tiered fountain (inside the real OSM-derived 8.4 m stone ring)
      3. Stora Torget hero plaza rain-basin fountain (`st(20.0, -6.5)`) — low profile so
         it never blocks Gustav II Adolf (~21 m away) and frames gracefully inside the
         26–27 m camera orbit.
  - Animated running/splashing water:
      - 6 parabolic water-stream tubes per fountain with continuously scrolling UV flow
      - Cascading rim overflow sheets from upper bowls into lower basins
      - Shimmering mist/spray droplet rings gently pulsing at impact zones
  - Physically-based water shader (`Principled BSDF`, IOR 1.333, low roughness,
    transmission catching streetlamps & lightning) wired to the Warp `fountain`
    normal sequence (`source='SEQUENCE'`, `use_cyclic=True`, `Non-Color`).
  - Wires the Warp `puddles` normal sequence into `Mat_PlazaWarmGranite`,
    `Mat_PlazaLightGranite`, `Mat_PlazaCurbGranite`, and `Mat_Asphalt`, masked by
    existing `PuddleMask` via `ShaderNodeMix` (NEVER legacy `MixRGB`).
  - Missing-file-safe: builds cleanly even if `out/warp_ripples/` or `out/warp_fountain/`
    have not been baked yet.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Sequence

import bmesh
import bpy
from mathutils import Vector

from .common import _get_uv_layer, finalize_bmesh, uv_to_xy, xy_to_uv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ALIGN_JSON = ROOT / "gis_alignment.json"
DEFAULT_CITY_JSON = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/data/stora_torget_city.json"
)
DEFAULT_RIPPLE_DIR = ROOT / "out" / "warp_ripples"
DEFAULT_FOUNTAIN_DIR = ROOT / "out" / "warp_fountain"


# ---------------------------------------------------------------------------
# O(1) Lathe / Profile & Parabolic Stream Geometry Helpers
# ---------------------------------------------------------------------------

def _add_lathe_o1(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    profile_rz: Sequence[tuple[float, float]],
    segs: int = 32,
    mat_idx: int = 0,
    close_profile: bool = False,
) -> None:
    """Revolve a 2D (radius, z) profile around vertical axis (cx, cy) in O(segs * len(profile))."""
    cx, cy = center_xy
    uv_layer = _get_uv_layer(bm)
    rings: list[list[bmesh.types.BMVert]] = []
    arc_s = [0.0]
    for k in range(1, len(profile_rz)):
        dr = profile_rz[k][0] - profile_rz[k - 1][0]
        dz = profile_rz[k][1] - profile_rz[k - 1][1]
        arc_s.append(arc_s[-1] + math.hypot(dr, dz))

    for r, z in profile_rz:
        ring = []
        rr = max(0.0, float(r))
        zz = float(z)
        for i in range(segs):
            ang = 2.0 * math.pi * i / float(segs)
            ring.append(bm.verts.new((cx + rr * math.cos(ang), cy + rr * math.sin(ang), zz)))
        rings.append(ring)

    count = len(rings) if close_profile else len(rings) - 1
    for k in range(count):
        kn = (k + 1) % len(rings)
        r0 = max(1e-4, profile_rz[k][0])
        r1 = max(1e-4, profile_rz[kn][0])
        circ = 2.0 * math.pi * 0.5 * (r0 + r1)
        v0 = arc_s[k]
        v1 = arc_s[kn] if kn > k else arc_s[k] + 0.05
        for i in range(segs):
            inext = (i + 1) % segs
            u0 = (i / float(segs)) * circ
            u1 = ((i + 1) / float(segs)) * circ
            try:
                f = bm.faces.new((rings[k][i], rings[k][inext], rings[kn][inext], rings[kn][i]))
                f.material_index = mat_idx
                for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                    loop[uv_layer].uv = uv
            except ValueError:
                pass


def _add_water_disc_o1(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    radius: float,
    segs: int = 36,
    radial_rings: int = 4,
    mat_idx: int = 0,
) -> None:
    """Create a subdivided horizontal water disc with planar [0..1] UVs centered at (0.5, 0.5)."""
    cx, cy, cz = center
    uv_layer = _get_uv_layer(bm)
    v_center = bm.verts.new((cx, cy, cz))
    rings: list[list[bmesh.types.BMVert]] = []
    for ri in range(1, radial_rings + 1):
        rr = radius * (ri / float(radial_rings))
        row = []
        for si in range(segs):
            ang = 2.0 * math.pi * si / float(segs)
            row.append(bm.verts.new((cx + rr * math.cos(ang), cy + rr * math.sin(ang), cz)))
        rings.append(row)

    def _uv_of(v: bmesh.types.BMVert) -> tuple[float, float]:
        return (
            0.5 + (v.co.x - cx) / max(1e-4, 2.0 * radius),
            0.5 + (v.co.y - cy) / max(1e-4, 2.0 * radius),
        )

    for si in range(segs):
        sn = (si + 1) % segs
        f = bm.faces.new((v_center, rings[0][si], rings[0][sn]))
        f.material_index = mat_idx
        for loop in f.loops:
            loop[uv_layer].uv = _uv_of(loop.vert)

    for ri in range(len(rings) - 1):
        for si in range(segs):
            sn = (si + 1) % segs
            f = bm.faces.new((rings[ri][si], rings[ri + 1][si], rings[ri + 1][sn], rings[ri][sn]))
            f.material_index = mat_idx
            for loop in f.loops:
                loop[uv_layer].uv = _uv_of(loop.vert)


def _add_parabolic_stream_o1(
    bm: bmesh.types.BMesh,
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    apex_boost: float,
    r_start: float,
    r_end: float,
    steps: int = 12,
    tube_segs: int = 6,
    mat_idx: int = 0,
) -> None:
    """Sweep a circular water stream tube along a parabolic arc with flow-aligned UVs."""
    uv_layer = _get_uv_layer(bm)
    p0 = Vector(start)
    p1 = Vector(end)
    pts: list[Vector] = []
    for k in range(steps + 1):
        t = k / float(steps)
        p = p0.lerp(p1, t)
        p.z += apex_boost * 4.0 * t * (1.0 - t)
        pts.append(p)

    rings: list[list[bmesh.types.BMVert]] = []
    for k, p in enumerate(pts):
        t = k / float(steps)
        if k == 0:
            tan = (pts[1] - pts[0]).normalized()
        elif k == steps:
            tan = (pts[-1] - pts[-2]).normalized()
        else:
            tan = (pts[k + 1] - pts[k - 1]).normalized()
        ref = Vector((0.0, 0.0, 1.0)) if abs(tan.z) < 0.92 else Vector((1.0, 0.0, 0.0))
        binorm = tan.cross(ref).normalized()
        norm = binorm.cross(tan).normalized()
        rr = r_start + (r_end - r_start) * t
        ring = []
        for si in range(tube_segs):
            ang = 2.0 * math.pi * si / float(tube_segs)
            off = (binorm * math.cos(ang) + norm * math.sin(ang)) * rr
            ring.append(bm.verts.new(p + off))
        rings.append(ring)

    for k in range(steps):
        v0 = k / float(steps) * 2.2
        v1 = (k + 1) / float(steps) * 2.2
        for si in range(tube_segs):
            sn = (si + 1) % tube_segs
            u0 = si / float(tube_segs)
            u1 = (si + 1) / float(tube_segs)
            f = bm.faces.new((rings[k][si], rings[k][sn], rings[k + 1][sn], rings[k + 1][si]))
            f.material_index = mat_idx
            for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_layer].uv = uv


def _add_cascade_curtain_o1(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    r_top: float,
    z_top: float,
    r_bot: float,
    z_bot: float,
    segs: int = 28,
    v_steps: int = 5,
    mat_idx: int = 0,
) -> None:
    """Thin flared waterfall curtain overflowing an upper bowl lip."""
    cx, cy = center_xy
    uv_layer = _get_uv_layer(bm)
    rings: list[list[bmesh.types.BMVert]] = []
    for k in range(v_steps + 1):
        t = k / float(v_steps)
        # Parabolic gravity curve outward from bowl lip
        rr = r_top + (r_bot - r_top) * math.sqrt(t)
        zz = z_top + (z_bot - z_top) * (t * t * 0.72 + t * 0.28)
        row = []
        for si in range(segs):
            ang = 2.0 * math.pi * si / float(segs)
            row.append(bm.verts.new((cx + rr * math.cos(ang), cy + rr * math.sin(ang), zz)))
        rings.append(row)

    for k in range(v_steps):
        v0 = k / float(v_steps) * 1.8
        v1 = (k + 1) / float(v_steps) * 1.8
        for si in range(segs):
            sn = (si + 1) % segs
            u0 = si / float(segs) * 4.0
            u1 = (si + 1) / float(segs) * 4.0
            f = bm.faces.new((rings[k][si], rings[k][sn], rings[k + 1][sn], rings[k + 1][si]))
            f.material_index = mat_idx
            for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_layer].uv = uv


def _add_mist_ring_o1(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    ring_r: float,
    count: int = 44,
    drop_r: float = 0.014,
    mat_idx: int = 0,
) -> None:
    """Emit small octahedral mist/spray droplets clustered near a splash impact ring."""
    cx, cy, cz = center
    for i in range(count):
        ang = 2.0 * math.pi * i / float(count)
        rad_jit = ring_r * (0.90 + 0.20 * ((i * 37) % 11) / 10.0)
        z_jit = cz + 0.03 + 0.14 * (((i * 19) % 7) / 6.0)
        px = cx + rad_jit * math.cos(ang)
        py = cy + rad_jit * math.sin(ang)
        rr = drop_r * (0.75 + 0.55 * (((i * 23) % 5) / 4.0))
        top = bm.verts.new((px, py, z_jit + rr))
        bot = bm.verts.new((px, py, z_jit - rr))
        eq = [
            bm.verts.new((px + rr, py, z_jit)),
            bm.verts.new((px, py + rr, z_jit)),
            bm.verts.new((px - rr, py, z_jit)),
            bm.verts.new((px, py - rr, z_jit)),
        ]
        for s in range(4):
            sn = (s + 1) % 4
            f1 = bm.faces.new((eq[s], eq[sn], top))
            f1.material_index = mat_idx
            f2 = bm.faces.new((eq[sn], eq[s], bot))
            f2.material_index = mat_idx


# ---------------------------------------------------------------------------
# Sequence Loader & Shader Utilities (Blender 5.3.1 safe)
# ---------------------------------------------------------------------------

def _detect_sequence(seq_dir: Path, prefix: str = "normal_") -> tuple[Path | None, int]:
    """Return (first_frame_path, frame_count) if sequence exists, else (None, 0)."""
    norm_dir = seq_dir / "normal"
    if not norm_dir.is_dir():
        return None, 0
    files = sorted(norm_dir.glob(f"{prefix}*.png"))
    if not files:
        return None, 0
    return files[0], len(files)


def _load_normal_seq_node(
    nt: bpy.types.NodeTree,
    first_file: Path,
    frame_count: int,
    name: str,
) -> bpy.types.Node:
    """Create a cyclic Non-Color ShaderNodeTexImage loaded from a PNG sequence."""
    img = bpy.data.images.load(str(first_file), check_existing=True)
    img.source = "SEQUENCE"
    img.colorspace_settings.name = "Non-Color"

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.name = name
    tex.label = name
    tex.image = img
    tex.extension = "REPEAT"
    tex.interpolation = "Linear"
    iu = tex.image_user
    iu.frame_duration = max(1, frame_count)
    iu.frame_start = 1
    iu.frame_offset = 0
    iu.use_cyclic = True
    iu.use_auto_refresh = True
    return tex


def _animate_mapping_v(mapping_node: bpy.types.Node, total_frames: int, cycles: float = 22.0) -> None:
    """Keyframe Mapping Location.Y linearly to create continuous flowing water motion."""
    loc = mapping_node.inputs["Location"]
    loc.default_value = (0.0, 0.0, 0.0)
    mapping_node.inputs["Location"].keyframe_insert(data_path="default_value", index=1, frame=1)
    loc.default_value = (0.0, -cycles, 0.0)
    mapping_node.inputs["Location"].keyframe_insert(data_path="default_value", index=1, frame=max(2, total_frames))

    nt = mapping_node.id_data
    if nt.animation_data and nt.animation_data.action:
        act = nt.animation_data.action
        fcurves = []
        if hasattr(act, "fcurves"):
            fcurves = list(act.fcurves)
        elif hasattr(act, "layers"):
            for layer in act.layers:
                for strip in layer.strips:
                    for cb in getattr(strip, "channelbags", []):
                        fcurves.extend(cb.fcurves)
        for fc in fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def _make_fountain_stone_mat(name: str) -> bpy.types.Material:
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 9.0
    noise.inputs["Detail"].default_value = 7.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (0.28, 0.27, 0.25, 1.0)
    mix.inputs["B"].default_value = (0.48, 0.46, 0.43, 1.0)
    nt.links.new(noise.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.28
    bsdf.inputs["Coat Weight"].default_value = 0.65
    bsdf.inputs["Coat Roughness"].default_value = 0.08

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.015
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_fountain_bronze_mat(name: str) -> bpy.types.Material:
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 6.5
    noise.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (0.14, 0.22, 0.18, 1.0)
    mix.inputs["B"].default_value = (0.28, 0.23, 0.14, 1.0)
    nt.links.new(noise.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Metallic"].default_value = 0.88
    bsdf.inputs["Roughness"].default_value = 0.26
    bsdf.inputs["Coat Weight"].default_value = 0.52
    bsdf.inputs["Coat Roughness"].default_value = 0.07

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.008
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_fountain_water_mat(
    name: str,
    fountain_dir: Path,
    total_frames: int,
) -> tuple[bpy.types.Material, bool]:
    """Physically-based reflective/refractive water shader driven by Warp fountain normal seq."""
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.64, 0.82, 0.86, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.025
    bsdf.inputs["IOR"].default_value = 1.333
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.58
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = 0.88
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.85
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = 0.015
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    first_file, frame_count = _detect_sequence(fountain_dir, prefix="normal_")
    wired_warp = False
    if first_file is not None and frame_count > 0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        tex = _load_normal_seq_node(nt, first_file, min(frame_count, max(1, total_frames)), "Warp_FountainNormal")
        nt.links.new(tc.outputs["UV"], tex.inputs["Vector"])

        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.name = "NormalMap_WarpFountain"
        nmap.space = "TANGENT"
        nmap.inputs["Strength"].default_value = 1.15
        nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        if "Coat Normal" in bsdf.inputs:
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Coat Normal"])
        wired_warp = True
        print(f"[water_v4] Wired Warp fountain normal sequence ({frame_count} frames) into {name}")
    else:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 18.0
        noise.inputs["Detail"].default_value = 5.0
        nt.links.new(tc.outputs["UV"], noise.inputs["Vector"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.14
        bump.inputs["Distance"].default_value = 0.01
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        print(f"[water_v4] Warp fountain normals not found in {fountain_dir / 'normal'}; using procedural fallback.")

    return m, wired_warp


def _make_flowing_stream_mat(name: str, total_frames: int) -> bpy.types.Material:
    """Translucent streaky flowing water shader for fountain arcs & overflow curtains."""
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.86, 0.94, 0.98, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.025
    bsdf.inputs["IOR"].default_value = 1.333
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = 0.90
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 1.0
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = 0.015
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (0.76, 0.88, 1.0, 1.0)
    if "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = 0.04
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.name = "FlowMapping"
    mp.inputs["Scale"].default_value = (6.0, 2.2, 1.0)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
    _animate_mapping_v(mp, total_frames=total_frames, cycles=max(8.0, total_frames / 18.0))

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 5.5
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.58
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    mr_a = nt.nodes.new("ShaderNodeMapRange")
    mr_a.clamp = True
    mr_a.inputs["From Min"].default_value = 0.22
    mr_a.inputs["From Max"].default_value = 0.78
    mr_a.inputs["To Min"].default_value = 0.24
    mr_a.inputs["To Max"].default_value = 0.68
    nt.links.new(noise.outputs["Fac"], mr_a.inputs["Value"])
    if "Alpha" in bsdf.inputs:
        nt.links.new(mr_a.outputs["Result"], bsdf.inputs["Alpha"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.28
    bump.inputs["Distance"].default_value = 0.012
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_mist_mat(name: str) -> bpy.types.Material:
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.88, 0.93, 0.98, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.14
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = 0.18
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (0.78, 0.88, 1.0, 1.0)
    if "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = 0.06
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------------------
# Wire Warp Puddle Normals into Plaza & Asphalt Materials
# ---------------------------------------------------------------------------

def _wire_puddle_normals_into_materials(
    ripple_dir: Path,
    total_frames: int,
    tile_size_m: float = 12.0,
) -> dict[str, bool]:
    """Wire Warp periodic puddle normal sequence into plaza_warm, plaza_light, plaza_curb, asphalt."""
    target_names = (
        "Mat_PlazaWarmGranite",
        "Mat_PlazaLightGranite",
        "Mat_PlazaCurbGranite",
        "Mat_Asphalt",
    )
    results: dict[str, bool] = {n: False for n in target_names}

    first_file, frame_count = _detect_sequence(ripple_dir, prefix="normal_")
    if first_file is None or frame_count == 0:
        print(f"[water_v4] Warp puddle normals not found in {ripple_dir / 'normal'}; keeping existing shaders.")
        return results

    for mat_name in target_names:
        mat = bpy.data.materials.get(mat_name)
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue

        # Avoid duplicate wiring if re-run
        if nt.nodes.get("Warp_PuddleNormal") is not None:
            results[mat_name] = True
            continue

        tc = next((n for n in nt.nodes if n.type == "TEX_COORD"), None)
        if tc is None:
            tc = nt.nodes.new("ShaderNodeTexCoord")

        puddle_node = nt.nodes.get("PuddleMask")
        puddle_sock = puddle_node.outputs["Result"] if puddle_node is not None else None

        # Existing base normal entering BSDF (typically Bump_Ripples or Bump_Cobble)
        base_bump = nt.nodes.get("Bump_Cobble") or nt.nodes.get("Bump_AsphaltGrain")
        prev_norm_links = list(bsdf.inputs["Normal"].links)
        if base_bump is not None:
            base_norm_sock = base_bump.outputs["Normal"]
        elif prev_norm_links:
            base_norm_sock = prev_norm_links[0].from_socket
        else:
            base_norm_sock = None

        mp = nt.nodes.new("ShaderNodeMapping")
        mp.name = "Warp_PuddleMapping"
        s = 1.0 / max(1.0, tile_size_m)
        mp.inputs["Scale"].default_value = (s, s, 1.0)
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

        tex = _load_normal_seq_node(
            nt,
            first_file,
            min(frame_count, max(1, total_frames)),
            "Warp_PuddleNormal",
        )
        nt.links.new(mp.outputs["Vector"], tex.inputs["Vector"])

        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.name = "NormalMap_WarpPuddles"
        nmap.space = "TANGENT"
        nmap.inputs["Strength"].default_value = 0.42
        nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])

        if base_norm_sock is not None:
            # Blend base stone normal and Warp water normal via ShaderNodeMix (RGBA/VECTOR-safe)
            mix_n = nt.nodes.new("ShaderNodeMix")
            mix_n.name = "Mix_WarpPuddleNormal"
            mix_n.data_type = "RGBA"
            mix_n.blend_type = "MIX"
            if puddle_sock is not None:
                nt.links.new(puddle_sock, mix_n.inputs["Factor"])
            else:
                mix_n.inputs["Factor"].default_value = 0.55
            nt.links.new(base_norm_sock, mix_n.inputs["A"])
            nt.links.new(nmap.outputs["Normal"], mix_n.inputs["B"])

            # Re-normalize blended normal
            vec_norm = nt.nodes.new("ShaderNodeVectorMath")
            vec_norm.operation = "NORMALIZE"
            nt.links.new(mix_n.outputs["Result"], vec_norm.inputs[0])

            nt.links.new(vec_norm.outputs["Vector"], bsdf.inputs["Normal"])
            if "Coat Normal" in bsdf.inputs:
                nt.links.new(vec_norm.outputs["Vector"], bsdf.inputs["Coat Normal"])
        else:
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
            if "Coat Normal" in bsdf.inputs:
                nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Coat Normal"])

        results[mat_name] = True
        print(f"[water_v4] Wired Warp puddle normal sequence ({frame_count} frames) into {mat_name}")

    return results


# ---------------------------------------------------------------------------
# Tiered Fountain Builder
# ---------------------------------------------------------------------------

def _build_single_fountain(
    name: str,
    center_xy: tuple[float, float],
    base_z: float,
    scale_r: float,
    scale_h: float,
    col: bpy.types.Collection,
    mat_stone: bpy.types.Material,
    mat_bronze: bpy.types.Material,
    mat_water: bpy.types.Material,
    mat_stream: bpy.types.Material,
    mat_mist: bpy.types.Material,
    total_frames: int,
    n_jets: int = 6,
) -> dict[str, Any]:
    """Build one ornate tiered stone/bronze fountain with water surface, arcs, cascade & mist."""
    cx, cy = center_xy

    # Outer basin parameters
    r_outer = scale_r
    r_inner = scale_r * 0.86
    rim_h = 0.48 * scale_h
    water_z = base_z + rim_h * 0.88

    # 1. Chamfered granite basin & pedestal plinth
    bm_stone = bmesh.new()
    basin_prof = [
        (r_outer * 1.06, base_z - 0.04),
        (r_outer * 1.06, base_z + rim_h * 0.22),
        (r_outer * 1.00, base_z + rim_h * 0.30),
        (r_outer * 1.00, base_z + rim_h * 0.82),
        (r_outer * 1.05, base_z + rim_h * 0.90),
        (r_outer * 1.03, base_z + rim_h * 1.00),
        (r_inner * 0.97, base_z + rim_h * 1.00),
        (r_inner * 0.95, base_z + rim_h * 0.86),
        (r_inner * 0.95, base_z + 0.06),
        (0.0, base_z + 0.06),
    ]
    _add_lathe_o1(bm_stone, center_xy, basin_prof, segs=36, mat_idx=0)

    # Central stepped stone pedestal inside the basin
    ped_r = r_outer * 0.24
    ped_prof = [
        (ped_r * 1.35, base_z + 0.05),
        (ped_r * 1.35, base_z + rim_h * 0.55),
        (ped_r * 1.05, base_z + rim_h * 0.72),
        (ped_r * 0.82, base_z + rim_h * 1.45),
        (ped_r * 0.98, base_z + rim_h * 1.62),
        (ped_r * 0.65, base_z + rim_h * 1.85),
    ]
    _add_lathe_o1(bm_stone, center_xy, ped_prof, segs=24, mat_idx=0)
    obj_stone = finalize_bmesh(bm_stone, f"{name}_StoneBasin", mat_stone, col, smooth=True)

    # 2. Ornate bronze bowls, spouts & finial
    bm_bronze = bmesh.new()
    bowl1_r = r_outer * 0.42
    bowl1_z = base_z + rim_h * 2.35
    bowl1_prof = [
        (ped_r * 0.52, base_z + rim_h * 1.75),
        (bowl1_r * 0.62, bowl1_z - 0.16 * scale_h),
        (bowl1_r * 0.98, bowl1_z - 0.04 * scale_h),
        (bowl1_r * 1.05, bowl1_z + 0.06 * scale_h),
        (bowl1_r * 0.96, bowl1_z + 0.09 * scale_h),
        (bowl1_r * 0.86, bowl1_z - 0.02 * scale_h),
        (0.0, bowl1_z - 0.06 * scale_h),
    ]
    _add_lathe_o1(bm_bronze, center_xy, bowl1_prof, segs=32, mat_idx=0)

    bowl2_r = r_outer * 0.21
    bowl2_z = base_z + rim_h * 3.55
    col_prof = [
        (bowl1_r * 0.22, bowl1_z - 0.05 * scale_h),
        (bowl1_r * 0.16, base_z + rim_h * 2.95),
        (bowl2_r * 0.48, bowl2_z - 0.14 * scale_h),
        (bowl2_r * 1.00, bowl2_z + 0.03 * scale_h),
        (bowl2_r * 0.92, bowl2_z + 0.05 * scale_h),
        (0.0, bowl2_z - 0.04 * scale_h),
    ]
    _add_lathe_o1(bm_bronze, center_xy, col_prof, segs=24, mat_idx=0)

    finial_top_z = base_z + rim_h * 4.55
    finial_prof = [
        (bowl2_r * 0.30, bowl2_z - 0.02 * scale_h),
        (bowl2_r * 0.18, bowl2_z + rim_h * 0.45),
        (bowl2_r * 0.26, bowl2_z + rim_h * 0.65),
        (bowl2_r * 0.09, finial_top_z - 0.12 * scale_h),
        (bowl2_r * 0.13, finial_top_z),
        (0.0, finial_top_z + 0.04 * scale_h),
    ]
    _add_lathe_o1(bm_bronze, center_xy, finial_prof, segs=18, mat_idx=0)
    obj_bronze = finalize_bmesh(bm_bronze, f"{name}_BronzeTiers", mat_bronze, col, smooth=True)

    # 3. Basin water surface (mapped to Warp circular fountain normal sequence)
    bm_water = bmesh.new()
    _add_water_disc_o1(bm_water, (cx, cy, water_z), r_inner * 0.96, segs=36, radial_rings=5, mat_idx=0)
    _add_water_disc_o1(bm_water, (cx, cy, bowl1_z + 0.04 * scale_h), bowl1_r * 0.90, segs=28, radial_rings=3, mat_idx=0)
    obj_water = finalize_bmesh(bm_water, f"{name}_WaterSurface", mat_water, col, smooth=True)

    # 4. Parabolic running water jets + cascading overflow sheet curtains
    bm_streams = bmesh.new()
    jet_land_r = r_inner * 0.62
    for j in range(n_jets):
        ang = 2.0 * math.pi * j / float(n_jets)
        p_start = (
            cx + bowl2_r * 0.26 * math.cos(ang),
            cy + bowl2_r * 0.26 * math.sin(ang),
            finial_top_z - 0.05 * scale_h,
        )
        p_end = (
            cx + jet_land_r * math.cos(ang),
            cy + jet_land_r * math.sin(ang),
            water_z + 0.01,
        )
        _add_parabolic_stream_o1(
            bm_streams,
            p_start,
            p_end,
            apex_boost=0.52 * scale_h,
            r_start=0.032 * scale_h,
            r_end=0.058 * scale_h,
            steps=12,
            tube_segs=6,
            mat_idx=0,
        )

    # Vertical central plume jet from finial apex
    _add_parabolic_stream_o1(
        bm_streams,
        (cx, cy, finial_top_z),
        (cx, cy, finial_top_z + 0.72 * scale_h),
        apex_boost=0.08 * scale_h,
        r_start=0.042 * scale_h,
        r_end=0.075 * scale_h,
        steps=6,
        tube_segs=6,
        mat_idx=0,
    )

    # Overflow cascade curtains from bowl1 -> main basin, and bowl2 -> bowl1
    _add_cascade_curtain_o1(
        bm_streams,
        center_xy,
        r_top=bowl1_r * 0.99,
        z_top=bowl1_z + 0.05 * scale_h,
        r_bot=bowl1_r * 1.18,
        z_bot=water_z + 0.01,
        segs=28,
        v_steps=5,
        mat_idx=0,
    )
    _add_cascade_curtain_o1(
        bm_streams,
        center_xy,
        r_top=bowl2_r * 0.96,
        z_top=bowl2_z + 0.03 * scale_h,
        r_bot=bowl2_r * 1.24,
        z_bot=bowl1_z + 0.04 * scale_h,
        segs=20,
        v_steps=4,
        mat_idx=0,
    )
    obj_streams = finalize_bmesh(bm_streams, f"{name}_WaterStreams", mat_stream, col, smooth=True)

    # 5. Subtle animated mist/spray droplet rings at splash impact zones
    bm_mist = bmesh.new()
    _add_mist_ring_o1(bm_mist, (cx, cy, water_z), jet_land_r, count=24, drop_r=0.048 * scale_h)
    _add_mist_ring_o1(bm_mist, (cx, cy, water_z), bowl1_r * 1.18, count=18, drop_r=0.040 * scale_h)
    obj_mist = finalize_bmesh(bm_mist, f"{name}_MistSpray", mat_mist, col, smooth=True)

    # Gentle breathing animation on mist ring
    obj_mist.location = (0.0, 0.0, 0.0)
    obj_mist.keyframe_insert(data_path="location", index=2, frame=1)
    mid = max(2, total_frames // 2)
    obj_mist.location = (0.0, 0.0, 0.06 * scale_h)
    obj_mist.keyframe_insert(data_path="location", index=2, frame=mid)
    obj_mist.location = (0.0, 0.0, 0.0)
    obj_mist.keyframe_insert(data_path="location", index=2, frame=max(3, total_frames))

    return {
        "name": name,
        "center": [round(cx, 3), round(cy, 3), round(base_z, 3)],
        "water_z": round(water_z, 3),
        "finial_top_z": round(finial_top_z, 3),
        "outer_radius_m": round(r_outer, 3),
        "objects": [obj_stone.name, obj_bronze.name, obj_water.name, obj_streams.name, obj_mist.name],
    }


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------

def build_water_features_v4(
    ctx: dict[str, Any] | None = None,
    total_frames: int = 450,
    fps: int = 30,
    ripple_dir: str | Path | None = None,
    fountain_dir: str | Path | None = None,
    align: dict[str, Any] | None = None,
    city: dict[str, Any] | None = None,
    col: bpy.types.Collection | None = None,
    mats: dict[str, bpy.types.Material] | None = None,
) -> dict[str, Any]:
    """Build v4 tiered fountains, animated running water, and wire Warp puddle/fountain normals.

    Accepts either a `ctx` dictionary (keys: `align`, `city`, `col`, `mats`) or explicit keyword
    arguments, or no arguments at all (loads `gis_alignment.json` / `stora_torget_city.json`).
    """
    _ = fps
    _ = mats
    ctx = ctx or {}

    if align is None:
        align = ctx.get("align")
    if align is None:
        align = json.loads(DEFAULT_ALIGN_JSON.read_text(encoding="utf-8"))

    if city is None:
        city = ctx.get("city")
    if city is None and DEFAULT_CITY_JSON.is_file():
        city = json.loads(DEFAULT_CITY_JSON.read_text(encoding="utf-8"))
    if city is None:
        city = {}

    if col is None:
        col = ctx.get("col")
    if col is None:
        col = bpy.data.collections.get("Water_Features_V4")
        if col is None:
            col = bpy.data.collections.new("Water_Features_V4")
            bpy.context.scene.collection.children.link(col)

    r_dir = Path(ripple_dir) if ripple_dir is not None else DEFAULT_RIPPLE_DIR
    f_dir = Path(fountain_dir) if fountain_dir is not None else DEFAULT_FOUNTAIN_DIR

    # Derive Stadshusparken & Vängåvan stone ring centers identically to plaza_and_parks.py
    st_pts = [xy_to_uv(t["pos"][0], t["pos"][1], align) for t in city.get("trees", [])]
    sh_trees = [p for p in st_pts if -35.0 <= p[0] <= 35.0 and -155.0 <= p[1] <= -95.0]
    van_trees = [p for p in st_pts if 100.0 <= p[0] <= 155.0 and -40.0 <= p[1] <= 40.0]

    sh_u = sum(p[0] for p in sh_trees) / len(sh_trees) if sh_trees else -2.0
    sh_v = sum(p[1] for p in sh_trees) / len(sh_trees) if sh_trees else -120.0
    van_u = sum(p[0] for p in van_trees) / len(van_trees) if van_trees else 124.0
    van_v = sum(p[1] for p in van_trees) / len(van_trees) if van_trees else 4.0

    sh_xy = uv_to_xy(sh_u, sh_v, align)
    van_xy = uv_to_xy(van_u, van_v, align)

    # Hero plaza low sculpted rain-basin fountain: st(20.0, -6.5)
    # ~21 m east-southeast of Gustav II Adolf, clear of octagonal ring (r=11.2), lamps & benches,
    # and well inside the 26–27 m camera orbit.
    sx_st, sy_st = float(align["statue_pos"][0]), float(align["statue_pos"][1])
    su, sv = xy_to_uv(sx_st, sy_st, align)
    hero_xy = uv_to_xy(su + 20.0, sv - 6.5, align)

    mat_stone = _make_fountain_stone_mat("Mat_FountainGranite_V4")
    mat_bronze = _make_fountain_bronze_mat("Mat_FountainBronze_V4")
    mat_water, fountain_warp_wired = _make_fountain_water_mat("Mat_FountainWater_V4", f_dir, total_frames)
    mat_stream = _make_flowing_stream_mat("Mat_FountainStream_V4", total_frames)
    mat_mist = _make_mist_mat("Mat_FountainMist_V4")

    fountains = [
        _build_single_fountain(
            name="Fountain_StoraTorget_Hero",
            center_xy=hero_xy,
            base_z=0.02,
            scale_r=3.25,
            scale_h=1.0,
            col=col,
            mat_stone=mat_stone,
            mat_bronze=mat_bronze,
            mat_water=mat_water,
            mat_stream=mat_stream,
            mat_mist=mat_mist,
            total_frames=total_frames,
            n_jets=6,
        ),
        _build_single_fountain(
            name="Fountain_Stadshusparken",
            center_xy=sh_xy,
            base_z=0.10,
            scale_r=5.20,
            scale_h=1.62,
            col=col,
            mat_stone=mat_stone,
            mat_bronze=mat_bronze,
            mat_water=mat_water,
            mat_stream=mat_stream,
            mat_mist=mat_mist,
            total_frames=total_frames,
            n_jets=6,
        ),
        _build_single_fountain(
            name="Fountain_Vangavan",
            center_xy=van_xy,
            base_z=0.10,
            scale_r=5.40,
            scale_h=1.68,
            col=col,
            mat_stone=mat_stone,
            mat_bronze=mat_bronze,
            mat_water=mat_water,
            mat_stream=mat_stream,
            mat_mist=mat_mist,
            total_frames=total_frames,
            n_jets=6,
        ),
    ]

    puddle_wiring = _wire_puddle_normals_into_materials(r_dir, total_frames=total_frames, tile_size_m=12.0)

    # Recommended hero closeup camera looking slightly down across water ripples & bronze tiers
    hx, hy = hero_xy
    ux, uy = float(align["u_east"][0]), float(align["u_east"][1])
    vx, vy = float(align["v_north"][0]), float(align["v_north"][1])
    cam_pos = (hx + ux * 6.8 - vx * 6.2, hy + uy * 6.8 - vy * 6.2, 2.35)
    cam_tgt = (hx, hy, 1.05)

    meta = {
        "fountains": fountains,
        "hero_fountain_pos": [round(hx, 3), round(hy, 3), 0.02],
        "recommended_closeup_cam": {
            "location": [round(cam_pos[0], 3), round(cam_pos[1], 3), round(cam_pos[2], 3)],
            "target": [round(cam_tgt[0], 3), round(cam_tgt[1], 3), round(cam_tgt[2], 3)],
            "lens_mm": 32.0,
        },
        "fountain_warp_wired": fountain_warp_wired,
        "puddle_warp_wired": puddle_wiring,
    }
    print(f"[water_v4] Built {len(fountains)} fountains. Hero pos={meta['hero_fountain_pos']}")
    return meta
