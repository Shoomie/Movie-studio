#!/usr/bin/env python3
"""360-degree Gustav II Adolf Statue builder for Sundsvall Stora Torget v2.

Exports:
    build_statue_gustav_adolf(city, align, col, mats) -> list[bpy.types.Object]

Real-world facts & photo verification (`02b_stora_torget_statue.jpg`):
  - Sculptor: Harald Sörensen-Ringi (unveiled 1911).
  - Location: Exact OSM landmark `node/922490981` in Stora Torget (~(-3.033, -0.957)).
  - Facing direction: East (along Stora Torget's east axis `u_east`, toward Vängåvan).
  - Pedestal: Warm pinkish-tan rose granite with:
      * Wide beveled base slab & tall square plinth block (with block joint seams)
      * Molded cyma/ogee transition with carved vertical S-scroll reed band
      * Tapered die with raised relief monogram `G [crown] II A / Stadens / Grundläggare / 1621`
        on the front (east) face and recessed framed panels on the sides/back
      * Necking molding with dentils/scrolls
      * Sweeping laurel/oak-leaf garlands (festoons) between corner bosses on all 4 faces
      * Greek-key / meander wave molding directly under the flat beveled cap slab
  - Bronze plinth: Low rectangular verdigris-patinated bronze block.
  - Statue (~3.45 m tall figure, ~7.8 m total monument height):
      * Contrapposto stance: right leg slightly forward & straighter, left leg slightly back
      * 17th-century low buckled/laced shoes & close-fitting tall boots with knee cuffs/garters
      * Puffy pleated breeches (pluderhose)
      * Long-skirted buttoned doublet with angled waist belt/sash & buckle
      * Wide flat turned-down 1620s lace collar (falling band) with throat bow/tassel
      * Heavy billowing Cavalier cloak draped from left shoulder with deep sinusoidal folds
      * Rear bronze cloak/support mass behind left leg dropping down to the plinth
      * Right arm hanging slightly outward with relaxed open gesturing hand
      * Left arm bent holding the unrolled 1621 royal town charter scroll
      * Rapier sword & scabbard angled subtly behind left hip
      * Bearded Vandyke face silhouette, upturned mustache, wavy shoulder-length hair
      * Broad-brimmed tilted Cavalier slouch hat with upturned right brim & plume

Auto-loader:
  If a reconstructed mesh exists in `refs/statue_recon/` (`.glb`, `.gltf`, `.spz`),
  it is automatically imported, scaled to real figure height (3.45 m), oriented east,
  and grounded cleanly on the bronze plinth top (`z = 4.35 m`).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable, Sequence

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

BASE_DIR = Path(__file__).resolve().parent.parent
RECON_DIR = BASE_DIR / "refs" / "statue_recon"

# Real-world monument vertical dimensions (meters)
PEDESTAL_CAP_TOP_Z = 4.16
BRONZE_PLINTH_TOP_Z = 4.35
FIGURE_TARGET_HEIGHT = 3.48  # Including hat crown


# ---------------------------------------------------------------------------
# O(1) bmesh geometry helpers (zero bmesh.ops in loops, zero global recalc)
# ---------------------------------------------------------------------------

def _new_bm() -> bmesh.types.BMesh:
    return bmesh.new()


def _finalize_bm(
    bm: bmesh.types.BMesh,
    name: str,
    mat: bpy.types.Material,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def _add_box(
    bm: bmesh.types.BMesh,
    center: Sequence[float],
    size: Sequence[float],
    rot_z: float = 0.0,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    bevel: float = 0.0,
    smooth: bool = False,
) -> None:
    """Fast O(1) box (optionally top/side beveled via inset tier) in local axes."""
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    rot = Euler((rot_x, rot_y, rot_z), "XYZ").to_matrix()
    c = Vector(center)

    if bevel <= 0.0:
        local = [
            Vector((-hx, -hy, -hz)),
            Vector((hx, -hy, -hz)),
            Vector((hx, hy, -hz)),
            Vector((-hx, hy, -hz)),
            Vector((-hx, -hy, hz)),
            Vector((hx, -hy, hz)),
            Vector((hx, hy, hz)),
            Vector((-hx, hy, hz)),
        ]
        vs = [bm.verts.new(c + rot @ p) for p in local]
        quads = [
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (1, 2, 6, 5),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
        ]
        for q in quads:
            f = bm.faces.new([vs[i] for i in q])
            f.smooth = smooth
        return

    b = min(bevel, hx * 0.35, hy * 0.35, hz * 0.35)
    rings = [
        (-hz, hx - b, hy - b),
        (-hz + b, hx, hy),
        (hz - b, hx, hy),
        (hz, hx - b, hy - b),
    ]
    ring_vs = []
    for rz, rx, ry in rings:
        pts = [
            Vector((-rx, -ry, rz)),
            Vector((rx, -ry, rz)),
            Vector((rx, ry, rz)),
            Vector((-rx, ry, rz)),
        ]
        ring_vs.append([bm.verts.new(c + rot @ p) for p in pts])

    for i in range(len(ring_vs) - 1):
        a, b_r = ring_vs[i], ring_vs[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            f = bm.faces.new([a[k], a[kn], b_r[kn], b_r[k]])
            f.smooth = smooth
    f_bot = bm.faces.new(list(reversed(ring_vs[0])))
    f_bot.smooth = smooth
    f_top = bm.faces.new(ring_vs[-1])
    f_top.smooth = smooth


def _add_rect_loft(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    rot_z: float,
    sections: Sequence[tuple[float, float, float]],
    smooth: bool = False,
) -> None:
    """Loft a stack of (z, width_x, depth_y) centered rectangles with clean outward normals."""
    cx, cy = center_xy
    cs, sn = math.cos(rot_z), math.sin(rot_z)
    rings = []
    for z, wx, wy in sections:
        hx, hy = wx * 0.5, wy * 0.5
        pts = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
        ring = []
        for px, py in pts:
            vx = cx + px * cs - py * sn
            vy = cy + px * sn + py * cs
            ring.append(bm.verts.new((vx, vy, z)))
        rings.append(ring)

    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            f = bm.faces.new([a[k], a[kn], b[kn], b[k]])
            f.smooth = smooth
    bm.faces.new(list(reversed(rings[0]))).smooth = smooth
    bm.faces.new(rings[-1]).smooth = smooth


def _add_loft_rings(
    bm: bmesh.types.BMesh,
    rings_pts: Sequence[Sequence[Vector]],
    cap_bottom: bool = True,
    cap_top: bool = True,
    smooth: bool = True,
    closed: bool = True,
) -> None:
    """O(1) multi-ring loft builder with smooth shading and optional caps."""
    if len(rings_pts) < 2:
        return
    n = len(rings_pts[0])
    v_rings = [[bm.verts.new(p) for p in ring] for ring in rings_pts]

    for i in range(len(v_rings) - 1):
        a, b = v_rings[i], v_rings[i + 1]
        limit = n if closed else n - 1
        for k in range(limit):
            kn = (k + 1) % n
            try:
                f = bm.faces.new([a[k], a[kn], b[kn], b[k]])
                f.smooth = smooth
            except ValueError:
                pass

    if closed and cap_bottom and n >= 3:
        bc = sum(rings_pts[0], Vector((0, 0, 0))) / n
        vb = bm.verts.new(bc)
        for k in range(n):
            kn = (k + 1) % n
            try:
                f = bm.faces.new([v_rings[0][kn], v_rings[0][k], vb])
                f.smooth = smooth
            except ValueError:
                pass
    if closed and cap_top and n >= 3:
        tc = sum(rings_pts[-1], Vector((0, 0, 0))) / n
        vt = bm.verts.new(tc)
        for k in range(n):
            kn = (k + 1) % n
            try:
                f = bm.faces.new([v_rings[-1][k], v_rings[-1][kn], vt])
                f.smooth = smooth
            except ValueError:
                pass


def _add_tube(
    bm: bmesh.types.BMesh,
    stations: Sequence[tuple[Vector, float, float]],
    segs: int = 16,
    ref_dir: Vector | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
    smooth: bool = True,
) -> None:
    """Sweep an elliptical cross-section along a 3D spine of (center, rx, ry) stations."""
    if len(stations) < 2:
        return
    if ref_dir is None:
        ref_dir = Vector((1.0, 0.0, 0.0))

    rings: list[list[Vector]] = []
    prev_n = None
    for i, (pt, rx, ry) in enumerate(stations):
        if i == 0:
            tang = (stations[1][0] - pt).normalized()
        elif i == len(stations) - 1:
            tang = (pt - stations[i - 1][0]).normalized()
        else:
            tang = (stations[i + 1][0] - stations[i - 1][0]).normalized()
        if tang.length < 1e-6:
            tang = Vector((0.0, 0.0, 1.0))

        # Parallel-transport style stable frame to avoid twisting
        if prev_n is None:
            cand = ref_dir
            if abs(tang.dot(cand)) > 0.92:
                cand = Vector((0.0, 1.0, 0.0))
            n_vec = (cand - tang * tang.dot(cand)).normalized()
        else:
            n_vec = prev_n - tang * tang.dot(prev_n)
            if n_vec.length < 1e-5:
                cand = Vector((0.0, 1.0, 0.0)) if abs(tang.x) > 0.8 else Vector((1.0, 0.0, 0.0))
                n_vec = (cand - tang * tang.dot(cand)).normalized()
            else:
                n_vec.normalize()
        prev_n = n_vec
        b_vec = tang.cross(n_vec).normalized()

        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            p = pt + n_vec * (math.cos(a) * rx) + b_vec * (math.sin(a) * ry)
            ring.append(p)
        rings.append(ring)

    _add_loft_rings(bm, rings, cap_bottom=cap_bottom, cap_top=cap_top, smooth=smooth, closed=True)


def _add_ellipsoid(
    bm: bmesh.types.BMesh,
    center: Vector,
    radii: tuple[float, float, float],
    rot: Matrix | None = None,
    segs: int = 16,
    rings_n: int = 10,
    smooth: bool = True,
) -> None:
    rx, ry, rz = radii
    if rot is None:
        rot = Matrix.Identity(3)
    rings_pts: list[list[Vector]] = []
    for ri in range(1, rings_n):
        phi = -math.pi * 0.5 + math.pi * ri / rings_n
        cp, sp = math.cos(phi), math.sin(phi)
        ring = []
        for s in range(segs):
            th = 2.0 * math.pi * s / segs
            local = Vector((rx * cp * math.cos(th), ry * cp * math.sin(th), rz * sp))
            ring.append(center + rot @ local)
        rings_pts.append(ring)
    _add_loft_rings(bm, rings_pts, cap_bottom=True, cap_top=True, smooth=smooth, closed=True)


# ---------------------------------------------------------------------------
# Dedicated museum-quality procedural shaders (rose granite + verdigris bronze)
# ---------------------------------------------------------------------------

def _get_or_create_rose_granite_mat(name: str = "StatueGranite_Rose") -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.68
    bsdf.inputs["Specular IOR Level"].default_value = 0.42
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")

    # Fine speckled granite grain (warm pinkish-tan Bohus/rose granite matching photo)
    n_fine = nt.nodes.new("ShaderNodeTexNoise")
    n_fine.inputs["Scale"].default_value = 42.0
    n_fine.inputs["Detail"].default_value = 10.0
    n_fine.inputs["Roughness"].default_value = 0.72
    nt.links.new(tc.outputs["Object"], n_fine.inputs["Vector"])

    # Macro weathering blotches
    n_macro = nt.nodes.new("ShaderNodeTexNoise")
    n_macro.inputs["Scale"].default_value = 1.8
    n_macro.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], n_macro.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    elts = ramp.color_ramp.elements
    elts[0].position = 0.22
    elts[0].color = (0.28, 0.21, 0.18, 1.0)  # biotite/dark speck
    elts[1].position = 0.78
    elts[1].color = (0.58, 0.45, 0.39, 1.0)  # warm rose quartz
    mid = ramp.color_ramp.elements.new(0.50)
    mid.color = (0.45, 0.34, 0.30, 1.0)
    nt.links.new(n_fine.outputs["Fac"], ramp.inputs["Fac"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 0.28
    nt.links.new(ramp.outputs["Color"], mix.inputs["A"])
    ramp_m = nt.nodes.new("ShaderNodeValToRGB")
    ramp_m.color_ramp.elements[0].color = (0.68, 0.65, 0.62, 1.0)
    ramp_m.color_ramp.elements[1].color = (1.0, 0.98, 0.95, 1.0)
    nt.links.new(n_macro.outputs["Fac"], ramp_m.inputs["Fac"])
    nt.links.new(ramp_m.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.008
    nt.links.new(n_fine.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _get_or_create_granite_carving_mat(name: str = "StatueGranite_Carving") -> bpy.types.Material:
    """Slightly lighter warm-carved granite for inscriptions, garlands, and moldings."""
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    m = _get_or_create_rose_granite_mat(name)
    # Slightly brighten base ramp for subtle relief readability
    for node in m.node_tree.nodes:
        if node.type == "VALTORGB" and len(node.color_ramp.elements) == 3:
            node.color_ramp.elements[0].color = (0.24, 0.18, 0.15, 1.0)
            node.color_ramp.elements[1].color = (0.39, 0.30, 0.26, 1.0)
            node.color_ramp.elements[2].color = (0.51, 0.40, 0.35, 1.0)
        elif node.type == "BSDF_PRINCIPLED":
            node.inputs["Roughness"].default_value = 0.74
    return m


def _get_or_create_patina_bronze_mat(name: str = "StatueBronze_Patina") -> bpy.types.Material:
    """Rich weathered bronze with dark olive recesses & teal-green verdigris highlights."""
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Specular IOR Level"].default_value = 0.55
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep_n = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geom.outputs["Normal"], sep_n.inputs["Vector"])

    # Noise for organic patina streaking & rain runoff
    n_patina = nt.nodes.new("ShaderNodeTexNoise")
    n_patina.inputs["Scale"].default_value = 3.8
    n_patina.inputs["Detail"].default_value = 8.0
    n_patina.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], n_patina.inputs["Vector"])

    n_micro = nt.nodes.new("ShaderNodeTexNoise")
    n_micro.inputs["Scale"].default_value = 28.0
    n_micro.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], n_micro.inputs["Vector"])

    # Combine upward normal + noise -> verdigris mask
    map_n = nt.nodes.new("ShaderNodeMapRange")
    map_n.inputs["From Min"].default_value = -0.35
    map_n.inputs["From Max"].default_value = 0.85
    map_n.inputs["To Min"].default_value = 0.0
    map_n.inputs["To Max"].default_value = 1.0
    nt.links.new(sep_n.outputs["Z"], map_n.inputs["Value"])

    mix_mask = nt.nodes.new("ShaderNodeMath")
    mix_mask.operation = "MULTIPLY"
    mix_mask.use_clamp = True
    nt.links.new(map_n.outputs["Result"], mix_mask.inputs[0])
    nt.links.new(n_patina.outputs["Fac"], mix_mask.inputs[1])

    ramp_mask = nt.nodes.new("ShaderNodeValToRGB")
    ramp_mask.color_ramp.elements[0].position = 0.14
    ramp_mask.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp_mask.color_ramp.elements[1].position = 0.62
    ramp_mask.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(mix_mask.outputs["Value"], ramp_mask.inputs["Fac"])

    # Base dark bronze vs teal-green verdigris oxidation
    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.inputs["A"].default_value = (0.085, 0.105, 0.095, 1.0)  # deep oxidized dark bronze
    mix_col.inputs["B"].default_value = (0.19, 0.34, 0.28, 1.0)    # Sundsvall verdigris teal-green
    nt.links.new(ramp_mask.outputs["Color"], mix_col.inputs["Factor"])
    nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

    # Verdigris is more matte/chalky; dark bronze is slightly more metallic
    mix_met = nt.nodes.new("ShaderNodeMix")
    mix_met.data_type = "FLOAT"
    mix_met.inputs["A"].default_value = 0.86
    mix_met.inputs["B"].default_value = 0.42
    nt.links.new(ramp_mask.outputs["Color"], mix_met.inputs["Factor"])
    nt.links.new(mix_met.outputs["Result"], bsdf.inputs["Metallic"])

    mix_rgh = nt.nodes.new("ShaderNodeMix")
    mix_rgh.data_type = "FLOAT"
    mix_rgh.inputs["A"].default_value = 0.36
    mix_rgh.inputs["B"].default_value = 0.66
    nt.links.new(ramp_mask.outputs["Color"], mix_rgh.inputs["Factor"])
    nt.links.new(mix_rgh.outputs["Result"], bsdf.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.14
    bump.inputs["Distance"].default_value = 0.004
    nt.links.new(n_micro.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _get_or_create_dark_bronze_mat(name: str = "StatueBronze_Dark") -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.06, 0.075, 0.068, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.88
        bsdf.inputs["Roughness"].default_value = 0.32
    return m


# ---------------------------------------------------------------------------
# Alignment resolution
# ---------------------------------------------------------------------------

def _resolve_position_and_facing(city: dict, align: dict | None) -> tuple[tuple[float, float], float]:
    """Return exact ((x, y), facing_rad) facing East along Stora Torget's real OSM grid."""
    pos_xy = None
    facing_rad = 0.0

    if align:
        sp = align.get("statue_pos")
        if isinstance(sp, (list, tuple)) and len(sp) >= 2:
            pos_xy = (float(sp[0]), float(sp[1]))
        u_east = align.get("u_east")
        if isinstance(u_east, (list, tuple)) and len(u_east) >= 2:
            facing_rad = math.atan2(float(u_east[1]), float(u_east[0]))
        elif "azimuth_rad" in align:
            facing_rad = float(align["azimuth_rad"])

    if pos_xy is None:
        for lm in city.get("landmarks", []):
            if lm.get("memorial") == "statue" or "gustav" in lm.get("name", "").lower():
                pos_xy = (float(lm["pos"][0]), float(lm["pos"][1]))
                break
    if pos_xy is None:
        pos_xy = (-3.033, -0.957)

    return pos_xy, facing_rad


