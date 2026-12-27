"""North & South heritage facade module for Stora Torget v2.

Photo-verified 3D Neo-Renaissance & Neoclassical relief built directly on each
building's exact real-world OSM footprint polygon (O(1) bmesh insertion only).

Owned HANDLED_IDS (strictly disjoint from facade_hirschska & facade_east_west):
- way/84916372         Holmströmska huset (North hero west half, 1891 brick/stone)
- way/84916585         Granska huset      (North hero east half, 1891 gable + lantern tower)
- way/92481445         Tempohuset / Åhléns (North-west adjacent modernist stone block)
- way/92481447         Bernska huset      (North-west Neo-Renaissance corner block)
- rel/1268716/w84916628 Stadshuset        (South hero neoclassical civic palace)
- way/84916419         Centralhotellet    (South-east adjacent Neo-Renaissance block)
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh
import bpy

from .common import (
    _make_solid_mat,
    add_box_o1,
    add_cyl_o1,
    add_prism_o1,
    add_quad_o1,
    add_uv_sphere_o1,
    ensure_ccw,
    finalize_bmesh,
)

HANDLED_IDS: set[str] = {
    "way/84916372",          # Holmströmska huset
    "way/84916585",          # Granska huset
    "way/92481445",          # Tempohuset / Åhléns
    "way/92481447",          # Bernska huset
    "rel/1268716/w84916628", # Stadshuset
    "way/84916419",          # Centralhotellet
}


# ---------------------------------------------------------------------------
# Module-local photo-matched materials (reusing shared PBR builders)
# ---------------------------------------------------------------------------

def _ensure_local_mats(mats: dict[str, bpy.types.Material]) -> dict[str, bpy.types.Material]:
    out = dict(mats)
    out.setdefault(
        "stadshuset_stucco",
        _make_solid_mat(
            "Mat_StadshusetStucco", (0.87, 0.85, 0.79),
            rough=0.68, noise_var=0.06, noise_scale=2.2, bump_str=0.14,
        ),
    )
    out.setdefault(
        "copper_verdi_light",
        _make_solid_mat(
            "Mat_CopperVerdiLight", (0.38, 0.56, 0.49),
            rough=0.38, metal=0.58, noise_var=0.14, noise_scale=1.8, bump_str=0.16,
        ),
    )
    out.setdefault(
        "awning_black",
        _make_solid_mat(
            "Mat_AwningBlack", (0.055, 0.055, 0.06),
            rough=0.82, noise_var=0.08, noise_scale=6.0, bump_str=0.12,
        ),
    )
    out.setdefault(
        "flag_white",
        _make_solid_mat(
            "Mat_FlagWhite", (0.94, 0.94, 0.92),
            rough=0.78, noise_var=0.04, noise_scale=4.0, bump_str=0.05,
        ),
    )
    out.setdefault(
        "brick_ornament",
        _make_solid_mat(
            "Mat_BrickOrnament", (0.76, 0.66, 0.52),
            rough=0.72, noise_var=0.10, noise_scale=4.5, bump_str=0.22,
        ),
    )
    return out


# ---------------------------------------------------------------------------
# Edge-local O(1) architectural helpers
# ---------------------------------------------------------------------------

def _edge_frame(p0: Sequence[float], p1: Sequence[float]) -> tuple[float, tuple[float, float], tuple[float, float], float]:
    """Return (length, tangent_t, outward_normal_n, yaw) for a CCW polygon edge p0->p1."""
    dx = float(p1[0]) - float(p0[0])
    dy = float(p1[1]) - float(p0[1])
    L = math.hypot(dx, dy)
    if L < 1e-5:
        return 0.0, (1.0, 0.0), (0.0, -1.0), 0.0
    tx, ty = dx / L, dy / L
    nx, ny = ty, -tx
    return L, (tx, ty), (nx, ny), math.atan2(ty, tx)


def _ew_pt(p0: Sequence[float], t: tuple[float, float], n: tuple[float, float], s: float, d: float, z: float) -> tuple[float, float, float]:
    return (p0[0] + t[0] * s + n[0] * d, p0[1] + t[1] * s + n[1] * d, z)


def _ebox(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    t: tuple[float, float],
    n: tuple[float, float],
    yaw: float,
    s0: float,
    s1: float,
    z0: float,
    z1: float,
    d_in: float,
    d_out: float,
    mat_idx: int,
) -> None:
    """O(1) box in edge-local coordinates (s along edge, d outward, z vertical)."""
    sl = abs(s1 - s0)
    zl = abs(z1 - z0)
    dl = abs(d_out - d_in)
    if sl < 1e-4 or zl < 1e-4 or dl < 1e-4:
        return
    sc = 0.5 * (s0 + s1)
    zc = 0.5 * (z0 + z1)
    dc = 0.5 * (d_in + d_out)
    add_box_o1(bm, _ew_pt(p0, t, n, sc, dc, zc), (sl, dl, zl), rot_z=yaw, mat_idx=mat_idx)


def _add_arched_window(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    t: tuple[float, float],
    n: tuple[float, float],
    yaw: float,
    sc: float,
    w: float,
    z0: float,
    z1: float,
    d_wall: float,
    m_frame: int,
    m_glass: int,
    m_mullion: int,
    m_trim: int,
    arch_segs: int = 7,
    sill_proj: float = 0.20,
    double_mullion: bool = False,
) -> None:
    """True 3D recessed round-arched window with voussoir archivolt, keystone, sill & mullions."""
    hw = w * 0.5
    r = hw
    z_spring = max(z0 + 0.35, z1 - r)

    # Dark glazing seated just proud of solid wall core (framed deeply by proud jambs/arches)
    _ebox(bm, p0, t, n, yaw, sc - hw, sc + hw, z0, z_spring, d_wall - 0.02, d_wall + 0.035, m_glass)
    # Arch fan glazing
    for i in range(arch_segs):
        a0 = math.pi * (i / arch_segs)
        a1 = math.pi * ((i + 1) / arch_segs)
        q0 = _ew_pt(p0, t, n, sc, d_wall + 0.035, z_spring)
        q1 = _ew_pt(p0, t, n, sc + math.cos(a0) * r, d_wall + 0.035, z_spring + math.sin(a0) * r)
        q2 = _ew_pt(p0, t, n, sc + math.cos(a1) * r, d_wall + 0.035, z_spring + math.sin(a1) * r)
        add_quad_o1(bm, q0, q1, q2, q0, mat_idx=m_glass)

    # Side jamb frames (projecting past glazing for true recessed relief)
    _ebox(bm, p0, t, n, yaw, sc - hw - 0.13, sc - hw, z0, z_spring, d_wall - 0.04, d_wall + 0.14, m_frame)
    _ebox(bm, p0, t, n, yaw, sc + hw, sc + hw + 0.13, z0, z_spring, d_wall - 0.04, d_wall + 0.14, m_frame)

    # Arch voussoir segments
    ro = r + 0.15
    for i in range(arch_segs):
        am = math.pi * ((i + 0.5) / arch_segs)
        sx = sc + math.cos(am) * (r + 0.075)
        sz = z_spring + math.sin(am) * (r + 0.075)
        seg_w = (math.pi * ro / arch_segs) * 1.12
        _ebox(bm, p0, t, n, yaw, sx - seg_w * 0.42, sx + seg_w * 0.42, sz - 0.09, sz + 0.09, d_wall - 0.02, d_wall + 0.15, m_trim)
    # Keystone at crown
    _ebox(bm, p0, t, n, yaw, sc - 0.13, sc + 0.13, z_spring + r - 0.04, z_spring + r + 0.28, d_wall, d_wall + 0.21, m_trim)

    # Projecting sill + brackets
    _ebox(bm, p0, t, n, yaw, sc - hw - 0.20, sc + hw + 0.20, z0 - 0.16, z0 + 0.02, d_wall - 0.02, d_wall + sill_proj, m_trim)
    _ebox(bm, p0, t, n, yaw, sc - hw - 0.10, sc - hw + 0.08, z0 - 0.34, z0 - 0.16, d_wall, d_wall + sill_proj * 0.72, m_trim)
    _ebox(bm, p0, t, n, yaw, sc + hw - 0.08, sc + hw + 0.10, z0 - 0.34, z0 - 0.16, d_wall, d_wall + sill_proj * 0.72, m_trim)

    # Mullions / transom (proud of glass)
    if double_mullion:
        _ebox(bm, p0, t, n, yaw, sc - 0.04, sc + 0.04, z0, z1, d_wall + 0.02, d_wall + 0.075, m_mullion)
    else:
        _ebox(bm, p0, t, n, yaw, sc - 0.03, sc + 0.03, z0, z_spring + r * 0.92, d_wall + 0.02, d_wall + 0.07, m_mullion)
    _ebox(bm, p0, t, n, yaw, sc - hw, sc + hw, z_spring - 0.035, z_spring + 0.035, d_wall + 0.02, d_wall + 0.075, m_mullion)


def _add_rect_window(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    t: tuple[float, float],
    n: tuple[float, float],
    yaw: float,
    sc: float,
    w: float,
    z0: float,
    z1: float,
    d_wall: float,
    m_frame: int,
    m_glass: int,
    m_mullion: int,
    m_trim: int,
    pediment: str = "lintel",  # "lintel" | "tri" | "arch" | "none"
    double_mullion: bool = True,
    sill_proj: float = 0.19,
) -> None:
    """True 3D recessed rectangular window with jambs, mullion, sill, and optional pediment."""
    hw = w * 0.5
    # Glazing seated just proud of solid wall core (framed deeply by proud jambs/lintel)
    _ebox(bm, p0, t, n, yaw, sc - hw, sc + hw, z0, z1, d_wall - 0.02, d_wall + 0.035, m_glass)
    # Stone jamb surround (projecting past glazing for true recessed shadow relief)
    _ebox(bm, p0, t, n, yaw, sc - hw - 0.12, sc - hw, z0, z1, d_wall - 0.04, d_wall + 0.13, m_frame)
    _ebox(bm, p0, t, n, yaw, sc + hw, sc + hw + 0.12, z0, z1, d_wall - 0.04, d_wall + 0.13, m_frame)
    # Upper transom + vertical mullion (proud of glass)
    z_tr = z0 + (z1 - z0) * 0.68
    _ebox(bm, p0, t, n, yaw, sc - hw, sc + hw, z_tr - 0.03, z_tr + 0.03, d_wall + 0.02, d_wall + 0.075, m_mullion)
    if double_mullion:
        _ebox(bm, p0, t, n, yaw, sc - 0.035, sc + 0.035, z0, z1, d_wall + 0.02, d_wall + 0.075, m_mullion)
    # Projecting sill + brackets
    _ebox(bm, p0, t, n, yaw, sc - hw - 0.19, sc + hw + 0.19, z0 - 0.14, z0 + 0.02, d_wall - 0.02, d_wall + sill_proj, m_trim)
    _ebox(bm, p0, t, n, yaw, sc - hw - 0.08, sc - hw + 0.08, z0 - 0.28, z0 - 0.14, d_wall, d_wall + sill_proj * 0.65, m_trim)
    _ebox(bm, p0, t, n, yaw, sc + hw - 0.08, sc + hw + 0.08, z0 - 0.28, z0 - 0.14, d_wall, d_wall + sill_proj * 0.65, m_trim)
    # Lintel / pediment
    if pediment != "none":
        _ebox(bm, p0, t, n, yaw, sc - hw - 0.18, sc + hw + 0.18, z1, z1 + 0.20, d_wall - 0.02, d_wall + 0.18, m_trim)
    if pediment == "tri":
        steps = 4
        for i in range(steps):
            frac = i / steps
            sw = (hw + 0.20) * (1.0 - frac * 0.78)
            _ebox(bm, p0, t, n, yaw, sc - sw, sc + sw, z1 + 0.20 + i * 0.11, z1 + 0.31 + i * 0.11, d_wall, d_wall + 0.20, m_trim)
    elif pediment == "arch":
        _ebox(bm, p0, t, n, yaw, sc - hw * 0.85, sc + hw * 0.85, z1 + 0.20, z1 + 0.36, d_wall, d_wall + 0.18, m_trim)
        _ebox(bm, p0, t, n, yaw, sc - 0.11, sc + 0.11, z1 + 0.14, z1 + 0.44, d_wall, d_wall + 0.22, m_trim)
    elif pediment == "lintel":
        _ebox(bm, p0, t, n, yaw, sc - 0.10, sc + 0.10, z1 - 0.02, z1 + 0.26, d_wall, d_wall + 0.21, m_trim)


def _add_balcony(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    t: tuple[float, float],
    n: tuple[float, float],
    yaw: float,
    sc: float,
    w: float,
    z_floor: float,
    d_wall: float,
    m_stone: int,
    m_iron: int,
    depth: float = 0.88,
) -> None:
    """Projecting stone balcony slab with corbel brackets & wrought-iron balustrade."""
    hw = w * 0.5
    # Slab
    _ebox(bm, p0, t, n, yaw, sc - hw, sc + hw, z_floor - 0.16, z_floor + 0.02, d_wall - 0.04, d_wall + depth, m_stone)
    # Corbel brackets
    n_br = max(2, int(w // 1.1) + 1)
    for i in range(n_br):
        bs = (sc - hw + 0.22) + (w - 0.44) * (i / max(1, n_br - 1))
        _ebox(bm, p0, t, n, yaw, bs - 0.09, bs + 0.09, z_floor - 0.54, z_floor - 0.16, d_wall, d_wall + depth * 0.80, m_stone)
    # Wrought-iron top & bottom rails
    rh = 1.02
    _ebox(bm, p0, t, n, yaw, sc - hw + 0.03, sc + hw - 0.03, z_floor + rh - 0.05, z_floor + rh, d_wall + depth - 0.08, d_wall + depth - 0.02, m_iron)
    _ebox(bm, p0, t, n, yaw, sc - hw + 0.03, sc + hw - 0.03, z_floor + 0.12, z_floor + 0.16, d_wall + depth - 0.08, d_wall + depth - 0.02, m_iron)
    # Front balusters
    n_bal = max(4, int(w / 0.19))
    for i in range(n_bal + 1):
        bs = (sc - hw + 0.05) + (w - 0.10) * (i / n_bal)
        _ebox(bm, p0, t, n, yaw, bs - 0.018, bs + 0.018, z_floor + 0.02, z_floor + rh, d_wall + depth - 0.07, d_wall + depth - 0.03, m_iron)
    # Side rails
    for side in (-1.0, 1.0):
        sx = sc + side * (hw - 0.05)
        _ebox(bm, p0, t, n, yaw, sx - 0.025, sx + 0.025, z_floor + rh - 0.05, z_floor + rh, d_wall, d_wall + depth - 0.02, m_iron)
        _ebox(bm, p0, t, n, yaw, sx - 0.025, sx + 0.025, z_floor + 0.02, z_floor + rh, d_wall + depth * 0.45, d_wall + depth * 0.50, m_iron)


def _add_curved_awning(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    t: tuple[float, float],
    n: tuple[float, float],
    yaw: float,
    sc: float,
    w: float,
    z_top: float,
    d_wall: float,
    m_awning: int,
    proj: float = 0.95,
    drop: float = 0.92,
) -> None:
    """Curved canopy/storefront awning (matches 1891 black arched awnings on Holmströmska)."""
    hw = w * 0.5
    segs = 5
    for i in range(segs):
        a0 = 0.5 * math.pi * (i / segs)
        a1 = 0.5 * math.pi * ((i + 1) / segs)
        d0 = d_wall + math.sin(a0) * proj
        z0 = z_top - (1.0 - math.cos(a0)) * drop
        d1 = d_wall + math.sin(a1) * proj
        z1 = z_top - (1.0 - math.cos(a1)) * drop
        q0 = _ew_pt(p0, t, n, sc - hw, d0, z0)
        q1 = _ew_pt(p0, t, n, sc + hw, d0, z0)
        q2 = _ew_pt(p0, t, n, sc + hw, d1, z1)
        q3 = _ew_pt(p0, t, n, sc - hw, d1, z1)
        add_quad_o1(bm, q0, q1, q2, q3, mat_idx=m_awning)
    # Front valance flap
    _ebox(bm, p0, t, n, yaw, sc - hw, sc + hw, z_top - drop - 0.16, z_top - drop, d_wall + proj - 0.03, d_wall + proj + 0.01, m_awning)


def _add_stepped_gable(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    t: tuple[float, float],
    n: tuple[float, float],
    yaw: float,
    sc: float,
    w: float,
    z_base: float,
    z_peak: float,
    d_wall: float,
    m_brick: int,
    m_trim: int,
    m_copper: int,
    m_glass: int,
    steps: int = 4,
    arched_top: bool = False,
    pinnacles: bool = True,
) -> None:
    """Neo-Renaissance stepped Dutch brick gable with coping, attic window & copper pinnacles."""
    step_h = (z_peak - z_base) / steps
    for i in range(steps):
        frac = i / max(1, steps)
        sw = w * (1.0 - 0.68 * frac)
        zb = z_base + i * step_h
        zt = zb + step_h
        _ebox(bm, p0, t, n, yaw, sc - sw * 0.5, sc + sw * 0.5, zb, zt, d_wall - 0.55, d_wall + 0.28, m_brick)
        # Cream stone horizontal coping on each step shoulder
        _ebox(bm, p0, t, n, yaw, sc - sw * 0.5 - 0.10, sc + sw * 0.5 + 0.10, zt - 0.14, zt + 0.08, d_wall - 0.58, d_wall + 0.35, m_trim)
        # Vertical brick pilasters on gable face
        for side in (-1.0, 1.0):
            ps = sc + side * (sw * 0.42)
            _ebox(bm, p0, t, n, yaw, ps - 0.14, ps + 0.14, zb, zt, d_wall + 0.24, d_wall + 0.36, m_trim if i == steps - 1 else m_brick)

    # Pediment crown & finial
    _ebox(bm, p0, t, n, yaw, sc - 0.72, sc + 0.72, z_peak, z_peak + 0.42, d_wall - 0.45, d_wall + 0.38, m_trim)
    add_cyl_o1(bm, _ew_pt(p0, t, n, sc, d_wall + 0.05, z_peak + 0.90), 0.28, 0.05, 1.15, segs=8, mat_idx=m_copper)
    add_cyl_o1(bm, _ew_pt(p0, t, n, sc, d_wall + 0.05, z_peak + 1.80), 0.03, 0.02, 1.2, segs=6, mat_idx=m_copper)

    # Flanking octagonal brick pinnacles with verdigris copper conical spires
    if pinnacles:
        for side in (-1.0, 1.0):
            ps = sc + side * (w * 0.49)
            pt_base = _ew_pt(p0, t, n, ps, d_wall + 0.18, z_base + 1.15)
            add_cyl_o1(bm, pt_base, 0.38, 0.36, 2.30, segs=8, mat_idx=m_brick)
            add_cyl_o1(bm, _ew_pt(p0, t, n, ps, d_wall + 0.18, z_base + 2.35), 0.44, 0.44, 0.18, segs=8, mat_idx=m_trim)
            add_cyl_o1(bm, _ew_pt(p0, t, n, ps, d_wall + 0.18, z_base + 3.20), 0.42, 0.04, 1.60, segs=8, mat_idx=m_copper)

    # Attic window inside gable
    gh = z_peak - z_base
    if arched_top:
        _add_arched_window(
            bm, p0, t, n, yaw, sc, min(w * 0.44, 3.0),
            z_base + 0.55, z_base + min(gh * 0.72, 3.4),
            d_wall + 0.28, m_trim, m_glass, m_trim, m_trim, arch_segs=8, double_mullion=True,
        )
    else:
        _add_rect_window(
            bm, p0, t, n, yaw, sc, min(w * 0.34, 2.0),
            z_base + 0.60, z_base + min(gh * 0.62, 2.4),
            d_wall + 0.28, m_trim, m_glass, m_trim, m_trim, pediment="lintel", double_mullion=True,
        )


def _add_dormer_arched(
    bm: bmesh.types.BMesh,
    p0: Sequence[float],
    t: tuple[float, float],
    n: tuple[float, float],
    yaw: float,
    sc: float,
    z_base: float,
    d_wall: float,
    m_slate: int,
    m_glass: int,
    m_trim: int,
    w: float = 1.45,
    h: float = 1.85,
) -> None:
    """Dark slate arched dormer set into pitched roof (Holmströmska left wing)."""
    _ebox(bm, p0, t, n, yaw, sc - w * 0.5, sc + w * 0.5, z_base, z_base + h * 0.68, d_wall - 1.4, d_wall - 0.15, m_slate)
    add_cyl_o1(
        bm, _ew_pt(p0, t, n, sc, d_wall - 0.78, z_base + h * 0.68),
        w * 0.52, w * 0.52, 1.30, segs=10, rot_x=math.pi * 0.5, rot_z=yaw, mat_idx=m_slate,
    )
    _ebox(bm, p0, t, n, yaw, sc - w * 0.32, sc + w * 0.32, z_base + 0.20, z_base + h * 0.78, d_wall - 0.22, d_wall - 0.10, m_glass)
    _ebox(bm, p0, t, n, yaw, sc - w * 0.36, sc + w * 0.36, z_base + 0.14, z_base + 0.24, d_wall - 0.15, d_wall - 0.02, m_trim)


def _add_flagpole(bm: bmesh.types.BMesh, x: float, y: float, z0: float, h: float, m_pole: int, m_flag: int, flag_dir: tuple[float, float] = (0.97, -0.23)) -> None:
    add_cyl_o1(bm, (x, y, z0 + h * 0.5), 0.06, 0.03, h, segs=6, mat_idx=m_pole)
    add_uv_sphere_o1(bm, (x, y, z0 + h + 0.08), (0.09, 0.09, 0.09), segs=6, rings=4, mat_idx=m_pole)
    fx, fy = flag_dir
    # Gentle pennant waving from top
    q0 = (x, y, z0 + h - 0.10)
    q1 = (x + fx * 2.2, y + fy * 2.2, z0 + h - 0.25)
    q2 = (x + fx * 2.2, y + fy * 2.2, z0 + h - 0.62)
    q3 = (x, y, z0 + h - 0.95)
    add_quad_o1(bm, q0, q1, q2, q3, mat_idx=m_flag)


def _add_pitched_roof_poly(bm: bmesh.types.BMesh, pts_ccw: Sequence[tuple[float, float]], z_eave: float, z_ridge: float, inset: float, m_roof: int) -> None:
    """Create a hipped/mansard roof shell over any 2D polygon by insetting toward centroid."""
    cx = sum(p[0] for p in pts_ccw) / len(pts_ccw)
    cy = sum(p[1] for p in pts_ccw) / len(pts_ccw)
    top_pts = []
    for x, y in pts_ccw:
        vx, vy = cx - x, cy - y
        d = math.hypot(vx, vy)
        if d > 1e-4:
            k = min(0.72, inset / d)
            top_pts.append((x + vx * k, y + vy * k))
        else:
            top_pts.append((cx, cy))
    n = len(pts_ccw)
    vb = [bm.verts.new((x, y, z_eave)) for x, y in pts_ccw]
    vt = [bm.verts.new((x, y, z_ridge)) for x, y in top_pts]
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((vb[i], vb[j], vt[j], vt[i]))
        f.material_index = m_roof
    try:
        ft = bm.faces.new(vt)
        ft.material_index = m_roof
    except ValueError:
        pass


def _find_edge_by_normal(pts_ccw: Sequence[tuple[float, float]], target_n: tuple[float, float], min_len: float = 4.0) -> int | None:
    best_i = None
    best_score = -1e9
    n = len(pts_ccw)
    for i in range(n):
        L, _, nm, _ = _edge_frame(pts_ccw[i], pts_ccw[(i + 1) % n])
        if L < min_len:
            continue
        dot = nm[0] * target_n[0] + nm[1] * target_n[1]
        if dot > 0.75:
            score = dot * 10.0 + L
            if score > best_score:
                best_score = score
                best_i = i
    return best_i


# ---------------------------------------------------------------------------
# 1. HOLMSTRÖMSKA HUSET (way/84916372) — North hero west half
# ---------------------------------------------------------------------------

def _build_holmstromska(bldg: dict, col: bpy.types.Collection, lm: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mat_list = [
        lm["brick_red"],        # 0
        lm["stone_cream"],      # 1
        lm["stone_granite_base"], # 2
        lm["roof_slate"],       # 3
        lm["copper_verdigris"], # 4
        lm["glass_dark"],       # 5
        lm["glass_warm"],       # 6
        lm["iron_dark"],        # 7
        lm["awning_black"],     # 8
        lm["stone_buff"],       # 9
        lm["brick_ornament"],   # 10
        lm["flag_white"],       # 11
    ]
    bm = bmesh.new()
    pts = ensure_ccw(bldg["footprint"])
    z_gf = 4.6
    z_eave = 16.8

    # Core building volume
    add_prism_o1(bm, pts, 0.0, 0.85, mat_idx=2)
    add_prism_o1(bm, pts, 0.85, z_gf, mat_idx=1)
    add_prism_o1(bm, pts, z_gf, z_eave, mat_idx=0)
    # Continuous slate/copper hipped roof
    _add_pitched_roof_poly(bm, pts, z_eave, 21.8, inset=4.8, m_roof=3)

    # Identify exact plaza-facing south edge (normal ≈ (-0.24, -0.97))
    s_idx = _find_edge_by_normal(pts, (-0.24, -0.97), min_len=20.0)
    if s_idx is not None:
        p0, p1 = pts[s_idx], pts[(s_idx + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        # Ensure we parameterize LEFT (west) -> RIGHT (east) along the plaza front!
        if t[0] < 0:
            p0, p1 = p1, p0
            t = (-t[0], -t[1])
            yaw = math.atan2(t[1], t[0])

        # Full-length stringcourses & eaves cornice
        for zc, th, pr in ((z_gf, 0.34, 0.30), (8.65, 0.22, 0.20), (12.65, 0.22, 0.20), (z_eave - 0.10, 0.42, 0.48)):
            _ebox(bm, p0, t, n, yaw, -0.1, L + 0.1, zc - th * 0.5, zc + th * 0.5, -0.1, pr, 1)

        # Ground floor: rusticated cream sandstone arched storefront arcade + curved black 1891 awnings
        n_gf = 10
        bay_w = L / n_gf
        for i in range(n_gf):
            sc = (i + 0.5) * bay_w
            warm = 6 if (i in (2, 4, 5, 8)) else 5
            aw = min(bay_w * 0.72, 2.45)
            _add_arched_window(
                bm, p0, t, n, yaw, sc, aw, 0.55, 3.85, 0.0,
                m_frame=1, m_glass=warm, m_mullion=7, m_trim=1, arch_segs=7, sill_proj=0.14,
            )
            if i in (0, 1, 2, 3, 4, 5, 8):
                _add_curved_awning(bm, p0, t, n, yaw, sc, aw + 0.22, 3.65, 0.04, m_awning=8, proj=0.92, drop=0.88)

        # Section A (West corner, s=0..4.2): brick wall + green copper bulbous corner turret/cupola
        for zi, (z0, z1) in enumerate(((5.5, 7.9), (9.5, 11.8), (13.4, 15.6))):
            _add_rect_window(bm, p0, t, n, yaw, 2.1, 1.35, z0, z1, 0.0, 1, 6 if zi == 0 else 5, 7, 1, pediment="lintel")
        tc_pt = _ew_pt(p0, t, n, 1.3, 0.4, z_eave)
        add_cyl_o1(bm, (tc_pt[0], tc_pt[1], z_eave + 0.9), 2.15, 2.05, 1.8, segs=10, mat_idx=4)
        add_uv_sphere_o1(bm, (tc_pt[0], tc_pt[1], z_eave + 1.9), (2.25, 2.25, 1.75), segs=10, rings=6, mat_idx=4)
        add_cyl_o1(bm, (tc_pt[0], tc_pt[1], z_eave + 4.1), 0.78, 0.62, 1.8, segs=8, mat_idx=4)
        add_cyl_o1(bm, (tc_pt[0], tc_pt[1], z_eave + 5.7), 0.72, 0.04, 1.6, segs=8, mat_idx=4)
        _add_flagpole(bm, tc_pt[0], tc_pt[1], z_eave + 6.4, 5.2, 7, 11, t)

        # Section B (s=4.2..9.8): cream sandstone projecting 2-bay risalit + 2 stacked balconies + dormer
        _ebox(bm, p0, t, n, yaw, 4.2, 9.8, z_gf, z_eave + 0.25, -0.2, 0.36, 1)
        for zi, (z0, z1) in enumerate(((5.3, 8.0), (9.3, 11.9), (13.3, 15.6))):
            for bs in (5.7, 8.3):
                _add_rect_window(
                    bm, p0, t, n, yaw, bs, 1.55, z0, z1, 0.36, 9,
                    6 if (zi == 1 and bs > 7.0) else 5, 7, 9, pediment="arch" if zi == 0 else "lintel",
                )
        _add_balcony(bm, p0, t, n, yaw, 7.0, 2.55, 8.95, 0.36, 1, 7, depth=0.92)
        _add_balcony(bm, p0, t, n, yaw, 7.0, 2.55, 12.95, 0.36, 1, 7, depth=0.92)
        _add_stepped_gable(bm, p0, t, n, yaw, 7.0, 3.6, z_eave + 0.1, z_eave + 3.2, 0.36, 1, 9, 4, 5, steps=2, pinnacles=False)

        # Section C (s=9.8..22.8): 5-bay red-brick wing + copper roof + 6 arched slate dormers
        _ebox(bm, p0, t, n, yaw, 9.6, 23.0, z_eave, z_eave + 3.4, -4.6, 0.05, 4)
        for i in range(5):
            bs = 11.1 + i * 2.55
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.38, 5.4, 7.9, 0.0, 1, 6 if i in (1, 3) else 5, 7, 1, pediment="tri" if i == 2 else "lintel")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.38, 9.4, 11.8, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.32, 13.4, 15.6, 0.0, 1, 6 if i == 2 else 5, 7, 1, pediment="lintel")
        _add_balcony(bm, p0, t, n, yaw, 16.2, 2.65, 8.95, 0.0, 1, 7, depth=0.88)
        for i in range(6):
            ds = 10.6 + i * 2.15
            _add_dormer_arched(bm, p0, t, n, yaw, ds, z_eave + 0.25, 0.15, 3, 5, 1, w=1.42, h=1.80)

        # Section D (s=22.8..29.8): Stadium stepped 1891 red-brick gable + cream decorative friezes
        _ebox(bm, p0, t, n, yaw, 22.8, 29.8, z_gf, z_eave + 0.2, -0.2, 0.30, 0)
        _ebox(bm, p0, t, n, yaw, 22.9, 29.7, 8.35, 9.05, 0.24, 0.38, 10)
        _ebox(bm, p0, t, n, yaw, 22.9, 29.7, 12.35, 13.05, 0.24, 0.38, 10)
        for zi, (z0, z1) in enumerate(((5.4, 7.9), (9.4, 11.8), (13.4, 15.6))):
            for bs in (24.2, 26.3, 28.4):
                _add_rect_window(bm, p0, t, n, yaw, bs, 1.32, z0, z1, 0.30, 1, 6 if (zi == 0 and bs == 26.3) else 5, 7, 1, pediment="lintel")
        _add_stepped_gable(bm, p0, t, n, yaw, 26.3, 6.8, z_eave + 0.15, z_eave + 6.4, 0.30, 0, 1, 4, 5, steps=4, arched_top=False, pinnacles=True)

        # Section E (s=29.8..35.9): Cream carved sandstone bay + angled awnings + stepped gable
        _ebox(bm, p0, t, n, yaw, 29.8, L, z_gf, z_eave + 0.15, -0.2, 0.34, 1)
        _ebox(bm, p0, t, n, yaw, 30.0, L - 0.15, 8.35, 9.10, 0.30, 0.42, 9)
        _ebox(bm, p0, t, n, yaw, 30.0, L - 0.15, 12.35, 13.10, 0.30, 0.42, 9)
        for bs in (31.0, 32.85, 34.7):
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.26, 5.4, 7.9, 0.34, 9, 5, 7, 1, pediment="none")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.26, 9.4, 11.8, 0.34, 9, 5, 7, 1, pediment="none")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.26, 13.4, 15.6, 0.34, 9, 6 if bs == 32.85 else 5, 7, 1, pediment="none")
            # Angled pale sun-blind awnings on 2nd floor (distinct in 01b!)
            _add_curved_awning(bm, p0, t, n, yaw, bs, 1.38, 7.85, 0.36, m_awning=1, proj=0.58, drop=0.85)
        _add_stepped_gable(bm, p0, t, n, yaw, 32.85, 5.4, z_eave + 0.1, z_eave + 4.8, 0.34, 1, 9, 4, 5, steps=3, arched_top=False, pinnacles=True)

        # Rooftop flagpoles along ridge (anchored deep inside roof slope so zero gap)
        for fs in (15.5, 19.0, 22.8):
            fp = _ew_pt(p0, t, n, fs, -4.2, 19.0)
            _add_flagpole(bm, fp[0], fp[1], 19.0, 8.4, 7, 11, t)

    # Secondary west/east/north walls (regular relief windows so 360° views stay rich)
    for i in range(len(pts)):
        if i == s_idx:
            continue
        p0, p1 = pts[i], pts[(i + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        if L < 9.0:
            continue
        n_bays = max(2, int(L / 3.4))
        bw = L / n_bays
        _ebox(bm, p0, t, n, yaw, -0.05, L + 0.05, z_eave - 0.32, z_eave + 0.08, -0.1, 0.34, 1)
        _ebox(bm, p0, t, n, yaw, -0.05, L + 0.05, z_gf - 0.18, z_gf + 0.14, -0.1, 0.24, 1)
        for bi in range(n_bays):
            sc = (bi + 0.5) * bw
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.35, 5.5, 7.9, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.35, 9.5, 11.8, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.30, 13.5, 15.6, 0.0, 1, 5, 7, 1, pediment="lintel")

    # Chimneys
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    add_box_o1(bm, (cx - 4.0, cy - 3.0, 22.8), (1.3, 1.0, 3.6), mat_idx=0)
    add_box_o1(bm, (cx + 5.5, cy - 4.5, 22.6), (1.3, 1.0, 3.4), mat_idx=0)

    return finalize_bmesh(bm, "Hero_Holmstromska_Huset", mat_list, col)


# ---------------------------------------------------------------------------
# 2. GRANSKA HUSET (way/84916585) — North hero east half (1891 gable + tower)
# ---------------------------------------------------------------------------

def _build_granska(bldg: dict, col: bpy.types.Collection, lm: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mat_list = [
        lm["brick_red"],          # 0
        lm["stone_cream"],        # 1
        lm["stone_granite_base"], # 2
        lm["roof_slate"],         # 3
        lm["copper_verdigris"],   # 4
        lm["glass_dark"],         # 5
        lm["glass_warm"],         # 6
        lm["iron_dark"],          # 7
        lm["awning_black"],       # 8
        lm["brick_ornament"],     # 9
        lm["lamp_glow"],          # 10
        lm["flag_white"],         # 11
    ]
    bm = bmesh.new()
    pts = ensure_ccw(bldg["footprint"])
    z_gf = 4.6
    z_eave = 16.8

    add_prism_o1(bm, pts, 0.0, 0.85, mat_idx=2)
    add_prism_o1(bm, pts, 0.85, z_gf, mat_idx=1)
    add_prism_o1(bm, pts, z_gf, z_eave, mat_idx=0)
    _add_pitched_roof_poly(bm, pts, z_eave, 22.0, inset=5.2, m_roof=3)

    s_idx = _find_edge_by_normal(pts, (-0.21, -0.98), min_len=20.0)
    if s_idx is not None:
        p0, p1 = pts[s_idx], pts[(s_idx + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        if t[0] < 0:
            p0, p1 = p1, p0
            t = (-t[0], -t[1])
            yaw = math.atan2(t[1], t[0])

        # Horizontal stringcourses & eaves cornice
        for zc, th, pr in ((z_gf, 0.34, 0.30), (8.65, 0.22, 0.20), (12.65, 0.22, 0.20), (z_eave - 0.10, 0.42, 0.48)):
            _ebox(bm, p0, t, n, yaw, -0.1, L + 0.1, zc - th * 0.5, zc + th * 0.5, -0.1, pr, 1)

        # Ground floor: rusticated cream sandstone round-arched arcade
        n_gf = 9
        bw_gf = L / n_gf
        for i in range(n_gf):
            sc = (i + 0.5) * bw_gf
            warm = 6 if (i in (1, 3, 4, 7)) else 5
            aw = min(bw_gf * 0.72, 2.55)
            _add_arched_window(bm, p0, t, n, yaw, sc, aw, 0.55, 3.85, 0.0, 1, warm, 7, 1, arch_segs=7, sill_proj=0.14)
            if i in (0, 1, 2):
                _add_curved_awning(bm, p0, t, n, yaw, sc, aw + 0.22, 3.65, 0.04, m_awning=8, proj=0.90, drop=0.86)

        # Slender cylindrical red-brick corner turret at seam with Holmströmska (s ≈ 0.35)
        tp = _ew_pt(p0, t, n, 0.35, 0.42, z_eave - 1.4)
        add_cyl_o1(bm, (tp[0], tp[1], z_eave - 1.4), 0.72, 0.72, 6.2, segs=12, mat_idx=0)
        add_cyl_o1(bm, (tp[0], tp[1], z_eave + 1.85), 0.80, 0.80, 0.24, segs=12, mat_idx=1)
        add_cyl_o1(bm, (tp[0], tp[1], z_eave + 3.45), 0.76, 0.04, 3.0, segs=12, mat_idx=4)

        # Connector bay (s=0..6.0): 2-bay red brick + balcony
        for bs in (2.1, 4.4):
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.40, 5.4, 7.9, 0.0, 1, 6 if bs > 3.5 else 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.40, 9.4, 11.8, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.35, 13.4, 15.6, 0.0, 1, 5, 7, 1, pediment="lintel")
        _add_balcony(bm, p0, t, n, yaw, 3.25, 3.0, 5.05, 0.0, 1, 7, depth=0.86)

        # Hero 1891 tall stepped red-brick gable (s=6.0..17.0) with semicircular attic window
        _ebox(bm, p0, t, n, yaw, 6.0, 17.0, z_gf, z_eave + 0.25, -0.2, 0.36, 0)
        for zi, (z0, z1) in enumerate(((5.3, 7.95), (9.3, 11.9), (13.3, 15.65))):
            for bs in (8.1, 11.5, 14.9):
                _add_rect_window(
                    bm, p0, t, n, yaw, bs, 1.55, z0, z1, 0.36, 1,
                    6 if (zi == 0 or (zi == 1 and bs == 11.5)) else 5, 7, 1, pediment="arch" if zi == 0 else "lintel",
                )
        _add_balcony(bm, p0, t, n, yaw, 11.5, 2.85, 8.95, 0.36, 1, 7, depth=0.95)
        _add_balcony(bm, p0, t, n, yaw, 11.5, 2.85, 12.95, 0.36, 1, 7, depth=0.95)
        _add_stepped_gable(
            bm, p0, t, n, yaw, 11.5, 10.6, z_eave + 0.2, z_eave + 8.2, 0.36,
            0, 1, 4, 5, steps=5, arched_top=True, pinnacles=True,
        )

        # East red-brick wing (s=17.0..26.0): 3 bays + arched dormers
        for i in range(3):
            bs = 18.8 + i * 2.8
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.42, 5.4, 7.9, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.42, 9.4, 11.8, 0.0, 1, 6 if i == 1 else 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, bs, 1.36, 13.4, 15.6, 0.0, 1, 5, 7, 1, pediment="lintel")
        for ds in (19.6, 23.2):
            _add_dormer_arched(bm, p0, t, n, yaw, ds, z_eave + 0.25, 0.15, 3, 5, 1, w=1.45, h=1.85)

        # MONUMENTAL SE CORNER TOWER (s=26.0..34.1): steep green-copper pyramidal roof + lantern belfry cupola!
        _ebox(bm, p0, t, n, yaw, 26.0, L + 0.2, z_gf, z_eave + 0.85, -7.8, 0.50, 0)
        _ebox(bm, p0, t, n, yaw, 25.85, L + 0.35, z_eave + 0.65, z_eave + 1.15, -7.95, 0.68, 1)
        for zi, (z0, z1) in enumerate(((5.3, 8.0), (9.3, 11.9), (13.3, 15.8))):
            for bs in (28.2, 31.8):
                _add_rect_window(bm, p0, t, n, yaw, bs, 1.45, z0, z1, 0.50, 1, 6 if zi == 0 else 5, 7, 1, pediment="lintel")
        # Steep pyramidal copper tower roof
        tw_c = _ew_pt(p0, t, n, 30.1, -3.6, z_eave + 1.1)
        add_cyl_o1(bm, (tw_c[0], tw_c[1], z_eave + 4.9), 5.65, 1.55, 7.6, segs=4, rot_z=yaw + math.pi * 0.25, mat_idx=4)
        # 4 corner mini-turret pinnacles on tower base
        for ds in (-3.6, 3.6):
            for dd in (-3.6, 3.6):
                cp = _ew_pt(p0, t, n, 30.1 + ds, -3.6 + dd, z_eave + 1.2)
                add_cyl_o1(bm, (cp[0], cp[1], z_eave + 2.2), 0.58, 0.54, 2.2, segs=8, mat_idx=0)
                add_cyl_o1(bm, (cp[0], cp[1], z_eave + 4.1), 0.62, 0.04, 1.8, segs=8, mat_idx=4)
        # Illuminated octagonal lantern belfry cupola + spire reaching z≈30.4m!
        add_cyl_o1(bm, (tw_c[0], tw_c[1], z_eave + 9.2), 1.42, 1.42, 1.85, segs=8, mat_idx=4)
        add_cyl_o1(bm, (tw_c[0], tw_c[1], z_eave + 9.2), 1.18, 1.18, 1.15, segs=8, mat_idx=10)
        add_uv_sphere_o1(bm, (tw_c[0], tw_c[1], z_eave + 10.2), (1.50, 1.50, 1.05), segs=8, rings=5, mat_idx=4)
        add_cyl_o1(bm, (tw_c[0], tw_c[1], z_eave + 11.7), 0.28, 0.03, 2.2, segs=8, mat_idx=4)
        add_cyl_o1(bm, (tw_c[0], tw_c[1], z_eave + 13.4), 0.03, 0.02, 1.6, segs=6, mat_idx=7)

    # Secondary facades (east street-facing edge etc.)
    for i in range(len(pts)):
        if i == s_idx:
            continue
        p0, p1 = pts[i], pts[(i + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        if L < 9.0:
            continue
        n_bays = max(2, int(L / 3.5))
        bw = L / n_bays
        _ebox(bm, p0, t, n, yaw, -0.05, L + 0.05, z_eave - 0.32, z_eave + 0.08, -0.1, 0.34, 1)
        _ebox(bm, p0, t, n, yaw, -0.05, L + 0.05, z_gf - 0.18, z_gf + 0.14, -0.1, 0.24, 1)
        for bi in range(n_bays):
            sc = (bi + 0.5) * bw
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.38, 5.5, 7.9, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.38, 9.5, 11.8, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.32, 13.5, 15.6, 0.0, 1, 5, 7, 1, pediment="lintel")

    return finalize_bmesh(bm, "Hero_Granska_Huset", mat_list, col)


# ---------------------------------------------------------------------------
# 3. TEMPOHUSET / ÅHLÉNS (way/92481445) — North-west modernist stone block
# ---------------------------------------------------------------------------

def _build_tempohuset(bldg: dict, col: bpy.types.Collection, lm: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mat_list = [
        lm["stone_buff"],         # 0
        lm["stone_grey"],         # 1
        lm["stone_granite_base"], # 2
        lm["copper_verdi_light"], # 3
        lm["glass_dark"],         # 4
        lm["glass_warm"],         # 5
        lm["iron_dark"],          # 6
        lm["stone_cream"],        # 7
    ]
    bm = bmesh.new()
    pts = ensure_ccw(bldg["footprint"])
    z_gf = 4.4
    z_eave = 15.6

    add_prism_o1(bm, pts, 0.0, 0.5, mat_idx=2)
    add_prism_o1(bm, pts, 0.5, z_gf, mat_idx=1)
    add_prism_o1(bm, pts, z_gf, z_eave, mat_idx=0)
    _add_pitched_roof_poly(bm, pts, z_eave, 18.2, inset=4.5, m_roof=3)

    for i in range(len(pts)):
        p0, p1 = pts[i], pts[(i + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        if L < 8.0:
            continue
        # Parapet + projecting modernist ground-floor canopy slab
        _ebox(bm, p0, t, n, yaw, -0.1, L + 0.1, z_eave - 0.15, z_eave + 0.55, -0.25, 0.22, 1)
        _ebox(bm, p0, t, n, yaw, -0.1, L + 0.1, z_gf - 0.22, z_gf + 0.10, -0.1, 1.35, 1)
        # Storefront ribbon glazing with stone piers
        n_bays = max(3, int(L / 3.8))
        bw = L / n_bays
        for bi in range(n_bays):
            sc = (bi + 0.5) * bw
            _ebox(bm, p0, t, n, yaw, sc - bw * 0.42, sc + bw * 0.42, 0.45, z_gf - 0.30, -0.14, -0.02, 5 if bi % 2 == 0 else 4)
            _ebox(bm, p0, t, n, yaw, sc - bw * 0.5 - 0.12, sc - bw * 0.5 + 0.12, 0.45, z_gf, -0.06, 0.12, 1)
            # Upper 3 storeys: crisp square/rectangular recessed grid windows
            for zi, (z0, z1) in enumerate(((5.6, 7.6), (9.0, 11.0), (12.4, 14.3))):
                _add_rect_window(bm, p0, t, n, yaw, sc, bw * 0.56, z0, z1, 0.0, 7, 4, 6, 1, pediment="none", sill_proj=0.14)
        # Subtle vertical facade pilaster ribs
        for bi in range(n_bays + 1):
            ps = bi * bw
            _ebox(bm, p0, t, n, yaw, ps - 0.16, ps + 0.16, z_gf + 0.1, z_eave - 0.1, -0.05, 0.16, 1)

    return finalize_bmesh(bm, "North_Tempohuset", mat_list, col)


# ---------------------------------------------------------------------------
# 4. STADSHUSET (rel/1268716/w84916628) — South hero neoclassical civic palace
# ---------------------------------------------------------------------------

def _build_stadshuset(bldg: dict, col: bpy.types.Collection, lm: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mat_list = [
        lm["stadshuset_stucco"],  # 0  pale cream-white classical stucco
        lm["stone_cream"],        # 1  pilasters / cornices / trim
        lm["stone_granite_base"], # 2  rusticated granite plinth
        lm["copper_verdi_light"], # 3  light verdigris copper hipped roof
        lm["glass_dark"],         # 4  dark reflective glazing
        lm["glass_warm"],         # 5  warm interior glow
        lm["iron_dark"],          # 6  wrought-iron mullions / railings
        lm["flag_white"],         # 7  flag pennants
    ]
    bm = bmesh.new()
    pts = ensure_ccw(bldg["footprint"])
    z_plinth = 0.95
    z_gf = 5.65       # Ground floor (rusticated)
    z_pn = 11.20      # Piano nobile (tall arched windows)
    z_eave = 16.00    # 3rd floor top
    z_para = 17.35    # Rooftop parapet / balustrade

    # Solid core
    add_prism_o1(bm, pts, 0.0, z_plinth, mat_idx=2)
    add_prism_o1(bm, pts, z_plinth, z_eave, mat_idx=0)
    # Bold projecting dentil cornice + shallow hipped light-verdigris green copper roof
    _add_pitched_roof_poly(bm, pts, z_eave + 0.35, 22.2, inset=9.5, m_roof=3)

    # Identify north-facing plaza segments (normal ≈ (0.24, 0.97))
    north_edges = []
    for i in range(len(pts)):
        L, t, n, yaw = _edge_frame(pts[i], pts[(i + 1) % len(pts)])
        if L >= 6.0 and (n[0] * 0.24 + n[1] * 0.97) > 0.80:
            north_edges.append(i)

    # Sort north edges West -> East to identify central portico pair!
    north_edges.sort(key=lambda idx: 0.5 * (pts[idx][0] + pts[(idx + 1) % len(pts)][0]))
    center_edges = set(north_edges[2:4]) if len(north_edges) >= 6 else set()

    for i in range(len(pts)):
        p0, p1 = pts[i], pts[(i + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        if L < 3.6:
            continue

        is_north = i in north_edges
        is_center = i in center_edges

        # Horizontal classical rustication bands & stringcourses
        for zr in (1.9, 2.85, 3.8, 4.75):
            _ebox(bm, p0, t, n, yaw, -0.04, L + 0.04, zr - 0.06, zr + 0.06, -0.04, 0.09, 1)
        _ebox(bm, p0, t, n, yaw, -0.1, L + 0.1, z_gf - 0.18, z_gf + 0.16, -0.1, 0.36, 1)
        _ebox(bm, p0, t, n, yaw, -0.1, L + 0.1, z_pn - 0.16, z_pn + 0.14, -0.1, 0.30, 1)
        # Bold eaves cornice & dentil row
        _ebox(bm, p0, t, n, yaw, -0.12, L + 0.12, z_eave - 0.35, z_eave + 0.08, -0.1, 0.62, 1)
        _ebox(bm, p0, t, n, yaw, -0.12, L + 0.12, z_eave + 0.08, z_eave + 0.36, -0.1, 0.80, 1)
        if L >= 7.0:
            n_dent = int(L / 0.90)
            for di in range(n_dent):
                ds = (di + 0.5) * (L / n_dent)
                _ebox(bm, p0, t, n, yaw, ds - 0.14, ds + 0.14, z_eave - 0.52, z_eave - 0.32, 0.0, 0.42, 1)
        # Rooftop stone parapet wall
        _ebox(bm, p0, t, n, yaw, -0.05, L + 0.05, z_eave + 0.36, z_para, -0.35, 0.18, 0)
        _ebox(bm, p0, t, n, yaw, -0.08, L + 0.08, z_para, z_para + 0.22, -0.40, 0.26, 1)

        # Window bays
        n_bays = max(1, int(round(L / 3.25)))
        bw = L / n_bays
        for bi in range(n_bays):
            sc = (bi + 0.5) * bw
            # Ground floor: round-arched windows / central portals
            if is_center and bi == 0:
                _add_arched_window(bm, p0, t, n, yaw, sc, min(bw * 0.62, 2.0), z_plinth + 0.1, z_gf - 0.75, 0.0, 1, 5, 6, 1, arch_segs=8)
            else:
                _add_arched_window(bm, p0, t, n, yaw, sc, min(bw * 0.50, 1.52), z_plinth + 0.85, z_gf - 0.85, 0.0, 1, 4, 6, 1, arch_segs=7)
            # Piano nobile (2nd floor): tall grand round-arched windows
            _add_arched_window(
                bm, p0, t, n, yaw, sc, min(bw * 0.52, 1.62), z_gf + 0.85, z_pn - 0.75, 0.0,
                1, 5 if (is_north and (bi + i) % 4 == 0) else 4, 6, 1, arch_segs=8, sill_proj=0.26,
            )
            # 3rd floor: crisp rectangular windows with classical lintels
            _add_rect_window(
                bm, p0, t, n, yaw, sc, min(bw * 0.48, 1.48), z_pn + 0.85, z_eave - 1.15, 0.0,
                1, 4, 6, 1, pediment="lintel", double_mullion=True, sill_proj=0.22,
            )

        # Giant-order classical pilasters between bays on north & main side facades
        if is_north or L >= 10.0:
            for bi in range(n_bays + 1):
                ps = bi * bw
                pw = 0.28 if (is_north and (bi in (0, n_bays) or is_center)) else 0.19
                _ebox(bm, p0, t, n, yaw, ps - pw, ps + pw, z_gf + 0.16, z_eave - 0.40, -0.05, 0.26 if is_center else 0.19, 1)
                # Pilaster base & Corinthian-style capital block
                _ebox(bm, p0, t, n, yaw, ps - pw * 1.25, ps + pw * 1.25, z_gf + 0.16, z_gf + 0.52, -0.05, 0.31, 1)
                _ebox(bm, p0, t, n, yaw, ps - pw * 1.32, ps + pw * 1.32, z_eave - 0.88, z_eave - 0.40, -0.05, 0.34, 1)

    # Central neoclassical triangular pediment spanning the twin central north edges
    if len(north_edges) >= 4:
        e_l, e_r = north_edges[2], north_edges[3]
        p_a = pts[e_l]
        p_b = pts[(e_r + 1) % len(pts)]
        L_c, t_c, n_c, yaw_c = _edge_frame(p_a, p_b)
        ped_w = min(L_c * 0.92, 16.0)
        sc_c = L_c * 0.5
        steps = 8
        for si in range(steps):
            frac = si / steps
            sw = ped_w * (1.0 - frac * 0.90)
            zb = z_para + 0.15 + si * 0.34
            _ebox(bm, p_a, t_c, n_c, yaw_c, sc_c - sw * 0.5, sc_c + sw * 0.5, zb, zb + 0.36, -0.65, 0.42, 0 if si < steps - 1 else 1)
        _ebox(bm, p_a, t_c, n_c, yaw_c, sc_c - ped_w * 0.52, sc_c + ped_w * 0.52, z_para + 0.05, z_para + 0.30, -0.68, 0.56, 1)
        # Central flagpole on pediment roof (anchored deep inside roof slope/pediment)
        fp = _ew_pt(p_a, t_c, n_c, sc_c, -4.0, 17.2)
        _add_flagpole(bm, fp[0], fp[1], 17.2, 12.1, 6, 7, t_c)

    # Secondary roof flagpoles visible in 02_stora_torget_stadshuset.jpg (anchored inside roof)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    _add_flagpole(bm, cx - 16.0, cy + 4.0, 16.8, 11.2, 6, 7, (0.97, -0.23))
    _add_flagpole(bm, cx + 16.0, cy - 3.5, 16.8, 11.2, 6, 7, (0.97, -0.23))

    return finalize_bmesh(bm, "Hero_Stadshuset", mat_list, col)


# ---------------------------------------------------------------------------
# 5. BERNSKA HUSET (way/92481447) — North-west Neo-Renaissance corner block
# ---------------------------------------------------------------------------

def _build_bernska(bldg: dict, col: bpy.types.Collection, lm: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mat_list = [
        lm["stone_ochre"],        # 0
        lm["stone_cream"],        # 1
        lm["stone_granite_base"], # 2
        lm["roof_slate"],         # 3
        lm["copper_verdigris"],   # 4
        lm["glass_dark"],         # 5
        lm["glass_warm"],         # 6
        lm["iron_dark"],          # 7
        lm["awning_green"],       # 8
    ]
    bm = bmesh.new()
    pts = ensure_ccw(bldg["footprint"])
    z_gf = 4.4
    z_eave = 14.0

    add_prism_o1(bm, pts, 0.0, 0.75, mat_idx=2)
    add_prism_o1(bm, pts, 0.75, z_gf, mat_idx=1)
    add_prism_o1(bm, pts, z_gf, z_eave, mat_idx=0)
    _add_pitched_roof_poly(bm, pts, z_eave, 18.2, inset=4.2, m_roof=3)

    for i in range(len(pts)):
        p0, p1 = pts[i], pts[(i + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        if L < 6.0:
            continue
        _ebox(bm, p0, t, n, yaw, -0.06, L + 0.06, z_gf - 0.2, z_gf + 0.14, -0.08, 0.28, 1)
        _ebox(bm, p0, t, n, yaw, -0.06, L + 0.06, 8.95, 9.20, -0.08, 0.20, 1)
        _ebox(bm, p0, t, n, yaw, -0.08, L + 0.08, z_eave - 0.34, z_eave + 0.08, -0.1, 0.42, 1)
        n_bays = max(2, int(L / 3.4))
        bw = L / n_bays
        for bi in range(n_bays):
            sc = (bi + 0.5) * bw
            _add_arched_window(bm, p0, t, n, yaw, sc, min(bw * 0.62, 2.0), 0.6, 3.7, 0.0, 1, 6 if bi % 3 == 0 else 5, 7, 1)
            if L > 14.0 and bi % 2 == 0:
                _add_curved_awning(bm, p0, t, n, yaw, sc, min(bw * 0.66, 2.15), 3.6, 0.04, 8, proj=0.80, drop=0.72)
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.38, 5.2, 7.9, 0.0, 1, 5, 7, 1, pediment="tri" if bi % 3 == 1 else "lintel")
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.32, 9.9, 12.6, 0.0, 1, 6 if bi == 1 else 5, 7, 1, pediment="lintel")
            if L > 14.0 and bi % 2 == 1:
                _add_dormer_arched(bm, p0, t, n, yaw, sc, z_eave + 0.2, 0.1, 3, 5, 1)
        if L > 20.0:
            _add_balcony(bm, p0, t, n, yaw, L * 0.5, 2.8, 4.95, 0.0, 1, 7, depth=0.82)

    return finalize_bmesh(bm, "North_Bernska_Huset", mat_list, col)


# ---------------------------------------------------------------------------
# 6. CENTRALHOTELLET (way/84916419) — South-east adjacent to Stadshuset
# ---------------------------------------------------------------------------

def _build_centralhotellet(bldg: dict, col: bpy.types.Collection, lm: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mat_list = [
        lm["brick_warm"],         # 0
        lm["stone_cream"],        # 1
        lm["stone_granite_base"], # 2
        lm["roof_slate"],         # 3
        lm["copper_verdigris"],   # 4
        lm["glass_dark"],         # 5
        lm["glass_warm"],         # 6
        lm["iron_dark"],          # 7
        lm["awning_red"],         # 8
    ]
    bm = bmesh.new()
    pts = ensure_ccw(bldg["footprint"])
    z_gf = 4.5
    z_eave = 16.0

    add_prism_o1(bm, pts, 0.0, 0.75, mat_idx=2)
    add_prism_o1(bm, pts, 0.75, z_gf, mat_idx=1)
    add_prism_o1(bm, pts, z_gf, z_eave, mat_idx=0)
    _add_pitched_roof_poly(bm, pts, z_eave, 20.4, inset=4.8, m_roof=3)

    for i in range(len(pts)):
        p0, p1 = pts[i], pts[(i + 1) % len(pts)]
        L, t, n, yaw = _edge_frame(p0, p1)
        if L < 6.0:
            continue
        for zc, th, pr in ((z_gf, 0.30, 0.28), (8.45, 0.20, 0.18), (12.25, 0.20, 0.18), (z_eave - 0.12, 0.40, 0.46)):
            _ebox(bm, p0, t, n, yaw, -0.06, L + 0.06, zc - th * 0.5, zc + th * 0.5, -0.08, pr, 1)
        n_bays = max(2, int(L / 3.45))
        bw = L / n_bays
        for bi in range(n_bays):
            sc = (bi + 0.5) * bw
            _add_arched_window(bm, p0, t, n, yaw, sc, min(bw * 0.64, 2.1), 0.6, 3.85, 0.0, 1, 6 if bi % 2 == 0 else 5, 7, 1)
            if L > 14.0 and bi % 2 == 1:
                _add_curved_awning(bm, p0, t, n, yaw, sc, min(bw * 0.68, 2.2), 3.65, 0.04, 8, proj=0.85, drop=0.75)
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.38, 5.25, 7.85, 0.0, 1, 6 if bi == 0 else 5, 7, 1, pediment="arch")
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.38, 9.15, 11.65, 0.0, 1, 5, 7, 1, pediment="lintel")
            _add_rect_window(bm, p0, t, n, yaw, sc, 1.32, 12.95, 15.10, 0.0, 1, 5, 7, 1, pediment="lintel")
            if L > 14.0 and bi % 2 == 0:
                _add_dormer_arched(bm, p0, t, n, yaw, sc, z_eave + 0.25, 0.1, 3, 5, 1)
        if L > 16.0:
            _add_balcony(bm, p0, t, n, yaw, L * 0.5, 2.9, 8.75, 0.0, 1, 7, depth=0.86)

    return finalize_bmesh(bm, "South_Centralhotellet", mat_list, col)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def build_north_south(
    city: dict,
    align: dict,
    col: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> list[bpy.types.Object]:
    """Build all 6 North & South heritage buildings around Stora Torget."""
    del align  # Exact world-meter OSM footprints already lie on the true street grid.
    lm = _ensure_local_mats(mats)
    by_id = {b["id"]: b for b in city.get("buildings", [])}

    builders = (
        ("way/84916372", _build_holmstromska),
        ("way/84916585", _build_granska),
        ("way/92481445", _build_tempohuset),
        ("way/92481447", _build_bernska),
        ("rel/1268716/w84916628", _build_stadshuset),
        ("way/84916419", _build_centralhotellet),
    )
    objs: list[bpy.types.Object] = []
    for bid, fn in builders:
        bldg = by_id.get(bid)
        if bldg is None:
            print(f"[facade_north_south] WARNING: missing OSM building {bid}")
            continue
        obj = fn(bldg, col, lm)
        objs.append(obj)
        print(f"[facade_north_south] Built {obj.name} ({bid}): {len(obj.data.vertices)} verts, {len(obj.data.polygons)} faces")
    return objs
