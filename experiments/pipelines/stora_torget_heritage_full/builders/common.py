"""Shared O(1) bmesh geometry helpers and procedural PBR materials for Stora Torget v2.

RULES:
- NEVER use bmesh.ops.create_cube inside loops (O(N^2) in Blender).
- NEVER call bmesh.ops.recalc_face_normals on huge combined meshes.
- All primitives emit outward-oriented faces in O(1) using bm.verts.new / bm.faces.new.
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh
import bpy
from mathutils import Matrix, Vector


# ---------------------------------------------------------------------------
# Coordinate basis helpers (2D rotated street grid <-> world XY)
# ---------------------------------------------------------------------------

def uv_to_xy(u: float, v: float, align: dict) -> tuple[float, float]:
    ue = align["u_east"]
    vn = align["v_north"]
    return (u * ue[0] + v * vn[0], u * ue[1] + v * vn[1])


def xy_to_uv(x: float, y: float, align: dict) -> tuple[float, float]:
    ue = align["u_east"]
    vn = align["v_north"]
    return (x * ue[0] + y * ue[1], x * vn[0] + y * vn[1])


def signed_area(pts: Sequence[Sequence[float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i][0], pts[i][1]
        x2, y2 = pts[(i + 1) % n][0], pts[(i + 1) % n][1]
        a += x1 * y2 - x2 * y1
    return 0.5 * a


def ensure_ccw(pts: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
    out = [(float(p[0]), float(p[1])) for p in pts]
    if len(out) >= 3 and signed_area(out) < 0.0:
        out.reverse()
    return out


UV_LAYER_NAME = "UVMap"


def _get_uv_layer(bm: bmesh.types.BMesh):
    """Return or create the standard 'UVMap' loop layer in O(1)."""
    uv = bm.loops.layers.uv.get(UV_LAYER_NAME)
    if uv is None:
        uv = bm.loops.layers.uv.new(UV_LAYER_NAME)
    return uv


# ---------------------------------------------------------------------------
# O(1) bmesh primitives (ALWAYS outward-oriented normals + metric UVs!)
# ---------------------------------------------------------------------------

def add_box_o1(
    bm: bmesh.types.BMesh,
    center: Sequence[float],
    size: Sequence[float],
    rot_z: float = 0.0,
    mat_idx: int = 0,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
) -> None:
    """Insert an axis/Euler-oriented box in O(1) with outward normals and centered metric UVs."""
    cx, cy, cz = center[0], center[1], center[2]
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    m = (
        Matrix.Translation((cx, cy, cz))
        @ Matrix.Rotation(rot_z, 4, "Z")
        @ Matrix.Rotation(rot_y, 4, "Y")
        @ Matrix.Rotation(rot_x, 4, "X")
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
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
    uv_layer = _get_uv_layer(bm)
    faces_spec = (
        ((v[0], v[3], v[2], v[1]), ((-sx, -sy), (-sx, sy), (sx, sy), (sx, -sy))),   # bottom
        ((v[4], v[5], v[6], v[7]), ((-sx, -sy), (sx, -sy), (sx, sy), (-sx, sy))),   # top
        ((v[0], v[1], v[5], v[4]), ((-sx, -sz), (sx, -sz), (sx, sz), (-sx, sz))),   # -Y side
        ((v[1], v[2], v[6], v[5]), ((-sy, -sz), (sy, -sz), (sy, sz), (-sy, sz))),   # +X side
        ((v[2], v[3], v[7], v[6]), ((-sx, -sz), (sx, -sz), (sx, sz), (-sx, sz))),   # +Y side
        ((v[3], v[0], v[4], v[7]), ((-sy, -sz), (sy, -sz), (sy, sz), (-sy, sz))),   # -X side
    )
    for quad, uvs in faces_spec:
        f = bm.faces.new(quad)
        f.material_index = mat_idx
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv


def add_oriented_box_o1(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    p1: Sequence[float],
    z0: float,
    z1: float,
    thickness: float,
    outward_offset: float = 0.0,
    mat_idx: int = 0,
) -> None:
    """Insert a box spanning 2D segment p0 -> p1 between heights z0..z1.

    For CCW building polygons, the outward right-hand normal of edge p0->p1 is
    (dy/L, -dx/L). Positive outward_offset shifts the box center outward.
    """
    dx = float(p1[0]) - float(p0[0])
    dy = float(p1[1]) - float(p0[1])
    length = math.hypot(dx, dy)
    if length < 1e-5:
        return
    nx = dy / length
    ny = -dx / length
    mx = 0.5 * (float(p0[0]) + float(p1[0])) + nx * outward_offset
    my = 0.5 * (float(p0[1]) + float(p1[1])) + ny * outward_offset
    mz = 0.5 * (z0 + z1)
    yaw = math.atan2(dy, dx)
    add_box_o1(bm, (mx, my, mz), (length, thickness, z1 - z0), rot_z=yaw, mat_idx=mat_idx)


def add_quad_o1(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    p1: Sequence[float],
    p2: Sequence[float],
    p3: Sequence[float],
    mat_idx: int = 0,
) -> bmesh.types.BMFace:
    """Insert a single 3D quad face in O(1)."""
    vs = (
        bm.verts.new((float(p0[0]), float(p0[1]), float(p0[2]))),
        bm.verts.new((float(p1[0]), float(p1[1]), float(p1[2]))),
        bm.verts.new((float(p2[0]), float(p2[1]), float(p2[2]))),
        bm.verts.new((float(p3[0]), float(p3[1]), float(p3[2]))),
    )
    f = bm.faces.new(vs)
    f.material_index = mat_idx
    return f


def add_prism_o1(
    bm: bmesh.types.BMesh,
    pts_2d: Sequence[Sequence[float]],
    z0: float,
    z1: float,
    mat_idx: int = 0,
    cap_top: bool = True,
    cap_bottom: bool = False,
    uv_align: dict | None = None,
) -> None:
    """Extrude a 2D polygon cleanly from z0 to z1 with outward normals and metric UVs in O(N)."""
    pts = ensure_ccw(pts_2d)
    n = len(pts)
    if n < 3:
        return
    uv_layer = _get_uv_layer(bm)
    vb = [bm.verts.new((x, y, z0)) for x, y in pts]
    vt = [bm.verts.new((x, y, z1)) for x, y in pts]
    s_acc = 0.0
    for i in range(n):
        j = (i + 1) % n
        seg_len = math.hypot(pts[j][0] - pts[i][0], pts[j][1] - pts[i][1])
        f = bm.faces.new((vb[i], vb[j], vt[j], vt[i]))
        f.material_index = mat_idx
        side_uvs = ((s_acc, z0), (s_acc + seg_len, z0), (s_acc + seg_len, z1), (s_acc, z1))
        for loop, uv in zip(f.loops, side_uvs):
            loop[uv_layer].uv = uv
        s_acc += seg_len
    cap_uvs = [xy_to_uv(x, y, uv_align) if uv_align is not None else (x, y) for x, y in pts]
    if cap_top:
        try:
            ft = bm.faces.new(vt)
            ft.material_index = mat_idx
            for loop, uv in zip(ft.loops, cap_uvs):
                loop[uv_layer].uv = uv
        except ValueError:
            pass
    if cap_bottom:
        try:
            fb = bm.faces.new(list(reversed(vb)))
            fb.material_index = mat_idx
            for loop, uv in zip(fb.loops, reversed(cap_uvs)):
                loop[uv_layer].uv = uv
        except ValueError:
            pass


def add_cyl_o1(
    bm: bmesh.types.BMesh,
    center: Sequence[float],
    r1: float,
    r2: float,
    h: float,
    segs: int = 12,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    rot_z: float = 0.0,
    mat_idx: int = 0,
    cap: bool = True,
    uv_align: dict | None = None,
) -> None:
    """Insert a truncated cone / cylinder in O(segs) with outward normals and metric UVs."""
    m = (
        Matrix.Translation((center[0], center[1], center[2]))
        @ Matrix.Rotation(rot_z, 4, "Z")
        @ Matrix.Rotation(rot_y, 4, "Y")
        @ Matrix.Rotation(rot_x, 4, "X")
    )
    hz = h * 0.5
    uv_layer = _get_uv_layer(bm)
    local_bot = [
        (math.cos(2.0 * math.pi * i / segs) * r1, math.sin(2.0 * math.pi * i / segs) * r1, -hz)
        for i in range(segs)
    ]
    local_top = [
        (math.cos(2.0 * math.pi * i / segs) * r2, math.sin(2.0 * math.pi * i / segs) * r2, hz)
        for i in range(segs)
    ]
    bot = [bm.verts.new(m @ Vector(p)) for p in local_bot]
    top = [bm.verts.new(m @ Vector(p)) for p in local_top]
    circ = 2.0 * math.pi * max(1e-4, 0.5 * (r1 + r2))
    for i in range(segs):
        j = (i + 1) % segs
        u0 = (i / segs) * circ
        u1 = ((i + 1) / segs) * circ
        f = bm.faces.new((bot[i], bot[j], top[j], top[i]))
        f.material_index = mat_idx
        for loop, uv in zip(f.loops, ((u0, -hz), (u1, -hz), (u1, hz), (u0, hz))):
            loop[uv_layer].uv = uv
    if cap:
        if uv_align is not None:
            bot_uvs = [xy_to_uv(v.co.x, v.co.y, uv_align) for v in bot]
            top_uvs = [xy_to_uv(v.co.x, v.co.y, uv_align) for v in top]
        else:
            bot_uvs = [(p[0], p[1]) for p in local_bot]
            top_uvs = [(p[0], p[1]) for p in local_top]
        fb = bm.faces.new(list(reversed(bot)))
        fb.material_index = mat_idx
        for loop, uv in zip(fb.loops, reversed(bot_uvs)):
            loop[uv_layer].uv = uv
        ft = bm.faces.new(top)
        ft.material_index = mat_idx
        for loop, uv in zip(ft.loops, top_uvs):
            loop[uv_layer].uv = uv


def add_uv_sphere_o1(
    bm: bmesh.types.BMesh,
    center: Sequence[float],
    radii: Sequence[float],
    segs: int = 10,
    rings: int = 7,
    mat_idx: int = 0,
) -> None:
    """Insert an ellipsoid directly via verts/faces (avoids bmesh.ops overhead in big loops)."""
    cx, cy, cz = center[0], center[1], center[2]
    rx, ry, rz = radii[0], radii[1], radii[2]
    grid: list[list[bmesh.types.BMVert]] = []
    v_south = bm.verts.new((cx, cy, cz - rz))
    v_north = bm.verts.new((cx, cy, cz + rz))
    for ri in range(1, rings):
        phi = -0.5 * math.pi + math.pi * (ri / rings)
        cp = math.cos(phi)
        sp = math.sin(phi)
        row = []
        for si in range(segs):
            th = 2.0 * math.pi * (si / segs)
            row.append(bm.verts.new((cx + rx * cp * math.cos(th), cy + ry * cp * math.sin(th), cz + rz * sp)))
        grid.append(row)
    # South cap
    for si in range(segs):
        sn = (si + 1) % segs
        f = bm.faces.new((v_south, grid[0][sn], grid[0][si]))
        f.material_index = mat_idx
    # Middle bands
    for ri in range(len(grid) - 1):
        for si in range(segs):
            sn = (si + 1) % segs
            f = bm.faces.new((grid[ri][si], grid[ri][sn], grid[ri + 1][sn], grid[ri + 1][si]))
            f.material_index = mat_idx
    # North cap
    top_row = grid[-1]
    for si in range(segs):
        sn = (si + 1) % segs
        f = bm.faces.new((top_row[si], top_row[sn], v_north))
        f.material_index = mat_idx


def link_obj(obj: bpy.types.Object, col: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def finalize_bmesh(
    bm: bmesh.types.BMesh,
    name: str,
    mats: bpy.types.Material | Sequence[bpy.types.Material],
    col: bpy.types.Collection,
    smooth: bool = False,
) -> bpy.types.Object:
    """Convert bmesh directly to a Blender object without O(N^2) recalc_face_normals."""
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth and len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    obj = bpy.data.objects.new(name, mesh)
    if isinstance(mats, bpy.types.Material):
        obj.data.materials.append(mats)
    else:
        for m in mats:
            obj.data.materials.append(m)
    link_obj(obj, col)
    return obj


# ---------------------------------------------------------------------------
# Procedural PBR Material Library (individual bricks, ashlar, slate, granite)
# ---------------------------------------------------------------------------

def _make_running_brick_mat(
    name: str,
    c1: tuple[float, float, float],
    c2: tuple[float, float, float],
    mortar: tuple[float, float, float],
    brick_w: float = 0.28,
    row_h: float = 0.085,
    mortar_sz: float = 0.024,
    rough: float = 0.78,
    bump_str: float = 0.34,
    grime_fac: float = 0.22,
    use_world_uv: bool = True,
) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = rough
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    coord = tc.outputs["Object"]
    if use_world_uv:
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(coord, sep.inputs["Vector"])
        add_xy = nt.nodes.new("ShaderNodeMath")
        add_xy.operation = "ADD"
        nt.links.new(sep.outputs["X"], add_xy.inputs[0])
        nt.links.new(sep.outputs["Y"], add_xy.inputs[1])
        comb = nt.nodes.new("ShaderNodeCombineXYZ")
        nt.links.new(add_xy.outputs["Value"], comb.inputs["X"])
        nt.links.new(sep.outputs["Z"], comb.inputs["Y"])
        vec_in = comb.outputs["Vector"]
    else:
        vec_in = coord

    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset = 0.5
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Brick Width"].default_value = brick_w
    br.inputs["Row Height"].default_value = row_h
    br.inputs["Mortar Size"].default_value = mortar_sz
    br.inputs["Mortar Smooth"].default_value = 0.18
    br.inputs["Bias"].default_value = 0.0
    br.inputs["Color1"].default_value = (*c1, 1.0)
    br.inputs["Color2"].default_value = (*c2, 1.0)
    br.inputs["Mortar"].default_value = (*mortar, 1.0)
    nt.links.new(vec_in, br.inputs["Vector"])

    n_grime = nt.nodes.new("ShaderNodeTexNoise")
    n_grime.inputs["Scale"].default_value = 0.45
    n_grime.inputs["Detail"].default_value = 6.0
    nt.links.new(coord, n_grime.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (0.68, 0.65, 0.62, 1.0)
    ramp.color_ramp.elements[1].position = 0.80
    ramp.color_ramp.elements[1].color = (1.0, 0.98, 0.96, 1.0)
    nt.links.new(n_grime.outputs["Fac"], ramp.inputs["Fac"])

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.blend_type = "MULTIPLY"
    mix_col.inputs["Factor"].default_value = grime_fac
    nt.links.new(br.outputs["Color"], mix_col.inputs["A"])
    nt.links.new(ramp.outputs["Color"], mix_col.inputs["B"])
    nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

    n_micro = nt.nodes.new("ShaderNodeTexNoise")
    n_micro.inputs["Scale"].default_value = 18.0
    n_micro.inputs["Detail"].default_value = 5.0
    nt.links.new(coord, n_micro.inputs["Vector"])

    b_mix = nt.nodes.new("ShaderNodeMath")
    b_mix.operation = "MULTIPLY_ADD"
    b_mix.inputs[1].default_value = -1.0
    nt.links.new(br.outputs["Fac"], b_mix.inputs[0])
    nt.links.new(n_micro.outputs["Fac"], b_mix.inputs[2])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_str
    bump.inputs["Distance"].default_value = 0.025
    nt.links.new(b_mix.outputs["Value"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _build_puddle_and_ripple_nodes(
    nt: bpy.types.NodeTree,
    obj_coord: bpy.types.NodeSocket,
    puddle_scale: float = 0.095,
    ripple_strength: float = 0.16,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Create world-space puddle mask and animated RainTime concentric rain-ripple height.

    Returns (puddle_mask_socket, ripple_height_socket).
    Named nodes created:
      - `RainTime` (ShaderNodeValue) — keyframe this to animate expanding raindrop ripples.
      - `PuddleMask` (ShaderNodeMapRange) — 0.0 damp stone, 1.0 standing water.
    """
    n_puddle = nt.nodes.new("ShaderNodeTexNoise")
    n_puddle.name = "Noise_Puddle"
    n_puddle.inputs["Scale"].default_value = puddle_scale
    n_puddle.inputs["Detail"].default_value = 5.0
    n_puddle.inputs["Roughness"].default_value = 0.58
    nt.links.new(obj_coord, n_puddle.inputs["Vector"])

    n_puddle_det = nt.nodes.new("ShaderNodeTexNoise")
    n_puddle_det.name = "Noise_PuddleDetail"
    n_puddle_det.inputs["Scale"].default_value = puddle_scale * 3.7
    n_puddle_det.inputs["Detail"].default_value = 4.0
    n_puddle_det.inputs["Roughness"].default_value = 0.55
    nt.links.new(obj_coord, n_puddle_det.inputs["Vector"])

    mix_p = nt.nodes.new("ShaderNodeMix")
    mix_p.data_type = "FLOAT"
    mix_p.inputs["Factor"].default_value = 0.24
    nt.links.new(n_puddle.outputs["Fac"], mix_p.inputs["A"])
    nt.links.new(n_puddle_det.outputs["Fac"], mix_p.inputs["B"])

    puddle_mask = nt.nodes.new("ShaderNodeMapRange")
    puddle_mask.name = "PuddleMask"
    puddle_mask.label = "PuddleMask"
    puddle_mask.clamp = True
    puddle_mask.inputs["From Min"].default_value = 0.44
    puddle_mask.inputs["From Max"].default_value = 0.60
    puddle_mask.inputs["To Min"].default_value = 0.0
    puddle_mask.inputs["To Max"].default_value = 1.0
    nt.links.new(mix_p.outputs["Result"], puddle_mask.inputs["Value"])

    # Animated rain-ripple Value node (keyframe RainTime for moving raindrop rings)
    rain_time = nt.nodes.new("ShaderNodeValue")
    rain_time.name = "RainTime"
    rain_time.label = "RainTime"
    rain_time.outputs[0].default_value = 0.0

    def _ripple_layer(
        idx: int,
        scale: float,
        ring_freq: float,
        speed: float,
        phase_off: float,
        vec_offset: tuple[float, float, float],
    ) -> bpy.types.NodeSocket:
        v_map = nt.nodes.new("ShaderNodeMapping")
        v_map.inputs["Location"].default_value = vec_offset
        nt.links.new(obj_coord, v_map.inputs["Vector"])

        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.name = f"Voronoi_Ripple{idx}"
        vor.feature = "F1"
        vor.inputs["Scale"].default_value = scale
        vor.inputs["Randomness"].default_value = 0.92
        nt.links.new(v_map.outputs["Vector"], vor.inputs["Vector"])

        mul_d = nt.nodes.new("ShaderNodeMath")
        mul_d.operation = "MULTIPLY"
        mul_d.inputs[1].default_value = ring_freq
        nt.links.new(vor.outputs["Distance"], mul_d.inputs[0])

        mul_t = nt.nodes.new("ShaderNodeMath")
        mul_t.operation = "MULTIPLY_ADD"
        mul_t.inputs[1].default_value = speed
        mul_t.inputs[2].default_value = phase_off
        nt.links.new(rain_time.outputs[0], mul_t.inputs[0])

        sub_p = nt.nodes.new("ShaderNodeMath")
        sub_p.operation = "SUBTRACT"
        nt.links.new(mul_d.outputs["Value"], sub_p.inputs[0])
        nt.links.new(mul_t.outputs["Value"], sub_p.inputs[1])

        sin_n = nt.nodes.new("ShaderNodeMath")
        sin_n.operation = "SINE"
        nt.links.new(sub_p.outputs["Value"], sin_n.inputs[0])

        fade = nt.nodes.new("ShaderNodeMapRange")
        fade.clamp = True
        fade.inputs["From Min"].default_value = 0.03
        fade.inputs["From Max"].default_value = 0.42
        fade.inputs["To Min"].default_value = 1.0
        fade.inputs["To Max"].default_value = 0.0
        nt.links.new(vor.outputs["Distance"], fade.inputs["Value"])

        prod = nt.nodes.new("ShaderNodeMath")
        prod.operation = "MULTIPLY"
        nt.links.new(sin_n.outputs["Value"], prod.inputs[0])
        nt.links.new(fade.outputs["Result"], prod.inputs[1])
        return prod.outputs["Value"]

    r1 = _ripple_layer(1, scale=1.9, ring_freq=24.0, speed=6.2, phase_off=0.0, vec_offset=(0.0, 0.0, 0.0))
    r2 = _ripple_layer(2, scale=3.1, ring_freq=30.0, speed=7.8, phase_off=1.7, vec_offset=(13.7, 7.3, 0.0))

    sum_r = nt.nodes.new("ShaderNodeMath")
    sum_r.operation = "ADD"
    nt.links.new(r1, sum_r.inputs[0])
    nt.links.new(r2, sum_r.inputs[1])

    scale_r = nt.nodes.new("ShaderNodeMath")
    scale_r.operation = "MULTIPLY"
    scale_r.inputs[1].default_value = 0.5 * ripple_strength
    nt.links.new(sum_r.outputs["Value"], scale_r.inputs[0])

    masked_r = nt.nodes.new("ShaderNodeMath")
    masked_r.operation = "MULTIPLY"
    nt.links.new(scale_r.outputs["Value"], masked_r.inputs[0])
    nt.links.new(puddle_mask.outputs["Result"], masked_r.inputs[1])

    return puddle_mask.outputs["Result"], masked_r.outputs["Value"]