# ---------------------------------------------------------------------------
# Pedestal builder (photo-faithful to 02b_stora_torget_statue.jpg)
# ---------------------------------------------------------------------------

def _build_pedestal_inscription_text(
    x: float,
    y: float,
    facing_rad: float,
    col: bpy.types.Collection,
    mat: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Create crisp raised 3D granite relief inscription: G [crown] II A / Stadens / Grundläggare / 1621."""
    fwd = Vector((math.cos(facing_rad), math.sin(facing_rad), 0.0))
    # Anatomical right = fwd x up -> south when facing east
    right_vec = Vector((fwd.y, -fwd.x, 0.0))

    # Tapered die front face slope: at z=1.38 half-width=0.93, at z=3.30 half-width=0.83
    def die_front_x(z: float) -> float:
        t = (z - 1.38) / (3.30 - 1.38)
        return 0.93 + (0.83 - 0.93) * max(0.0, min(1.0, t))

    tilt = math.atan2(0.93 - 0.83, 3.30 - 1.38)  # ~3.0° inward slope matching die

    # Build oriented frame whose local +X is viewer's right (-right_vec), local +Y is up-die, local +Z is outward (fwd)
    # Wait: verify! Viewing from east looking west: viewer's right is North (-right_vec = (0, +1, 0)).
    ex = -right_vec
    ez = fwd.normalized()
    ey = ez.cross(ex).normalized()  # +Z world
    rot_mat = Matrix((
        (ex.x, ey.x, ez.x),
        (ex.y, ey.y, ez.y),
        (ex.z, ey.z, ez.z),
    ))
    tilt_mat = Matrix.Rotation(-tilt, 3, "X")
    full_rot = (rot_mat @ tilt_mat).to_4x4()

    objs: list[bpy.types.Object] = []
    lines = [
        ("G  II  A", 2.72, 0.42, 0.064),
        ("Stadens", 2.27, 0.23, 0.044),
        ("Grundläggare", 2.02, 0.21, 0.044),
        ("1621", 1.80, 0.16, 0.040),
    ]
    for idx, (txt, z, size, extrude) in enumerate(lines):
        fc = bpy.data.curves.new(f"GustavInscription_{idx}", type="FONT")
        fc.body = txt
        fc.align_x = "CENTER"
        fc.align_y = "CENTER"
        fc.size = size
        fc.extrude = extrude
        fc.bevel_depth = 0.008
        fc.bevel_resolution = 2
        fc.space_character = 0.96 if idx == 0 else 1.00

        obj = bpy.data.objects.new(f"GustavStatue_Inscription_{idx}", fc)
        pos = Vector((x, y, z)) + fwd * (die_front_x(z) - 0.015)
        obj.matrix_world = Matrix.Translation(pos) @ full_rot
        obj.data.materials.append(mat)
        col.objects.link(obj)
        objs.append(obj)

    # Small royal crown relief nested above the "II" inside G II A
    bm_c = _new_bm()
    zc = 2.94
    fc_dist = die_front_x(zc) + 0.012
    c_origin = Vector((x, y, zc)) + fwd * fc_dist
    # Crown band
    _add_box(bm_c, c_origin, (0.04, 0.22, 0.055), rot_z=facing_rad, bevel=0.008)
    # 5 crown arches/points + central cross orb
    for i, off in enumerate((-0.09, -0.045, 0.0, 0.045, 0.09)):
        h = 0.12 if i == 2 else (0.09 if i in (1, 3) else 0.075)
        p = c_origin + right_vec * off + Vector((0.0, 0.0, 0.055))
        _add_box(bm_c, p, (0.036, 0.028, h), rot_z=facing_rad, bevel=0.006)
    _add_ellipsoid(bm_c, c_origin + Vector((0.0, 0.0, 0.145)), (0.024, 0.024, 0.026), segs=10, rings_n=6)
    objs.append(_finalize_bm(bm_c, "GustavStatue_CrownRelief", mat, col))
    return objs


def _build_pedestal(
    x: float,
    y: float,
    facing_rad: float,
    col: bpy.types.Collection,
    mat_granite: bpy.types.Material,
    mat_carving: bpy.types.Material,
    mat_bronze: bpy.types.Material,
) -> list[bpy.types.Object]:
    objs: list[bpy.types.Object] = []
    bm_ped = _new_bm()
    bm_carv = _new_bm()
    bm_brz = _new_bm()

    # Tier 1: Wide low beveled granite base slab (z = 0.00 .. 0.36)
    _add_rect_loft(bm_ped, (x, y), facing_rad, [
        (0.00, 3.68, 3.68),
        (0.28, 3.64, 3.64),
        (0.36, 3.46, 3.46),
    ])

    # Tier 2: Tall square plinth block (z = 0.36 .. 0.92)
    _add_rect_loft(bm_ped, (x, y), facing_rad, [
        (0.36, 2.68, 2.68),
        (0.88, 2.66, 2.66),
        (0.92, 2.60, 2.60),
    ])

    # Tier 3: Molded cyma/ogee transition with vertical scroll/reed frieze (z = 0.92 .. 1.38)
    _add_rect_loft(bm_ped, (x, y), facing_rad, [
        (0.92, 2.54, 2.54),
        (1.00, 2.44, 2.44),
        (1.16, 2.34, 2.34),  # vertical reed/scroll frieze face
        (1.24, 2.16, 2.16),
        (1.32, 1.96, 1.96),
        (1.38, 1.88, 1.88),
    ], smooth=False)

    # Tier 4: Tapered granite die (z = 1.38 .. 3.30)
    _add_rect_loft(bm_ped, (x, y), facing_rad, [
        (1.38, 1.86, 1.86),
        (3.30, 1.66, 1.66),
    ])

    # Tier 5: Necking & lower frieze molding (z = 3.30 .. 3.54)
    _add_rect_loft(bm_ped, (x, y), facing_rad, [
        (3.30, 1.70, 1.70),
        (3.36, 1.78, 1.78),
        (3.46, 1.78, 1.78),
        (3.54, 1.88, 1.88),
    ])

    # Tier 6: Sweeping cornice frieze supporting garlands & Greek-key meander (z = 3.54 .. 3.98)
    _add_rect_loft(bm_ped, (x, y), facing_rad, [
        (3.54, 1.90, 1.90),
        (3.72, 2.04, 2.04),
        (3.84, 2.20, 2.20),
        (3.98, 2.26, 2.26),
    ])

    # Tier 7: Flat beveled granite cap slab (z = 3.98 .. 4.16)
    _add_rect_loft(bm_ped, (x, y), facing_rad, [
        (3.98, 2.28, 2.28),
        (4.11, 2.26, 2.26),
        (4.16, 2.14, 2.14),
    ])

    # Subtle bronze plinth on top of granite cap (z = 4.16 .. 4.35)
    _add_rect_loft(bm_brz, (x, y), facing_rad, [
        (4.16, 1.82, 1.82),
        (4.21, 1.80, 1.80),
        (4.32, 1.74, 1.74),
        (4.35, 1.70, 1.70),
    ])

    # Carved relief details on all 4 faces:
    # 1) Lower S-scroll/reed bosses along z = 1.08
    # 2) Subtle corner rosette bosses & draped laurel festoon garlands (z = 3.50..3.76)
    # 3) Running Greek-key / meander molding band directly under cap (z = 3.86..3.95)
    for k in range(4):
        ang = facing_rad + k * (math.pi * 0.5)
        n = Vector((math.cos(ang), math.sin(ang), 0.0))
        t = Vector((-math.sin(ang), math.cos(ang), 0.0))

        # Vertical carved reed / scroll bosses on lower transition frieze
        for si in range(-3, 4):
            u = si * 0.30
            p = Vector((x, y, 1.08)) + n * 1.19 + t * u
            _add_box(bm_carv, p, (0.055, 0.13, 0.12), rot_z=ang, bevel=0.015, smooth=True)

        # Recessed decorative border bars on sides & back (front gets G II A inscription!)
        if k != 0:
            for side in (-0.66, 0.66):
                p = Vector((x, y, 2.34)) + n * 0.89 + t * side
                _add_box(bm_carv, p, (0.025, 0.055, 1.44), rot_z=ang, bevel=0.006)
            for zb in (1.62, 3.06):
                p = Vector((x, y, zb)) + n * 0.89
                _add_box(bm_carv, p, (0.025, 1.36, 0.055), rot_z=ang, bevel=0.006)

        # Necking dentil/scroll accents
        for di in range(-5, 6):
            u = di * 0.15
            p = Vector((x, y, 3.41)) + n * 0.90 + t * u
            _add_box(bm_carv, p, (0.035, 0.072, 0.07), rot_z=ang, bevel=0.008)

        # Sweeping laurel/oak-leaf garland festoon draped between corners
        swag_stations: list[tuple[Vector, float, float]] = []
        steps = 16
        for i in range(steps + 1):
            frac = i / steps  # 0..1
            u = -0.94 + 1.88 * frac
            sag = -0.25 * math.sin(math.pi * frac)  # catenary-like drape
            out_r = 1.02 + 0.05 * math.sin(math.pi * frac)
            # Thicker braided leaf cluster in the center, tapering toward corner ribbons
            rad = 0.068 + 0.058 * math.sin(math.pi * frac)
            p = Vector((x, y, 3.74 + sag)) + n * out_r + t * u
            swag_stations.append((p, rad * 0.85, rad))
        _add_tube(bm_carv, swag_stations, segs=10, ref_dir=n, smooth=True)

        # Small leaf-cluster ridges riding the garland curve
        for i in range(1, steps, 2):
            frac = i / steps
            u = -0.94 + 1.88 * frac
            sag = -0.25 * math.sin(math.pi * frac)
            p = Vector((x, y, 3.74 + sag - 0.01)) + n * 1.07 + t * u
            _add_ellipsoid(bm_carv, p, (0.065, 0.085, 0.065),
                           rot=Matrix.Rotation(ang, 3, "Z"), segs=8, rings_n=6, smooth=True)

        # Corner ribbon bow / boss rosette connecting neighboring garlands
        corner_ang = ang + math.pi * 0.25
        cn = Vector((math.cos(corner_ang), math.sin(corner_ang), 0.0))
        cp = Vector((x, y, 3.75)) + cn * 1.45
        _add_ellipsoid(bm_carv, cp, (0.11, 0.11, 0.12), segs=10, rings_n=7, smooth=True)

        # Greek-key / meander running scroll blocks directly under top cap (z = 3.89)
        for mi in range(-5, 6):
            u = mi * 0.185
            p = Vector((x, y, 3.89)) + n * 1.12 + t * u
            _add_box(bm_carv, p, (0.04, 0.115, 0.075), rot_z=ang, bevel=0.008)
            p2 = Vector((x, y, 3.855)) + n * 1.11 + t * (u + 0.09)
            _add_box(bm_carv, p2, (0.032, 0.072, 0.035), rot_z=ang, bevel=0.005)

    objs.append(_finalize_bm(bm_ped, "GustavStatue_Pedestal", mat_granite, col))
    objs.append(_finalize_bm(bm_carv, "GustavStatue_Carvings", mat_carving, col))
    objs.append(_finalize_bm(bm_brz, "GustavStatue_BronzePlinth", mat_bronze, col))
    objs.extend(_build_pedestal_inscription_text(x, y, facing_rad, col, mat_carving))
    return objs


# ---------------------------------------------------------------------------
# High-detail sculpted 3D bronze Gustav II Adolf figure (photo-faithful!)
# ---------------------------------------------------------------------------

def _build_bronze_figure(
    x: float,
    y: float,
    facing_rad: float,
    col: bpy.types.Collection,
    mat_bronze: bpy.types.Material,
    mat_dark: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build articulated 17th-century bronze king figure from 02b_stora_torget_statue.jpg.

    Local coordinate frame:
      f = forward (facing East along u_east)
      r = anatomical RIGHT (south when facing east; viewer's LEFT from front!)
      z = height above bronze plinth top (BRONZE_PLINTH_TOP_Z = 4.35 m)
    """
    fwd = Vector((math.cos(facing_rad), math.sin(facing_rad), 0.0))
    right = Vector((fwd.y, -fwd.x, 0.0))  # fwd x up -> anatomical right
    up = Vector((0.0, 0.0, 1.0))
    origin = Vector((x, y, BRONZE_PLINTH_TOP_Z))

    def P(f: float, r: float, z: float) -> Vector:
        return origin + fwd * f + right * r + up * z

    rot_face = Matrix((
        (fwd.x, right.x, up.x),
        (fwd.y, right.y, up.y),
        (fwd.z, right.z, up.z),
    ))

    bm = _new_bm()
    bm_d = _new_bm()

    # 1) RIGHT LEG (viewer's LEFT in front photo: slightly forward, straighter bearing leg)
    _add_tube(bm, [
        (P(0.11, 0.14, 0.04), 0.082, 0.072),   # ankle
        (P(0.10, 0.14, 0.24), 0.090, 0.082),   # lower calf
        (P(0.08, 0.15, 0.56), 0.118, 0.108),   # calf muscle swell
        (P(0.08, 0.15, 0.80), 0.102, 0.096),   # knee cuff bottom
        (P(0.07, 0.15, 0.90), 0.114, 0.108),   # knee boot/garter cuff
        (P(0.06, 0.16, 1.18), 0.168, 0.152),   # puffy breech mid-thigh
        (P(0.04, 0.15, 1.44), 0.180, 0.162),   # breech upper thigh
        (P(0.02, 0.11, 1.62), 0.165, 0.155),   # hip tuck under doublet
    ], segs=18, ref_dir=fwd, smooth=True)
    # Right boot/shoe + heel + rosette
    _add_tube(bm, [
        (P(0.06, 0.14, 0.05), 0.085, 0.072),
        (P(0.20, 0.16, 0.055), 0.072, 0.068),
        (P(0.32, 0.18, 0.042), 0.055, 0.060),
    ], segs=14, ref_dir=up, smooth=True)
    _add_ellipsoid(bm_d, P(0.14, 0.15, 0.105), (0.045, 0.045, 0.025), rot=rot_face, segs=10, rings_n=6)

    # 2) LEFT LEG (viewer's RIGHT in front photo: slightly back, relaxed bend)
    _add_tube(bm, [
        (P(-0.04, -0.15, 0.04), 0.080, 0.072),
        (P(-0.02, -0.15, 0.24), 0.088, 0.080),
        (P(0.00, -0.15, 0.56), 0.114, 0.105),
        (P(0.03, -0.16, 0.80), 0.100, 0.095),
        (P(0.03, -0.16, 0.90), 0.112, 0.106),
        (P(0.02, -0.17, 1.18), 0.166, 0.150),
        (P(0.01, -0.15, 1.44), 0.178, 0.160),
        (P(0.00, -0.11, 1.62), 0.165, 0.155),
    ], segs=18, ref_dir=fwd, smooth=True)
    # Left boot/shoe + rosette
    _add_tube(bm, [
        (P(-0.08, -0.14, 0.05), 0.085, 0.072),
        (P(0.06, -0.17, 0.055), 0.072, 0.068),
        (P(0.18, -0.20, 0.042), 0.055, 0.060),
    ], segs=14, ref_dir=up, smooth=True)
    _add_ellipsoid(bm_d, P(0.00, -0.16, 0.105), (0.045, 0.045, 0.025), rot=rot_face, segs=10, rings_n=6)

    # 3) DOUBLET / TUNIC SKIRT + TORSO (flared 1620s jerkin reaching mid-thigh!)
    _add_tube(bm, [
        (P(0.01, 0.0, 1.32), 0.255, 0.365),   # flared skirt bottom hem
        (P(0.02, 0.0, 1.54), 0.245, 0.340),   # mid skirt
        (P(0.01, 0.0, 1.76), 0.228, 0.295),   # lower waist
        (P(0.00, 0.0, 1.94), 0.218, 0.275),   # belted waist cinch
        (P(0.02, 0.0, 2.16), 0.238, 0.312),   # mid chest
        (P(0.03, 0.0, 2.38), 0.242, 0.345),   # upper chest
        (P(0.01, 0.0, 2.54), 0.210, 0.342),   # broad shoulders
        (P(0.00, 0.0, 2.66), 0.155, 0.245),   # collar base
    ], segs=24, ref_dir=fwd, smooth=True)

    # Angled waist belt / sash with subtle bulge + front buckle
    _add_tube(bm_d, [
        (P(0.00, 0.0, 1.88), 0.232, 0.292),
        (P(0.00, 0.0, 1.95), 0.238, 0.298),
        (P(0.00, 0.0, 2.02), 0.230, 0.290),
    ], segs=22, ref_dir=fwd, smooth=True)
    _add_box(bm_d, P(0.242, 0.01, 1.95), (0.045, 0.095, 0.088), rot_z=facing_rad, bevel=0.010, smooth=True)

    # Central doublet button row down chest
    for bi in range(8):
        bz = 1.98 + bi * 0.072
        bf = 0.222 + 0.020 * math.sin(math.pi * bi / 7.0)
        _add_ellipsoid(bm_d, P(bf, 0.0, bz), (0.022, 0.022, 0.022), segs=8, rings_n=6)

    # Diagonal chest bandolier / sash strap from right shoulder to left hip
    sash_pts = []
    for i in range(13):
        t = i / 12.0
        sz = 2.52 - 0.62 * t
        sr = 0.22 - 0.44 * t
        sf = 0.21 + 0.045 * math.sin(math.pi * t)
        sash_pts.append((P(sf, sr, sz), 0.022, 0.055))
    _add_tube(bm_d, sash_pts, segs=10, ref_dir=fwd, smooth=True)

    # 4) WIDE FLAT TURNED-DOWN 1620s LACE COLLAR (falling band) across shoulders!
    collar_rings: list[list[Vector]] = []
    c_segs = 28
    for tier, (z_off, r_f, r_r, drop) in enumerate([
        (2.70, 0.15, 0.15, 0.00),
        (2.66, 0.26, 0.34, 0.03),
        (2.58, 0.31, 0.44, 0.07),
        (2.50, 0.29, 0.46, 0.11),
    ]):
        ring = []
        for s in range(c_segs):
            a = 2.0 * math.pi * s / c_segs
            ca, sa = math.cos(a), math.sin(a)
            scallop = 0.020 * math.sin(10.0 * a) if tier >= 2 else 0.0
            front_dip = 0.050 * max(0.0, ca) ** 3
            ring.append(P(ca * (r_f + scallop), sa * (r_r + scallop), z_off - drop * 0.4 - front_dip))
        collar_rings.append(ring)
    _add_loft_rings(bm, collar_rings, cap_bottom=True, cap_top=True, smooth=True, closed=True)
    # Small tied tassel/bow at throat
    _add_ellipsoid(bm_d, P(0.265, 0.0, 2.57), (0.048, 0.060, 0.034), rot=rot_face, segs=10, rings_n=6)

    # 5) HEAVY BILLOWING CAVALIER CLOAK (sculpted sinusoidal drapery folds!)
    # Sweeps from left shoulder around back to right side down to z = 0.36..0.04
    cloak_rings: list[list[Vector]] = []
    cl_n = 26
    for row_z, rad_f, rad_r, back_shift, fold_amp in [
        (2.58, 0.18, 0.36, -0.06, 0.015),
        (2.36, 0.24, 0.42, -0.10, 0.032),
        (2.04, 0.28, 0.46, -0.15, 0.048),
        (1.68, 0.31, 0.50, -0.18, 0.062),
        (1.30, 0.33, 0.52, -0.20, 0.072),
        (0.92, 0.34, 0.52, -0.22, 0.074),
        (0.56, 0.34, 0.50, -0.24, 0.068),
        (0.32, 0.31, 0.45, -0.24, 0.055),
    ]:
        ring = []
        # Arc from just behind left chest around the back to behind right hip
        for i in range(cl_n):
            frac = i / (cl_n - 1)  # 0 (left side) -> 1 (right side)
            # Angle in (f, r): -1.25 rad (front-left) through pi (back) to +1.85 rad (side-right)
            ang = -math.pi * 0.42 - frac * (math.pi * 1.18)
            ca, sa = math.cos(ang), math.sin(ang)
            fold = fold_amp * math.sin(frac * math.pi * 7.0)
            p_outer = P(back_shift + ca * (rad_f + fold), sa * (rad_r + fold), row_z)
            ring.append(p_outer)
        cloak_rings.append(ring)
    # Give cloak real 3D thickness by mirroring inner surface slightly inward
    thick = 0.048
    thick_rings = []
    for r_idx, outer_ring in enumerate(cloak_rings):
        closed_ring = list(outer_ring)
        for p in reversed(outer_ring):
            # Shift slightly toward statue spine
            to_c = Vector((x - p.x, y - p.y, 0.0))
            if to_c.length > 1e-4:
                to_c.normalize()
            closed_ring.append(p + to_c * thick)
        thick_rings.append(closed_ring)
    _add_loft_rings(bm, thick_rings, cap_bottom=True, cap_top=True, smooth=True, closed=True)

    # Rear bronze support drapery mass behind LEFT leg (matches solid vertical dark mass in photo!)
    _add_tube(bm, [
        (P(-0.18, -0.34, 0.02), 0.26, 0.26),
        (P(-0.20, -0.34, 0.42), 0.24, 0.25),
        (P(-0.20, -0.33, 0.88), 0.22, 0.23),
        (P(-0.18, -0.30, 1.32), 0.20, 0.21),
        (P(-0.12, -0.26, 1.72), 0.19, 0.18),
    ], segs=16, ref_dir=fwd, smooth=True)

    # 6) RIGHT ARM (viewer's LEFT in photo: gently hanging down/outward, relaxed open hand)
    _add_tube(bm, [
        (P(0.02, 0.30, 2.48), 0.118, 0.118),   # shoulder puff
        (P(0.05, 0.38, 2.26), 0.105, 0.102),   # upper arm
        (P(0.08, 0.42, 2.04), 0.095, 0.092),   # elbow bend
        (P(0.16, 0.43, 1.84), 0.090, 0.086),   # forearm
        (P(0.22, 0.42, 1.66), 0.078, 0.074),   # flared sleeve cuff
        (P(0.24, 0.41, 1.62), 0.062, 0.056),   # wrist
    ], segs=14, ref_dir=fwd, smooth=True)
    # Right hand (open relaxed palm)
    _add_ellipsoid(bm, P(0.26, 0.40, 1.54), (0.048, 0.064, 0.078), rot=rot_face, segs=10, rings_n=7)
    _add_ellipsoid(bm, P(0.28, 0.36, 1.48), (0.024, 0.036, 0.042), rot=rot_face, segs=8, rings_n=6)

    # 7) LEFT ARM (viewer's RIGHT in photo: bent holding the unrolled 1621 royal charter scroll!)
    _add_tube(bm, [
        (P(0.02, -0.30, 2.48), 0.120, 0.120),  # left shoulder
        (P(0.06, -0.39, 2.24), 0.106, 0.102),  # upper arm
        (P(0.12, -0.39, 2.02), 0.096, 0.092),  # bent elbow
        (P(0.24, -0.30, 2.16), 0.088, 0.084),  # forearm rising across chest
        (P(0.29, -0.22, 2.26), 0.072, 0.068),  # wrist cuff
    ], segs=14, ref_dir=fwd, smooth=True)
    # Left hand clutching scroll
    _add_ellipsoid(bm, P(0.32, -0.20, 2.28), (0.054, 0.052, 0.056), rot=rot_face, segs=10, rings_n=7)

    # Unrolled 1621 royal charter scroll (curved sheet + top/bottom curled rolls, held snugly by left hand)
    scroll_rings = []
    for zi in range(7):
        t = zi / 6.0
        sz = 2.02 + 0.48 * t
        sf_base = 0.30 + 0.045 * math.sin(math.pi * t) + 0.03 * t
        ring = []
        for wi in range(6):
            u = -0.15 + 0.30 * (wi / 5.0)
            curl = 0.030 * (u / 0.15) ** 2
            ring.append(P(sf_base - curl, -0.22 + u, sz))
        for wi in range(5, -1, -1):
            u = -0.15 + 0.30 * (wi / 5.0)
            curl = 0.030 * (u / 0.15) ** 2
            ring.append(P(sf_base - curl - 0.024, -0.22 + u, sz))
        scroll_rings.append(ring)
    _add_loft_rings(bm, scroll_rings, cap_bottom=True, cap_top=True, smooth=True, closed=True)
    # Top rolled scroll lip
    _add_tube(bm, [
        (P(0.32, -0.37, 2.50), 0.028, 0.028),
        (P(0.35, -0.22, 2.51), 0.030, 0.030),
        (P(0.32, -0.07, 2.50), 0.028, 0.028),
    ], segs=10, ref_dir=fwd, smooth=True)

    # 8) RAPIER SWORD & SCABBARD peeking out behind left hip/cloak
    _add_tube(bm_d, [
        (P(-0.22, -0.34, 1.88), 0.022, 0.018),
        (P(-0.46, -0.44, 1.24), 0.018, 0.014),
        (P(-0.62, -0.50, 0.80), 0.012, 0.010),
    ], segs=8, ref_dir=fwd, smooth=True)
    _add_ellipsoid(bm_d, P(-0.18, -0.32, 1.98), (0.045, 0.045, 0.035), segs=8, rings_n=6)

    # 9) HEAD, NECK, BEARD, MUSTACHE, NOSE, WAVY HAIR (turned ~14° to his LEFT!)
    head_yaw = -math.radians(14.0)  # negative r = toward his left (viewer's right)
    rot_head = rot_face @ Matrix.Rotation(head_yaw, 3, "Z")

    def HP(f: float, r: float, z: float) -> Vector:
        return P(0.02, 0.0, 2.94) + rot_head @ Vector((f, r, z))

    # Neck
    _add_tube(bm, [
        (P(0.01, 0.0, 2.66), 0.112, 0.108),
        (P(0.02, 0.0, 2.80), 0.098, 0.096),
    ], segs=14, ref_dir=fwd, smooth=True)

    # Sculpted cranium & face
    _add_ellipsoid(bm, HP(0.0, 0.0, 0.02), (0.165, 0.145, 0.195), rot=rot_head, segs=20, rings_n=12)
    # Brow ridge & cheekbones
    _add_ellipsoid(bm, HP(0.115, 0.0, 0.065), (0.055, 0.105, 0.036), rot=rot_head, segs=12, rings_n=6)
    # Prominent royal nose bridge
    _add_tube(bm, [
        (HP(0.145, 0.0, 0.055), 0.024, 0.022),
        (HP(0.188, 0.0, -0.005), 0.022, 0.020),
        (HP(0.168, 0.0, -0.028), 0.020, 0.022),
    ], segs=10, ref_dir=rot_head @ Vector((0, 0, 1)), smooth=True)
    # Upturned curved Cavalier mustache
    for side in (-1.0, 1.0):
        _add_tube(bm_d, [
            (HP(0.155, side * 0.012, -0.052), 0.018, 0.016),
            (HP(0.142, side * 0.056, -0.058), 0.016, 0.014),
            (HP(0.120, side * 0.088, -0.038), 0.011, 0.010),
        ], segs=8, ref_dir=rot_head @ Vector((1, 0, 0)), smooth=True)
    # Pointed Vandyke goatee beard & chin
    _add_tube(bm_d, [
        (HP(0.132, 0.0, -0.088), 0.045, 0.058),
        (HP(0.148, 0.0, -0.142), 0.036, 0.044),
        (HP(0.140, 0.0, -0.195), 0.018, 0.022),
    ], segs=10, ref_dir=rot_head @ Vector((1, 0, 0)), smooth=True)
    # Wavy shoulder-length hair tucked beneath hat brim around back & sides
    for side in (-1.0, 1.0):
        _add_tube(bm, [
            (HP(-0.04, side * 0.135, 0.08), 0.055, 0.052),
            (HP(-0.06, side * 0.148, -0.05), 0.062, 0.056),
            (HP(-0.07, side * 0.140, -0.17), 0.052, 0.046),
        ], segs=10, ref_dir=rot_head @ Vector((1, 0, 0)), smooth=True)
    _add_ellipsoid(bm, HP(-0.115, 0.0, -0.04), (0.085, 0.145, 0.145), rot=rot_head, segs=12, rings_n=8)

    # 10) BROAD-BRIMMED TILTED CAVALIER SLOUCH HAT (iconic photo-matched silhouette!)
    # Sits lower & heavier, turned steeply UP on his RIGHT side (viewer's LEFT in photo!)
    hat_tilt = Matrix.Rotation(-math.radians(18.0), 3, "X") @ Matrix.Rotation(-math.radians(6.0), 3, "Y")
    rot_hat = rot_head @ hat_tilt
    hat_c = HP(-0.02, 0.0, 0.105)

    def HAT(lx: float, ly: float, lz: float) -> Vector:
        return hat_c + rot_hat @ Vector((lx, ly, lz))

    # Thick undulating broad hat brim curling steeply upward on right side (+ly)
    brim_rings = []
    hb_segs = 28
    for rad_s, thick_z in [(0.175, 0.038), (0.295, 0.032), (0.405, 0.026), (0.445, 0.020)]:
        outer = []
        for s in range(hb_segs):
            a = 2.0 * math.pi * s / hb_segs
            ca, sa = math.cos(a), math.sin(a)
            up_curl = 0.145 * max(0.0, sa) * ((rad_s / 0.445) ** 1.35)
            left_dip = -0.040 * max(0.0, -sa) * (rad_s / 0.445)
            front_dip = -0.028 * max(0.0, ca) * (rad_s / 0.445)
            outer.append(HAT(ca * rad_s * 0.96, sa * rad_s * 1.02, up_curl + left_dip + front_dip + thick_z))
        brim_rings.append(outer)
    for rad_s, thick_z in [(0.445, -0.018), (0.395, -0.022), (0.285, -0.024), (0.175, -0.026)]:
        under = []
        for s in range(hb_segs):
            a = 2.0 * math.pi * s / hb_segs
            ca, sa = math.cos(a), math.sin(a)
            up_curl = 0.145 * max(0.0, sa) * ((rad_s / 0.445) ** 1.35)
            left_dip = -0.040 * max(0.0, -sa) * (rad_s / 0.445)
            front_dip = -0.028 * max(0.0, ca) * (rad_s / 0.445)
            under.append(HAT(ca * rad_s * 0.96, sa * rad_s * 1.02, up_curl + left_dip + front_dip + thick_z))
        brim_rings.append(under)
    _add_loft_rings(bm, brim_rings, cap_bottom=False, cap_top=False, smooth=True, closed=True)

    # Rounded lower Cavalier hat crown (dome silhouette matching photo!)
    _add_tube(bm, [
        (HAT(0.0, 0.0, 0.01), 0.184, 0.176),
        (HAT(0.0, 0.0, 0.09), 0.182, 0.174),
        (HAT(-0.01, 0.0, 0.18), 0.168, 0.160),
        (HAT(-0.02, 0.0, 0.24), 0.132, 0.126),
        (HAT(-0.02, 0.0, 0.27), 0.072, 0.068),
    ], segs=22, ref_dir=rot_hat @ Vector((1, 0, 0)), smooth=True)

    # Hat band + sculpted feather plume sweeping back over right side
    _add_tube(bm_d, [
        (HAT(0.0, 0.0, 0.03), 0.184, 0.174),
        (HAT(0.0, 0.0, 0.07), 0.181, 0.171),
    ], segs=22, ref_dir=rot_hat @ Vector((1, 0, 0)), smooth=True)
    _add_tube(bm, [
        (HAT(-0.02, 0.16, 0.08), 0.042, 0.030),
        (HAT(-0.14, 0.23, 0.14), 0.055, 0.034),
        (HAT(-0.27, 0.20, 0.10), 0.048, 0.026),
        (HAT(-0.35, 0.14, 0.02), 0.022, 0.014),
    ], segs=10, ref_dir=rot_hat @ Vector((0, 0, 1)), smooth=True)

    return [
        _finalize_bm(bm, "GustavStatue_Bronze", mat_bronze, col),
        _finalize_bm(bm_d, "GustavStatue_BronzeDetail", mat_dark, col),
    ]


# ---------------------------------------------------------------------------
# Auto-loader for reconstructed 3D statue mesh from `refs/statue_recon/`
# ---------------------------------------------------------------------------

def _find_recon_asset() -> Path | None:
    if not RECON_DIR.is_dir():
        return None
    preferred = [
        RECON_DIR / "gustav_ii_adolf.glb",
        RECON_DIR / "gustav_ii_adolf.gltf",
        RECON_DIR / "gustav_ii_adolf.spz",
    ]
    for p in preferred:
        if p.is_file():
            return p
    for ext in ("*.glb", "*.gltf", "*.spz"):
        matches = sorted(RECON_DIR.glob(ext))
        if matches:
            return matches[0]
    return None


def _load_recon_mesh(
    asset_path: Path,
    x: float,
    y: float,
    facing_rad: float,
    col: bpy.types.Collection,
) -> list[bpy.types.Object]:
    """Import reconstructed `.glb`/`.gltf`/`.spz`, scale to real height, orient east, ground on plinth."""
    before = set(bpy.data.objects)
    suffix = asset_path.suffix.lower()

    if suffix in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(asset_path))
    elif suffix == ".spz":
        # Blender 5.3 native Gaussian Splat import (if available in this build)
        op = getattr(bpy.ops.wm, "gaussian_splat_import", None) or getattr(bpy.ops.import_scene, "spz", None)
        if op is None:
            print(f"[statue-3d] Found {asset_path.name} but no native .spz importer operator in this Blender build; falling back to sculpted mesh.")
            return []
        op(filepath=str(asset_path))
    else:
        return []

    imported = [obj for obj in bpy.data.objects if obj not in before]
    if not imported:
        return []

    # Link into target collection & compute world bounding box across mesh objects
    meshes = [o for o in imported if o.type == "MESH"]
    for o in imported:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)

    if not meshes:
        return imported

    bpy.context.view_layer.update()
    corners = [o.matrix_world @ Vector(corner) for o in meshes for corner in o.bound_box]
    min_x = min(v.x for v in corners)
    max_x = max(v.x for v in corners)
    min_y = min(v.y for v in corners)
    max_y = max(v.y for v in corners)
    min_z = min(v.z for v in corners)
    max_z = max(v.z for v in corners)
    height = max(max_z - min_z, 1e-4)

    scale_f = FIGURE_TARGET_HEIGHT / height
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)

    # Create a clean parent Empty at plinth center, orient east, scale & ground figure cleanly
    root = bpy.data.objects.new("GustavStatue_ReconRoot", None)
    root.location = (x, y, BRONZE_PLINTH_TOP_Z)
    root.rotation_euler = (0.0, 0.0, facing_rad)
    root.scale = (scale_f, scale_f, scale_f)
    col.objects.link(root)

    for o in imported:
        if o.parent is None:
            o.parent = root
            o.location = (o.location.x - cx, o.location.y - cy, o.location.z - min_z)

    print(f"[statue-3d] Auto-loaded reconstructed statue: {asset_path} (scaled {scale_f:.3f}x -> {FIGURE_TARGET_HEIGHT:.2f}m)")
    return [root, *imported]


# ---------------------------------------------------------------------------
# Public builder entry point
# ---------------------------------------------------------------------------

def build_statue_gustav_adolf(
    city: dict,
    align: dict | None,
    col: bpy.types.Collection,
    mats: dict | None = None,
) -> list[bpy.types.Object]:
    """Build Gustav II Adolf statue at exact OSM location facing East along `u_east`."""
    (x, y), facing_rad = _resolve_position_and_facing(city, align)

    mats = mats or {}
    mat_granite = mats.get("granite_pedestal_rose") or _get_or_create_rose_granite_mat()
    mat_carving = mats.get("granite_pedestal_carving") or _get_or_create_granite_carving_mat()
    mat_bronze = mats.get("bronze_statue_patina") or _get_or_create_patina_bronze_mat()
    mat_dark = mats.get("bronze_statue_dark") or _get_or_create_dark_bronze_mat()

    objs = _build_pedestal(x, y, facing_rad, col, mat_granite, mat_carving, mat_bronze)

    recon_asset = _find_recon_asset()
    if recon_asset is not None:
        recon_objs = _load_recon_mesh(recon_asset, x, y, facing_rad, col)
        if recon_objs:
            objs.extend(recon_objs)
            return objs

    objs.extend(_build_bronze_figure(x, y, facing_rad, col, mat_bronze, mat_dark))
    return objs