def _make_granite_paving_mat(
    name: str,
    c1: tuple[float, float, float],
    c2: tuple[float, float, float],
    mortar: tuple[float, float, float],
    tile_w: float = 0.42,
    tile_h: float = 0.24,
    rough_base: float = 0.48,
    bump_str: float = 0.30,
    storm_mode: bool = False,
    allow_puddles: bool = True,
) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    # Metric face-local / plaza-grid UVs align granite courses along every band & ring segment
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset = 0.5
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Brick Width"].default_value = tile_w
    br.inputs["Row Height"].default_value = tile_h
    br.inputs["Mortar Size"].default_value = 0.022
    br.inputs["Mortar Smooth"].default_value = 0.15
    br.inputs["Color1"].default_value = (*c1, 1.0)
    br.inputs["Color2"].default_value = (*c2, 1.0)
    br.inputs["Mortar"].default_value = (*mortar, 1.0)
    nt.links.new(tc.outputs["UV"], br.inputs["Vector"])

    n_sp = nt.nodes.new("ShaderNodeTexNoise")
    n_sp.inputs["Scale"].default_value = 26.0
    n_sp.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["UV"], n_sp.inputs["Vector"])

    mix_c = nt.nodes.new("ShaderNodeMix")
    mix_c.data_type = "RGBA"
    mix_c.blend_type = "MULTIPLY"
    mix_c.inputs["Factor"].default_value = 0.18
    nt.links.new(br.outputs["Color"], mix_c.inputs["A"])
    nt.links.new(n_sp.outputs["Color"], mix_c.inputs["B"])

    n_d = nt.nodes.new("ShaderNodeTexNoise")
    n_d.inputs["Scale"].default_value = 0.14
    n_d.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["Object"], n_d.inputs["Vector"])

    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "MULTIPLY"
    inv.inputs[1].default_value = -1.0
    nt.links.new(br.outputs["Fac"], inv.inputs[0])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.name = "Bump_Cobble"
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(inv.outputs["Value"], bump.inputs["Height"])

    if storm_mode and allow_puddles:
        puddle_mask, ripple_h = _build_puddle_and_ripple_nodes(nt, tc.outputs["Object"])

        # Darken wet stone albedo: damp granite outside puddles, darker submerged tone inside
        damp_mul = nt.nodes.new("ShaderNodeMapRange")
        damp_mul.clamp = True
        damp_mul.inputs["From Min"].default_value = 0.0
        damp_mul.inputs["From Max"].default_value = 1.0
        damp_mul.inputs["To Min"].default_value = 0.56
        damp_mul.inputs["To Max"].default_value = 0.36
        nt.links.new(puddle_mask, damp_mul.inputs["Value"])

        mix_wet = nt.nodes.new("ShaderNodeMix")
        mix_wet.data_type = "RGBA"
        mix_wet.blend_type = "MULTIPLY"
        mix_wet.inputs["Factor"].default_value = 1.0
        nt.links.new(mix_c.outputs["Result"], mix_wet.inputs["A"])
        nt.links.new(damp_mul.outputs["Result"], mix_wet.inputs["B"])
        nt.links.new(mix_wet.outputs["Result"], bsdf.inputs["Base Color"])

        # Damp granite roughness (0.22-0.36) -> puddle mirror roughness (0.02-0.05)
        mr_damp = nt.nodes.new("ShaderNodeMapRange")
        mr_damp.clamp = True
        mr_damp.inputs["From Min"].default_value = 0.28
        mr_damp.inputs["From Max"].default_value = 0.72
        mr_damp.inputs["To Min"].default_value = max(0.22, min(0.32, rough_base * 0.52))
        mr_damp.inputs["To Max"].default_value = min(0.36, max(0.28, rough_base * 0.76))
        nt.links.new(n_d.outputs["Fac"], mr_damp.inputs["Value"])

        mix_rough = nt.nodes.new("ShaderNodeMix")
        mix_rough.data_type = "FLOAT"
        mix_rough.inputs["B"].default_value = 0.025
        nt.links.new(puddle_mask, mix_rough.inputs["Factor"])
        nt.links.new(mr_damp.outputs["Result"], mix_rough.inputs["A"])
        nt.links.new(mix_rough.outputs["Result"], bsdf.inputs["Roughness"])

        # Coat sheen: 0.55 damp stone -> 0.96 standing puddle mirror reflections
        mr_cw = nt.nodes.new("ShaderNodeMapRange")
        mr_cw.clamp = True
        mr_cw.inputs["From Min"].default_value = 0.0
        mr_cw.inputs["From Max"].default_value = 1.0
        mr_cw.inputs["To Min"].default_value = 0.55
        mr_cw.inputs["To Max"].default_value = 0.96
        nt.links.new(puddle_mask, mr_cw.inputs["Value"])
        nt.links.new(mr_cw.outputs["Result"], bsdf.inputs["Coat Weight"])

        mr_cr = nt.nodes.new("ShaderNodeMapRange")
        mr_cr.clamp = True
        mr_cr.inputs["From Min"].default_value = 0.0
        mr_cr.inputs["From Max"].default_value = 1.0
        mr_cr.inputs["To Min"].default_value = 0.11
        mr_cr.inputs["To Max"].default_value = 0.018
        nt.links.new(puddle_mask, mr_cr.inputs["Value"])
        nt.links.new(mr_cr.outputs["Result"], bsdf.inputs["Coat Roughness"])

        # Attenuate stone joint bump under standing water
        mr_bs = nt.nodes.new("ShaderNodeMapRange")
        mr_bs.clamp = True
        mr_bs.inputs["From Min"].default_value = 0.0
        mr_bs.inputs["From Max"].default_value = 1.0
        mr_bs.inputs["To Min"].default_value = bump_str
        mr_bs.inputs["To Max"].default_value = bump_str * 0.08
        nt.links.new(puddle_mask, mr_bs.inputs["Value"])
        nt.links.new(mr_bs.outputs["Result"], bump.inputs["Strength"])

        # Concentric animated rain ripples inside puddles
        mr_rs = nt.nodes.new("ShaderNodeMapRange")
        mr_rs.clamp = True
        mr_rs.inputs["From Min"].default_value = 0.0
        mr_rs.inputs["From Max"].default_value = 1.0
        mr_rs.inputs["To Min"].default_value = 0.0
        mr_rs.inputs["To Max"].default_value = 0.24
        nt.links.new(puddle_mask, mr_rs.inputs["Value"])

        bump_rip = nt.nodes.new("ShaderNodeBump")
        bump_rip.name = "Bump_Ripples"
        bump_rip.inputs["Distance"].default_value = 0.008
        nt.links.new(mr_rs.outputs["Result"], bump_rip.inputs["Strength"])
        nt.links.new(ripple_h, bump_rip.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bump_rip.inputs["Normal"])
        nt.links.new(bump_rip.outputs["Normal"], bsdf.inputs["Normal"])
        if "Coat Normal" in bsdf.inputs:
            nt.links.new(bump_rip.outputs["Normal"], bsdf.inputs["Coat Normal"])
    elif storm_mode:
        # Wet vertical granite plinths (no horizontal standing-water puddles)
        mix_wet = nt.nodes.new("ShaderNodeMix")
        mix_wet.data_type = "RGBA"
        mix_wet.blend_type = "MULTIPLY"
        mix_wet.inputs["Factor"].default_value = 0.42
        nt.links.new(mix_c.outputs["Result"], mix_wet.inputs["A"])
        mix_wet.inputs["B"].default_value = (0.55, 0.56, 0.58, 1.0)
        nt.links.new(mix_wet.outputs["Result"], bsdf.inputs["Base Color"])

        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.inputs["From Min"].default_value = 0.30
        mr.inputs["From Max"].default_value = 0.72
        mr.inputs["To Min"].default_value = 0.24
        mr.inputs["To Max"].default_value = 0.42
        nt.links.new(n_d.outputs["Fac"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

        bsdf.inputs["Coat Weight"].default_value = 0.48
        bsdf.inputs["Coat Roughness"].default_value = 0.12
        bump.inputs["Strength"].default_value = bump_str
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        # Daylight mode with realistic dampness variation
        nt.links.new(mix_c.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Coat Weight"].default_value = 0.22
        bsdf.inputs["Coat Roughness"].default_value = 0.16
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.inputs["From Min"].default_value = 0.30
        mr.inputs["From Max"].default_value = 0.72
        mr.inputs["To Min"].default_value = max(0.14, rough_base - 0.22)
        mr.inputs["To Max"].default_value = min(0.85, rough_base + 0.16)
        nt.links.new(n_d.outputs["Fac"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
        bump.inputs["Strength"].default_value = bump_str
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _make_asphalt_mat(name: str, storm_mode: bool = False) -> bpy.types.Material:
    """Roadway asphalt with optional storm puddles, darkened wet albedo, and RainTime ripples."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    if not storm_mode:
        return _make_solid_mat(
            name, (0.14, 0.145, 0.155), rough=0.72, noise_var=0.14, noise_scale=4.5, bump_str=0.22,
        )
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    n_grain = nt.nodes.new("ShaderNodeTexNoise")
    n_grain.inputs["Scale"].default_value = 18.0
    n_grain.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], n_grain.inputs["Vector"])

    puddle_mask, ripple_h = _build_puddle_and_ripple_nodes(nt, tc.outputs["Object"], puddle_scale=0.075)

    mix_base = nt.nodes.new("ShaderNodeMix")
    mix_base.data_type = "RGBA"
    mix_base.inputs["A"].default_value = (0.062, 0.065, 0.072, 1.0)
    mix_base.inputs["B"].default_value = (0.030, 0.032, 0.036, 1.0)
    nt.links.new(puddle_mask, mix_base.inputs["Factor"])
    nt.links.new(mix_base.outputs["Result"], bsdf.inputs["Base Color"])

    mr_rough = nt.nodes.new("ShaderNodeMapRange")
    mr_rough.clamp = True
    mr_rough.inputs["From Min"].default_value = 0.0
    mr_rough.inputs["From Max"].default_value = 1.0
    mr_rough.inputs["To Min"].default_value = 0.30
    mr_rough.inputs["To Max"].default_value = 0.03
    nt.links.new(puddle_mask, mr_rough.inputs["Value"])
    nt.links.new(mr_rough.outputs["Result"], bsdf.inputs["Roughness"])

    mr_cw = nt.nodes.new("ShaderNodeMapRange")
    mr_cw.clamp = True
    mr_cw.inputs["From Min"].default_value = 0.0
    mr_cw.inputs["From Max"].default_value = 1.0
    mr_cw.inputs["To Min"].default_value = 0.50
    mr_cw.inputs["To Max"].default_value = 0.95
    nt.links.new(puddle_mask, mr_cw.inputs["Value"])
    nt.links.new(mr_cw.outputs["Result"], bsdf.inputs["Coat Weight"])

    mr_cr = nt.nodes.new("ShaderNodeMapRange")
    mr_cr.clamp = True
    mr_cr.inputs["From Min"].default_value = 0.0
    mr_cr.inputs["From Max"].default_value = 1.0
    mr_cr.inputs["To Min"].default_value = 0.12
    mr_cr.inputs["To Max"].default_value = 0.02
    nt.links.new(puddle_mask, mr_cr.inputs["Value"])
    nt.links.new(mr_cr.outputs["Result"], bsdf.inputs["Coat Roughness"])

    mr_bs = nt.nodes.new("ShaderNodeMapRange")
    mr_bs.clamp = True
    mr_bs.inputs["From Min"].default_value = 0.0
    mr_bs.inputs["From Max"].default_value = 1.0
    mr_bs.inputs["To Min"].default_value = 0.18
    mr_bs.inputs["To Max"].default_value = 0.02
    nt.links.new(puddle_mask, mr_bs.inputs["Value"])

    bump_g = nt.nodes.new("ShaderNodeBump")
    bump_g.name = "Bump_AsphaltGrain"
    bump_g.inputs["Distance"].default_value = 0.015
    nt.links.new(mr_bs.outputs["Result"], bump_g.inputs["Strength"])
    nt.links.new(n_grain.outputs["Fac"], bump_g.inputs["Height"])

    mr_rs = nt.nodes.new("ShaderNodeMapRange")
    mr_rs.clamp = True
    mr_rs.inputs["From Min"].default_value = 0.0
    mr_rs.inputs["From Max"].default_value = 1.0
    mr_rs.inputs["To Min"].default_value = 0.0
    mr_rs.inputs["To Max"].default_value = 0.22
    nt.links.new(puddle_mask, mr_rs.inputs["Value"])

    bump_rip = nt.nodes.new("ShaderNodeBump")
    bump_rip.name = "Bump_Ripples"
    bump_rip.inputs["Distance"].default_value = 0.008
    nt.links.new(mr_rs.outputs["Result"], bump_rip.inputs["Strength"])
    nt.links.new(ripple_h, bump_rip.inputs["Height"])
    nt.links.new(bump_g.outputs["Normal"], bump_rip.inputs["Normal"])
    nt.links.new(bump_rip.outputs["Normal"], bsdf.inputs["Normal"])
    if "Coat Normal" in bsdf.inputs:
        nt.links.new(bump_rip.outputs["Normal"], bsdf.inputs["Coat Normal"])
    return m


def _make_solid_mat(
    name: str,
    color: tuple[float, float, float],
    rough: float = 0.65,
    metal: float = 0.0,
    coat: float = 0.0,
    emission: tuple[float, float, float] | None = None,
    em_strength: float = 0.0,
    noise_var: float = 0.10,
    noise_scale: float = 3.5,
    bump_str: float = 0.12,
    transmission: float = 0.0,
) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = 0.08
    if transmission > 0.0 and "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if noise_var > 0.0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = noise_scale
        n.inputs["Detail"].default_value = 6.0
        nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs["A"].default_value = (*[max(0.0, c * (1.0 - noise_var)) for c in color], 1.0)
        mix.inputs["B"].default_value = (*[min(1.0, c * (1.0 + noise_var)) for c in color], 1.0)
        nt.links.new(n.outputs["Fac"], mix.inputs["Factor"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_str
        nt.links.new(n.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    if emission is not None and em_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = em_strength
    return m


def _make_awning_stripe_mat(
    name: str,
    c1: tuple[float, float, float] = (0.58, 0.14, 0.12),
    c2: tuple[float, float, float] = (0.90, 0.86, 0.78),
) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.82
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 2.8
    wave.inputs["Distortion"].default_value = 0.05
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (*c1, 1.0)
    ramp.color_ramp.elements[1].position = 0.5
    ramp.color_ramp.elements[1].color = (*c2, 1.0)
    nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def build_material_library(storm_mode: bool = False) -> dict[str, bpy.types.Material]:
    """Create and return the full reusable PBR material dictionary for Stora Torget v2/v3."""
    mats: dict[str, bpy.types.Material] = {
        # Masonry & stone (individual brick / ashlar courses with recessed mortar bump)
        "brick_red": _make_running_brick_mat(
            "Mat_BrickRed", (0.48, 0.14, 0.10), (0.34, 0.09, 0.07), (0.52, 0.48, 0.42),
            brick_w=0.28, row_h=0.085, mortar_sz=0.026, rough=0.80, bump_str=0.36,
        ),
        "brick_dark_red": _make_running_brick_mat(
            "Mat_BrickDarkRed", (0.36, 0.10, 0.08), (0.24, 0.07, 0.05), (0.46, 0.42, 0.37),
            brick_w=0.26, row_h=0.08, mortar_sz=0.025, rough=0.82, bump_str=0.38,
        ),
        "brick_warm": _make_running_brick_mat(
            "Mat_BrickWarm", (0.62, 0.28, 0.16), (0.46, 0.19, 0.11), (0.60, 0.55, 0.48),
            brick_w=0.28, row_h=0.085, mortar_sz=0.025, rough=0.78, bump_str=0.34,
        ),
        "stone_cream": _make_running_brick_mat(
            "Mat_StoneCream", (0.82, 0.77, 0.67), (0.73, 0.68, 0.58), (0.48, 0.45, 0.40),
            brick_w=0.76, row_h=0.34, mortar_sz=0.018, rough=0.70, bump_str=0.26, grime_fac=0.18,
        ),
        "stone_ochre": _make_running_brick_mat(
            "Mat_StoneOchre", (0.74, 0.58, 0.36), (0.63, 0.48, 0.29), (0.46, 0.40, 0.33),
            brick_w=0.78, row_h=0.36, mortar_sz=0.018, rough=0.72, bump_str=0.28, grime_fac=0.20,
        ),
        "stone_terracotta": _make_running_brick_mat(
            "Mat_StoneTerracotta", (0.66, 0.36, 0.24), (0.55, 0.29, 0.19), (0.50, 0.45, 0.39),
            brick_w=0.70, row_h=0.32, mortar_sz=0.018, rough=0.75, bump_str=0.28, grime_fac=0.20,
        ),
        "stone_buff": _make_running_brick_mat(
            "Mat_StoneBuff", (0.77, 0.71, 0.59), (0.68, 0.62, 0.51), (0.45, 0.42, 0.38),
            brick_w=0.72, row_h=0.34, mortar_sz=0.016, rough=0.68, bump_str=0.25, grime_fac=0.16,
        ),
        "stone_grey": _make_running_brick_mat(
            "Mat_StoneGrey", (0.50, 0.49, 0.47), (0.40, 0.39, 0.38), (0.28, 0.27, 0.26),
            brick_w=0.80, row_h=0.38, mortar_sz=0.020, rough=0.70, bump_str=0.30, grime_fac=0.22,
        ),
        "stone_granite_base": _make_granite_paving_mat(
            "Mat_GraniteBase", (0.34, 0.33, 0.32), (0.25, 0.24, 0.23), (0.17, 0.16, 0.15),
            tile_w=0.55, tile_h=0.30, rough_base=0.56, bump_str=0.32,
            storm_mode=storm_mode, allow_puddles=False,
        ),
        # Roofs & metals
        "roof_slate": _make_running_brick_mat(
            "Mat_RoofSlate", (0.11, 0.12, 0.15), (0.08, 0.09, 0.11), (0.05, 0.05, 0.06),
            brick_w=0.34, row_h=0.20, mortar_sz=0.016, rough=0.42, bump_str=0.30, grime_fac=0.16,
        ),
        "copper_verdigris": _make_solid_mat(
            "Mat_CopperVerdigris", (0.26, 0.44, 0.38), rough=0.40, metal=0.68, noise_var=0.18, noise_scale=2.2,
        ),
        "bronze_dark": _make_solid_mat(
            "Mat_BronzeDark", (0.16, 0.19, 0.16), rough=0.36, metal=0.88, coat=0.18, noise_var=0.22, noise_scale=6.5,
        ),
        "bronze_gold": _make_solid_mat(
            "Mat_BronzeGold", (0.72, 0.56, 0.24), rough=0.28, metal=0.92, coat=0.25, noise_var=0.10, noise_scale=5.0,
        ),
        "iron_dark": _make_solid_mat(
            "Mat_IronDark", (0.07, 0.075, 0.08), rough=0.38, metal=0.86, noise_var=0.10, noise_scale=8.0,
        ),
        # Ground & paving
        "plaza_warm": _make_granite_paving_mat(
            "Mat_PlazaWarmGranite", (0.44, 0.37, 0.32), (0.35, 0.29, 0.25), (0.22, 0.20, 0.18),
            tile_w=0.32, tile_h=0.22, rough_base=0.48, bump_str=0.30,
            storm_mode=storm_mode, allow_puddles=True,
        ),
        "plaza_light": _make_granite_paving_mat(
            "Mat_PlazaLightGranite", (0.64, 0.62, 0.58), (0.54, 0.52, 0.48), (0.30, 0.29, 0.27),
            tile_w=0.52, tile_h=0.34, rough_base=0.44, bump_str=0.26,
            storm_mode=storm_mode, allow_puddles=True,
        ),
        "plaza_curb": _make_granite_paving_mat(
            "Mat_PlazaCurbGranite", (0.50, 0.49, 0.47), (0.41, 0.40, 0.38), (0.25, 0.24, 0.23),
            tile_w=0.80, tile_h=0.28, rough_base=0.50, bump_str=0.28,
            storm_mode=storm_mode, allow_puddles=True,
        ),
        "asphalt": _make_asphalt_mat("Mat_Asphalt", storm_mode=storm_mode),
        # Windows & lighting
        "glass_dark": _make_solid_mat(
            "Mat_GlassDark", (0.06, 0.09, 0.13), rough=0.06, metal=0.15, coat=0.85, noise_var=0.02, bump_str=0.0,
        ),
        "glass_warm": _make_solid_mat(
            "Mat_GlassWarm", (0.94, 0.72, 0.38), rough=0.12, emission=(1.0, 0.72, 0.34), em_strength=1.9, noise_var=0.04, bump_str=0.0,
        ),
        "clock_face": _make_solid_mat(
            "Mat_ClockFace", (0.92, 0.89, 0.80), rough=0.28, emission=(1.0, 0.92, 0.74), em_strength=0.6, noise_var=0.03,
        ),
        "lamp_glow": _make_solid_mat(
            "Mat_LampGlow", (1.0, 0.90, 0.68), rough=0.15, emission=(1.0, 0.85, 0.56), em_strength=5.5, noise_var=0.0,
        ),
        # Storefront awnings
        "awning_red": _make_awning_stripe_mat("Mat_AwningRed", (0.56, 0.12, 0.11), (0.90, 0.86, 0.78)),
        "awning_green": _make_awning_stripe_mat("Mat_AwningGreen", (0.12, 0.30, 0.19), (0.90, 0.87, 0.80)),
        "awning_blue": _make_awning_stripe_mat("Mat_AwningBlue", (0.12, 0.22, 0.40), (0.90, 0.88, 0.82)),
        # Landscape & parks
        "wood_bark": _make_solid_mat(
            "Mat_WoodBark", (0.20, 0.14, 0.09), rough=0.88, noise_var=0.20, noise_scale=6.0, bump_str=0.36,
        ),
        "foliage": _make_solid_mat(
            "Mat_Foliage", (0.16, 0.29, 0.12), rough=0.72, noise_var=0.22, noise_scale=2.6, bump_str=0.28,
        ),
        "foliage_alt": _make_solid_mat(
            "Mat_FoliageAlt", (0.24, 0.34, 0.11), rough=0.74, noise_var=0.22, noise_scale=2.4, bump_str=0.26,
        ),
        "grass": _make_solid_mat(
            "Mat_Grass", (0.17, 0.31, 0.11), rough=0.86, noise_var=0.20, noise_scale=1.8, bump_str=0.24,
        ),
        "soil": _make_solid_mat(
            "Mat_Soil", (0.18, 0.13, 0.08), rough=0.92, noise_var=0.18, noise_scale=5.0, bump_str=0.30,
        ),
    }
    return mats
