"""Hero 3D heritage facade module for Hirschska huset (1890, west edge of Stora Torget).

Photo-verified against:
  - refs/by_building/hirschska_huset/local_01_stenstan_hirschska.jpg (full east facade)
  - refs/by_building/hirschska_huset/local_hirschska_1.jpg & _2.jpg
  - refs/by_building/hirschska_huset/wm_hirschka_huset.jpg (raking sunny view)
  - refs/by_building/hirschska_huset/wm_hirschska_huset_sundsvall_02.jpg (clock tower & lantern close-up)
  - refs/by_building/hirschska_huset/wm_hirschska_huset_sundsvall_07.jpg, _16.jpg, _17.jpg (corner turrets)

Architectural summary (OSM way/208415906, 1374.7 m2 E-shaped footprint):
  - 60.3m symmetrical east front with 23 main bays + 2 chamfered turret corners (4.3m each):
      [SE chamfer] [2 end] [5 left risalit] [3 curtain] [3 central clock tower] [3 curtain] [5 right risalit] [2 end] [NE chamfer]
  - 4 main storeys + steep patinated grey-green zinc/copper mansard attic roof:
      * Floor 1 (ground): rusticated cream-ochre ashlar, round-arched storefronts & red domed/sloped awnings
      * Floor 2: alternating red-brick & cream-stone horizontal banding, round-arched windows with keystones
      * Floor 3 (piano nobile): warm terracotta brick, round-arched windows, circular stone medallions,
        3-bay wrought-iron balconies on stone corbels across both risalits & central tower
      * Floor 4: warm brick, rectangular windows with lintel hoods, vertical stone cartouche panels,
        rich dentiled entablature & projecting cornice
  - Roofline & towers:
      * Two matching 5-bay risalit scroll gables with tripartite (3) arched attic windows, obelisk pinnacles,
        flat mansard deck with wrought-iron roof cresting, and flagpoles
      * Arched curved zinc dormers flanking gables & across curtain walls
      * Central square brick clock-tower attic with paired (bifora) arched windows, bell-shaped ribbed dome,
        circular clock dormer with hands & Roman frame, open octagonal arched lantern, balustrade with gilded
        knobs, needle spire, and gilded winged weathervane finial
      * Two matching chamfered corner turrets with fishscale curved domes, oculus dormers, corner pinnacles,
        slender tapering spires, and 1890 weathervane flags
  - Side street facades (Torggatan north, Storgatan south) & west courtyard wings receive full 3D relief
    on the exact real-world OSM footprint polygon.

Strictly O(1) bmesh insertion via builders.common helpers (no create_cube loops, no recalc_face_normals).
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh
import bpy

from .common import (
    add_box_o1,
    add_cyl_o1,
    add_quad_o1,
    add_uv_sphere_o1,
    ensure_ccw,
    finalize_bmesh,
    _make_running_brick_mat,
    _make_solid_mat,
)

HANDLED_IDS: set[str] = {"way/208415906"}

# Exact storey elevations (meters above plaza ground z=0.0)
Z_PLINTH = 0.65
Z_F1_TOP = 4.95
Z_BELT1_TOP = 5.45
Z_F2_TOP = 9.15
Z_BELT2_TOP = 9.60
Z_F3_TOP = 13.55
Z_BELT3_TOP = 13.95
Z_F4_TOP = 17.05
Z_CORNICE_TOP = 18.10
Z_MANSARD_TOP = 22.05

# Material slot indices in local mat_list
M_BRICK = 0
M_STONE = 1
M_BUFF = 2
M_GRANITE = 3
M_ZINC = 4
M_GLASS_DARK = 5
M_GLASS_WARM = 6
M_IRON = 7
M_WOOD = 8
M_GOLD = 9
M_CLOCK = 10
M_AWNING = 11
M_FLAG = 12


# ---------------------------------------------------------------------------
# Local facade-plane coordinate helpers
# ---------------------------------------------------------------------------

def _frame(p0: tuple[float, float], p1: tuple[float, float]):
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    L = math.hypot(dx, dy)
    tx, ty = dx / L, dy / L
    # Outward right-hand normal for CCW polygon
    nx, ny = ty, -tx
    yaw = math.atan2(dy, dx)
    return L, (tx, ty), (nx, ny), yaw


def _pt(p0: tuple[float, float], t: tuple[float, float], n: tuple[float, float],
        s: float, d: float, z: float) -> tuple[float, float, float]:
    return (p0[0] + t[0] * s + n[0] * d,
            p0[1] + t[1] * s + n[1] * d,
            z)


def _lbox(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
          s0: float, s1: float, d0: float, d1: float, z0: float, z1: float,
          mat_idx: int) -> None:
    """Place an O(1) oriented box in facade-local (along s, outward d, up z) coords."""
    if s1 - s0 < 1e-4 or d1 - d0 < 1e-4 or z1 - z0 < 1e-4:
        return
    sc = 0.5 * (s0 + s1)
    dc = 0.5 * (d0 + d1)
    zc = 0.5 * (z0 + z1)
    cx = p0[0] + t[0] * sc + n[0] * dc
    cy = p0[1] + t[1] * sc + n[1] * dc
    add_box_o1(bm, (cx, cy, zc), (s1 - s0, d1 - d0, z1 - z0), rot_z=yaw, mat_idx=mat_idx)


def _lcyl(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
          s: float, d: float, z: float,
          r1: float, r2: float, h: float, segs: int, mat_idx: int,
          rot_x: float = 0.0, rot_y: float = 0.0) -> None:
    cx, cy, cz = _pt(p0, t, n, s, d, z)
    add_cyl_o1(bm, (cx, cy, cz), r1, r2, h, segs=segs,
               rot_x=rot_x, rot_y=rot_y, rot_z=yaw, mat_idx=mat_idx)


def _larch_band(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                sc: float, d_in: float, d_out: float, z_spring: float,
                rx: float, rz: float, thick: float, segs: int, mat_idx: int) -> None:
    """3D semicircular stone arch ring extruded between d_in..d_out."""
    for i in range(segs):
        a0 = math.pi * (i / segs)
        a1 = math.pi * ((i + 1) / segs)
        am = 0.5 * (a0 + a1)
        ca, sa = math.cos(am), math.sin(am)
        p_in0 = _pt(p0, t, n, sc + math.cos(a0) * rx, d_out, z_spring + math.sin(a0) * rz)
        p_in1 = _pt(p0, t, n, sc + math.cos(a1) * rx, d_out, z_spring + math.sin(a1) * rz)
        p_out0 = _pt(p0, t, n, sc + math.cos(a0) * (rx + thick), d_out, z_spring + math.sin(a0) * (rz + thick))
        p_out1 = _pt(p0, t, n, sc + math.cos(a1) * (rx + thick), d_out, z_spring + math.sin(a1) * (rz + thick))
        # Outer front face
        add_quad_o1(bm, p_in0, p_out0, p_out1, p_in1, mat_idx=mat_idx)
        # Inner soffit (pointing toward opening center)
        p_in0_b = _pt(p0, t, n, sc + math.cos(a0) * rx, d_in, z_spring + math.sin(a0) * rz)
        p_in1_b = _pt(p0, t, n, sc + math.cos(a1) * rx, d_in, z_spring + math.sin(a1) * rz)
        add_quad_o1(bm, p_in1, p_in1_b, p_in0_b, p_in0, mat_idx=mat_idx)
        # Outer rim (pointing radially outward)
        p_out0_b = _pt(p0, t, n, sc + math.cos(a0) * (rx + thick), d_in, z_spring + math.sin(a0) * (rz + thick))
        p_out1_b = _pt(p0, t, n, sc + math.cos(a1) * (rx + thick), d_in, z_spring + math.sin(a1) * (rz + thick))
        add_quad_o1(bm, p_out0, p_out0_b, p_out1_b, p_out1, mat_idx=mat_idx)
        # Suppress unused
        _ = (ca, sa)


def _larch_glass(bm: bmesh.types.BMesh, p0, t, n,
                 sc: float, d: float, z_spring: float,
                 rx: float, rz: float, segs: int, mat_idx: int) -> None:
    """Flat semicircular fanlight glass pane at depth d."""
    vc = bm.verts.new(_pt(p0, t, n, sc, d, z_spring))
    ring = [
        bm.verts.new(_pt(p0, t, n, sc + math.cos(math.pi * i / segs) * rx, d,
                         z_spring + math.sin(math.pi * i / segs) * rz))
        for i in range(segs + 1)
    ]
    for i in range(segs):
        f = bm.faces.new((vc, ring[i], ring[i + 1]))
        f.material_index = mat_idx


def _lwindow_arched(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                    sc: float, d_wall: float, z_sill: float,
                    w: float, h: float, warm: bool = False,
                    with_apron: bool = False, rich_hood: bool = False) -> None:
    """Recessed round-arched window with cream stone surround, keystone, wood mullions & glass."""
    hw = w * 0.5
    rx = hw
    rz = min(hw * 0.92, h * 0.36)
    z_spring = z_sill + h - rz
    g_mat = M_GLASS_WARM if warm else M_GLASS_DARK

    # Glass sits proud of masonry & floor-2 zebra stripes (+0.065) so it is never occluded
    d_glass = d_wall + 0.085
    _lbox(bm, p0, t, n, yaw, sc - hw, sc + hw, d_glass - 0.02, d_glass + 0.025, z_sill, z_spring, g_mat)
    _larch_glass(bm, p0, t, n, sc, d_glass + 0.022, z_spring, rx, rz, 8, g_mat)

    # Dark mahogany wood frame & T-mullions proud of glass
    _lbox(bm, p0, t, n, yaw, sc - 0.04, sc + 0.04, d_glass + 0.015, d_glass + 0.065, z_sill, z_spring + rz * 0.95, M_WOOD)
    _lbox(bm, p0, t, n, yaw, sc - hw, sc + hw, d_glass + 0.015, d_glass + 0.065, z_spring - 0.05, z_spring + 0.04, M_WOOD)
    _lbox(bm, p0, t, n, yaw, sc - hw, sc - hw + 0.07, d_glass + 0.015, d_glass + 0.065, z_sill, z_spring, M_WOOD)
    _lbox(bm, p0, t, n, yaw, sc + hw - 0.07, sc + hw, d_glass + 0.015, d_glass + 0.065, z_sill, z_spring, M_WOOD)

    # Deep stone jamb reveals & molded side pilasters projecting forward for crisp shadow reveal
    jamb_w = 0.20 if rich_hood else 0.16
    jamb_d = d_wall + (0.28 if rich_hood else 0.23)
    _lbox(bm, p0, t, n, yaw, sc - hw - jamb_w, sc - hw, d_wall, jamb_d, z_sill - 0.04, z_spring, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc + hw, sc + hw + jamb_w, d_wall, jamb_d, z_sill - 0.04, z_spring, M_STONE)

    # Semicircular stone arch ring & protruding keystone
    _larch_band(bm, p0, t, n, yaw, sc, d_wall, jamb_d + 0.03, z_spring, rx, rz, jamb_w, 8, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - 0.11, sc + 0.11, d_wall, jamb_d + 0.11,
          z_spring + rz - 0.05, z_spring + rz + jamb_w + 0.14, M_STONE)

    # Impost blocks at arch spring line
    _lbox(bm, p0, t, n, yaw, sc - hw - jamb_w - 0.06, sc - hw + 0.02, d_wall, jamb_d + 0.08,
          z_spring - 0.07, z_spring + 0.05, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc + hw - 0.02, sc + hw + jamb_w + 0.06, d_wall, jamb_d + 0.08,
          z_spring - 0.07, z_spring + 0.05, M_STONE)

    # Rich floor-3 outer hood cornice molding
    if rich_hood:
        zh = z_spring + rz + jamb_w + 0.16
        _lbox(bm, p0, t, n, yaw, sc - hw - jamb_w - 0.16, sc + hw + jamb_w + 0.16,
              d_wall, jamb_d + 0.14, zh, zh + 0.14, M_STONE)
        _lbox(bm, p0, t, n, yaw, sc - hw - jamb_w - 0.08, sc - hw - jamb_w + 0.06,
              d_wall, jamb_d + 0.05, z_sill, zh, M_BUFF)
        _lbox(bm, p0, t, n, yaw, sc + hw + jamb_w - 0.06, sc + hw + jamb_w + 0.08,
              d_wall, jamb_d + 0.05, z_sill, zh, M_BUFF)

    # Projecting stone sill + twin brackets
    _lbox(bm, p0, t, n, yaw, sc - hw - jamb_w - 0.08, sc + hw + jamb_w + 0.08,
          d_wall, jamb_d + 0.14, z_sill - 0.15, z_sill + 0.02, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - hw - 0.06, sc - hw + 0.10,
          d_wall, d_wall + 0.24, z_sill - 0.34, z_sill - 0.14, M_BUFF)
    _lbox(bm, p0, t, n, yaw, sc + hw - 0.10, sc + hw + 0.06,
          d_wall, d_wall + 0.24, z_sill - 0.34, z_sill - 0.14, M_BUFF)

    if with_apron:
        _lbox(bm, p0, t, n, yaw, sc - hw - 0.08, sc + hw + 0.08,
              d_wall, d_wall + 0.10, z_sill - 0.54, z_sill - 0.20, M_BUFF)


def _lwindow_rect(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                  sc: float, d_wall: float, z_sill: float,
                  w: float, h: float, warm: bool = False) -> None:
    """Recessed floor-4 rectangular window with cream stone architrave, lintel hood & sill."""
    hw = w * 0.5
    g_mat = M_GLASS_WARM if warm else M_GLASS_DARK
    z_top = z_sill + h
    d_glass = d_wall + 0.05

    _lbox(bm, p0, t, n, yaw, sc - hw, sc + hw, d_glass - 0.02, d_glass + 0.025, z_sill, z_top, g_mat)
    # Wood frame & cross mullions proud of glass
    _lbox(bm, p0, t, n, yaw, sc - 0.04, sc + 0.04, d_glass + 0.015, d_glass + 0.065, z_sill, z_top, M_WOOD)
    zm = z_sill + h * 0.62
    _lbox(bm, p0, t, n, yaw, sc - hw, sc + hw, d_glass + 0.015, d_glass + 0.065, zm - 0.04, zm + 0.04, M_WOOD)

    # Cream stone surround projecting out past glass for crisp shadow reveal
    jw = 0.18
    jd = d_wall + 0.22
    _lbox(bm, p0, t, n, yaw, sc - hw - jw, sc - hw, d_wall, jd, z_sill, z_top, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc + hw, sc + hw + jw, d_wall, jd, z_sill, z_top, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - hw - jw, sc + hw + jw, d_wall, jd + 0.02, z_top, z_top + 0.18, M_STONE)
    # Projecting lintel hood molding
    _lbox(bm, p0, t, n, yaw, sc - hw - jw - 0.12, sc + hw + jw + 0.12,
          d_wall, jd + 0.16, z_top + 0.18, z_top + 0.34, M_STONE)
    # Sill
    _lbox(bm, p0, t, n, yaw, sc - hw - jw - 0.08, sc + hw + jw + 0.08,
          d_wall, jd + 0.12, z_sill - 0.14, z_sill + 0.02, M_STONE)


def _lbalcony(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
              s0: float, s1: float, d_wall: float, z_floor: float, depth: float = 0.92) -> None:
    """3D stone balcony slab on carved corbels with wrought-iron balustrade & top rail."""
    # Stone slab
    _lbox(bm, p0, t, n, yaw, s0, s1, d_wall, d_wall + depth, z_floor - 0.20, z_floor + 0.04, M_STONE)
    _lbox(bm, p0, t, n, yaw, s0 - 0.05, s1 + 0.05, d_wall, d_wall + depth + 0.05,
          z_floor - 0.05, z_floor + 0.05, M_BUFF)
    # Carved stone corbel brackets under slab
    n_corb = max(3, int((s1 - s0) / 1.55) + 1)
    for i in range(n_corb):
        sc = s0 + 0.28 + (s1 - s0 - 0.56) * (i / max(1, n_corb - 1))
        _lbox(bm, p0, t, n, yaw, sc - 0.11, sc + 0.11, d_wall, d_wall + depth * 0.88,
              z_floor - 0.42, z_floor - 0.20, M_STONE)
        _lbox(bm, p0, t, n, yaw, sc - 0.09, sc + 0.09, d_wall, d_wall + depth * 0.52,
              z_floor - 0.72, z_floor - 0.42, M_BUFF)

    # Wrought-iron railings (front + 2 side returns)
    zr0 = z_floor + 0.04
    zr1 = z_floor + 1.06
    d_front = d_wall + depth - 0.05
    # Top & bottom horizontal bars
    _lbox(bm, p0, t, n, yaw, s0 + 0.03, s1 - 0.03, d_front - 0.03, d_front + 0.03, zr1 - 0.05, zr1, M_IRON)
    _lbox(bm, p0, t, n, yaw, s0 + 0.03, s1 - 0.03, d_front - 0.025, d_front + 0.025, zr0 + 0.08, zr0 + 0.12, M_IRON)
    _lbox(bm, p0, t, n, yaw, s0 + 0.03, s1 - 0.03, d_front - 0.025, d_front + 0.025, zr1 - 0.22, zr1 - 0.18, M_IRON)
    # Side return rails
    for ss in (s0 + 0.04, s1 - 0.04):
        _lbox(bm, p0, t, n, yaw, ss - 0.025, ss + 0.025, d_wall, d_front, zr1 - 0.05, zr1, M_IRON)
        _lbox(bm, p0, t, n, yaw, ss - 0.025, ss + 0.025, d_wall, d_front, zr0 + 0.08, zr0 + 0.12, M_IRON)
    # Vertical balusters
    n_bars = max(8, int((s1 - s0) / 0.22))
    for i in range(n_bars + 1):
        sb = s0 + 0.05 + (s1 - s0 - 0.10) * (i / n_bars)
        w_bar = 0.024 if (i % 4 == 0) else 0.015
        _lbox(bm, p0, t, n, yaw, sb - w_bar, sb + w_bar, d_front - w_bar, d_front + w_bar, zr0, zr1, M_IRON)
    # Side balusters
    for ss in (s0 + 0.04, s1 - 0.04):
        for db in (0.22, 0.44, 0.66):
            _lbox(bm, p0, t, n, yaw, ss - 0.015, ss + 0.015,
                  d_wall + db - 0.015, d_wall + db + 0.015, zr0, zr1, M_IRON)


def _lmedallion(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                sc: float, d_wall: float, zc: float, r: float = 0.44) -> None:
    """Circular cream-stone medallion (rondel) set in floor-3 brick piers."""
    _lcyl(bm, p0, t, n, yaw, sc, d_wall + 0.06, zc, r, r, 0.14, segs=12,
          mat_idx=M_STONE, rot_x=math.pi * 0.5)
    _lcyl(bm, p0, t, n, yaw, sc, d_wall + 0.11, zc, r * 0.66, r * 0.60, 0.08, segs=10,
          mat_idx=M_BUFF, rot_x=math.pi * 0.5)


def _lcartouche(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                sc: float, d_wall: float, zc: float, w: float = 0.62, h: float = 1.48) -> None:
    """Vertical cream-stone cartouche panel set in floor-4 brick piers above medallions."""
    _lbox(bm, p0, t, n, yaw, sc - w * 0.5, sc + w * 0.5, d_wall, d_wall + 0.09,
          zc - h * 0.42, zc + h * 0.42, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - w * 0.30, sc + w * 0.30, d_wall + 0.04, d_wall + 0.13,
          zc - h * 0.28, zc + h * 0.28, M_BUFF)
    # Rounded top & bottom medallions
    _lcyl(bm, p0, t, n, yaw, sc, d_wall + 0.06, zc + h * 0.40, w * 0.34, w * 0.34, 0.12,
          segs=10, mat_idx=M_STONE, rot_x=math.pi * 0.5)
    _lcyl(bm, p0, t, n, yaw, sc, d_wall + 0.06, zc - h * 0.40, w * 0.34, w * 0.34, 0.12,
          segs=10, mat_idx=M_STONE, rot_x=math.pi * 0.5)


def _lband_stripes(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                   s0: float, s1: float, d_wall: float, z0: float, z1: float,
                   stripe_h: float = 0.24, step_h: float = 0.56) -> None:
    """Alternating horizontal cream-stone banding courses on floor 2."""
    z = z0 + 0.22
    while z + stripe_h < z1 - 0.10:
        _lbox(bm, p0, t, n, yaw, s0, s1, d_wall, d_wall + 0.065, z, z + stripe_h, M_STONE)
        z += step_h


def _lstorefront_arch(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                      sc: float, d_wall: float, w: float,
                      awning: bool = True, is_door: bool = False) -> None:
    """Ground-floor rusticated round-arched storefront / entrance portal + red domed awning."""
    hw = w * 0.5
    z_sill = 0.18 if is_door else 0.72
    z_spring = 3.05
    rz = min(hw * 0.92, 0.98)

    # Glass/wood sits proud of ground-floor rusticated ashlar courses (+0.055)
    d_glass = d_wall + 0.080
    if is_door:
        _lbox(bm, p0, t, n, yaw, sc - hw, sc + hw, d_glass - 0.02, d_glass + 0.03, z_sill, z_spring, M_WOOD)
        _lbox(bm, p0, t, n, yaw, sc - 0.05, sc + 0.05, d_glass + 0.02, d_glass + 0.07, z_sill, z_spring, M_STONE)
        _larch_glass(bm, p0, t, n, sc, d_glass + 0.028, z_spring, hw, rz, 8, M_GLASS_WARM)
    else:
        _lbox(bm, p0, t, n, yaw, sc - hw, sc + hw, d_glass - 0.02, d_glass + 0.03, z_sill, z_spring, M_GLASS_WARM)
        _larch_glass(bm, p0, t, n, sc, d_glass + 0.028, z_spring, hw, rz, 8, M_GLASS_DARK)
        # Mullions
        _lbox(bm, p0, t, n, yaw, sc - 0.035, sc + 0.035, d_glass + 0.02, d_glass + 0.08, z_sill, z_spring, M_IRON)
        _lbox(bm, p0, t, n, yaw, sc - hw, sc + hw, d_glass + 0.02, d_glass + 0.08, z_spring - 0.06, z_spring + 0.04, M_IRON)

    # Deep rusticated stone arch voussoirs + brick accent keystone projecting forward
    _larch_band(bm, p0, t, n, yaw, sc, d_wall, d_wall + 0.25, z_spring, hw, rz, 0.24, 9, M_BUFF)
    _lbox(bm, p0, t, n, yaw, sc - 0.13, sc + 0.13, d_wall, d_wall + 0.30,
          z_spring + rz - 0.04, z_spring + rz + 0.34, M_BRICK)

    # Red rounded cafe awning (characteristic in sunny photos!)
    if awning and not is_door:
        segs = 6
        for i in range(segs):
            a0 = math.pi * (i / segs)
            a1 = math.pi * ((i + 1) / segs)
            p_b0 = _pt(p0, t, n, sc + math.cos(a0) * (hw + 0.08), d_wall + 0.04, z_spring + math.sin(a0) * (rz * 0.90))
            p_b1 = _pt(p0, t, n, sc + math.cos(a1) * (hw + 0.08), d_wall + 0.04, z_spring + math.sin(a1) * (rz * 0.90))
            p_f0 = _pt(p0, t, n, sc + math.cos(a0) * (hw + 0.10), d_wall + 0.92, z_spring - 0.16 + math.sin(a0) * (rz * 0.62))
            p_f1 = _pt(p0, t, n, sc + math.cos(a1) * (hw + 0.10), d_wall + 0.92, z_spring - 0.16 + math.sin(a1) * (rz * 0.62))
            add_quad_o1(bm, p_b0, p_f0, p_f1, p_b1, mat_idx=M_AWNING)


def _ldormer_arched(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                    sc: float, d_front: float, z_base: float,
                    w: float = 1.65, h: float = 2.45) -> None:
    """Curved zinc/copper arched roof dormer matching photos."""
    hw = w * 0.5
    rz = hw * 0.85
    z_spring = z_base + h - rz
    # Dormer cheeks & rear body projecting into mansard
    _lbox(bm, p0, t, n, yaw, sc - hw - 0.12, sc + hw + 0.12, d_front - 2.20, d_front, z_base, z_spring, M_ZINC)
    # Curved barrel hood
    segs = 8
    for i in range(segs):
        a0 = math.pi * (i / segs)
        a1 = math.pi * ((i + 1) / segs)
        r_hood = hw + 0.22
        q0 = _pt(p0, t, n, sc + math.cos(a0) * r_hood, d_front + 0.10, z_spring + math.sin(a0) * (rz + 0.20))
        q1 = _pt(p0, t, n, sc + math.cos(a1) * r_hood, d_front + 0.10, z_spring + math.sin(a1) * (rz + 0.20))
        q2 = _pt(p0, t, n, sc + math.cos(a1) * r_hood, d_front - 2.20, z_spring + math.sin(a1) * (rz + 0.20))
        q3 = _pt(p0, t, n, sc + math.cos(a0) * r_hood, d_front - 2.20, z_spring + math.sin(a0) * (rz + 0.20))
        add_quad_o1(bm, q0, q3, q2, q1, mat_idx=M_ZINC)
    # Front surround & dark glass + wood frame
    _lbox(bm, p0, t, n, yaw, sc - hw + 0.06, sc + hw - 0.06, d_front - 0.04, d_front + 0.02, z_base + 0.16, z_spring, M_GLASS_DARK)
    _larch_glass(bm, p0, t, n, sc, d_front + 0.01, z_spring, hw - 0.06, rz - 0.04, 8, M_GLASS_DARK)
    _larch_band(bm, p0, t, n, yaw, sc, d_front - 0.06, d_front + 0.14, z_spring, hw - 0.04, rz, 0.20, 8, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - hw - 0.16, sc - hw + 0.06, d_front - 0.06, d_front + 0.14, z_base, z_spring, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc + hw - 0.06, sc + hw + 0.16, d_front - 0.06, d_front + 0.14, z_base, z_spring, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - hw - 0.20, sc + hw + 0.20, d_front - 0.06, d_front + 0.22, z_base, z_base + 0.18, M_STONE)


def _lscroll_gable(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                   sc: float, d_front: float, z_base: float, width: float = 7.40) -> None:
    """Ornate Renaissance stepped/scroll gable with 3 arched attic windows, crest & pinnacle finials."""
    hw = width * 0.5
    # Wide lower parapet base across risalit top
    _lbox(bm, p0, t, n, yaw, sc - hw - 2.30, sc + hw + 2.30, d_front - 0.85, d_front + 0.14, z_base, z_base + 0.92, M_STONE)
    # Two flanking obelisk zinc pinnacles at risalit outer corners
    for side in (-1.0, 1.0):
        sp = sc + side * (hw + 1.95)
        _lbox(bm, p0, t, n, yaw, sp - 0.34, sp + 0.34, d_front - 0.45, d_front + 0.22, z_base + 0.90, z_base + 1.38, M_STONE)
        _lcyl(bm, p0, t, n, yaw, sp, d_front - 0.12, z_base + 2.38, 0.26, 0.04, 2.00, 4, M_ZINC)
        cx, cy, cz = _pt(p0, t, n, sp, d_front - 0.12, z_base + 3.45)
        add_uv_sphere_o1(bm, (cx, cy, cz), (0.09, 0.09, 0.09), segs=6, rings=4, mat_idx=M_ZINC)

    # Main central gable body (3 arched windows)
    gw = 5.40
    ghw = gw * 0.5
    _lbox(bm, p0, t, n, yaw, sc - ghw, sc + ghw, d_front - 2.10, d_front + 0.04, z_base + 0.90, z_base + 3.70, M_STONE)
    # Flanking Renaissance volute scroll cheeks
    for side in (-1.0, 1.0):
        for step_i, (off_w, z0s, z1s) in enumerate((
            (0.55, 0.90, 2.75),
            (1.10, 0.90, 2.05),
            (1.55, 0.90, 1.48),
        )):
            x0 = sc + side * (ghw) if side > 0 else sc - ghw - off_w
            x1 = sc + side * (ghw + off_w) if side > 0 else sc - ghw
            _lbox(bm, p0, t, n, yaw, x0, x1, d_front - 0.65, d_front + 0.10, z_base + z0s, z_base + z1s, M_STONE)
            _lbox(bm, p0, t, n, yaw, x0, x1, d_front - 0.55, d_front + 0.16, z_base + z1s, z_base + z1s + 0.16, M_BUFF)
        # Scroll disk
        _lcyl(bm, p0, t, n, yaw, sc + side * (ghw + 0.72), d_front - 0.18, z_base + 1.92,
              0.38, 0.38, 0.32, segs=10, mat_idx=M_BUFF, rot_x=math.pi * 0.5)

    # 3 arched attic windows
    for off in (-1.52, 0.0, 1.52):
        _lwindow_arched(bm, p0, t, n, yaw, sc + off, d_front + 0.04, z_base + 1.32, 0.96, 1.96, warm=False)

    # Upper cornice + monogram crest attic + semicircular pediment
    _lbox(bm, p0, t, n, yaw, sc - ghw - 0.25, sc + ghw + 0.25, d_front - 0.85, d_front + 0.26, z_base + 3.66, z_base + 3.96, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - 1.55, sc + 1.55, d_front - 0.75, d_front + 0.10, z_base + 3.96, z_base + 5.75, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc - 0.90, sc + 0.90, d_front - 0.10, d_front + 0.22, z_base + 4.35, z_base + 5.25, M_BUFF)
    _lbox(bm, p0, t, n, yaw, sc - 1.72, sc + 1.72, d_front - 0.80, d_front + 0.24, z_base + 5.72, z_base + 5.98, M_STONE)
    # Semicircular pediment cap
    _lcyl(bm, p0, t, n, yaw, sc, d_front - 0.26, z_base + 5.95, 1.25, 1.25, 0.85, segs=12,
          mat_idx=M_STONE, rot_x=math.pi * 0.5)
    # Small finial spire + flagpole behind
    _lcyl(bm, p0, t, n, yaw, sc, d_front - 0.26, z_base + 7.45, 0.14, 0.03, 1.35, 6, M_ZINC)
    # Flagpole & waving Swedish/white banner behind gable
    _lcyl(bm, p0, t, n, yaw, sc, d_front - 3.10, z_base + 7.60, 0.06, 0.04, 7.60, 6, M_STONE)
    _lbox(bm, p0, t, n, yaw, sc, sc + 1.85, d_front - 3.14, d_front - 3.06, z_base + 10.10, z_base + 11.15, M_FLAG)

    # Wrought-iron roof cresting railing on the flat risalit mansard deck
    z_cr0 = Z_MANSARD_TOP + 0.02
    z_cr1 = z_cr0 + 0.72
    _lbox(bm, p0, t, n, yaw, sc - hw - 1.40, sc + hw + 1.40, d_front - 3.45, d_front - 3.38, z_cr1 - 0.05, z_cr1, M_IRON)
    _lbox(bm, p0, t, n, yaw, sc - hw - 1.40, sc + hw + 1.40, d_front - 3.45, d_front - 3.38, z_cr0 + 0.12, z_cr0 + 0.16, M_IRON)
    n_pk = 20
    for i in range(n_pk + 1):
        sp = sc - hw - 1.35 + (width + 2.70) * (i / n_pk)
        _lbox(bm, p0, t, n, yaw, sp - 0.02, sp + 0.02, d_front - 3.44, d_front - 3.39, z_cr0, z_cr1 + 0.10, M_IRON)


def _lcorner_turret(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                    sc: float, d_front: float, z_base: float,
                    radius: float = 2.05) -> None:
    """Photo-verified chamfered corner turret: cornice base, curved ogee dome, oculus dormers,
    corner pinnacles, flared lantern cap, tapering spire & 1890 weathervane flag."""
    dc = d_front - radius * 0.62
    # Heavy projecting turret pedestal & cornice
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_base + 0.35, radius * 1.10, radius * 1.04, 0.70, 4, M_STONE)
    # Four corner mini-obelisk pinnacles on pedestal
    for ang_deg in (45.0, 135.0, 225.0, 315.0):
        ar = math.radians(ang_deg)
        ps = sc + math.cos(ar) * radius * 0.92
        pd = dc + math.sin(ar) * radius * 0.92
        _lcyl(bm, p0, t, n, yaw, ps, pd, z_base + 1.18, 0.24, 0.05, 1.05, 4, M_ZINC)
        cx, cy, cz = _pt(p0, t, n, ps, pd, z_base + 1.78)
        add_uv_sphere_o1(bm, (cx, cy, cz), (0.09, 0.09, 0.09), segs=6, rings=4, mat_idx=M_ZINC)

    # Curved 4-sided bell/ogee turret dome (stacked frustums matching fishscale profile)
    prof = (
        (0.00, 0.98),
        (0.65, 0.94),
        (1.35, 0.85),
        (2.05, 0.72),
        (2.70, 0.56),
        (3.25, 0.39),
        (3.65, 0.28),
    )
    for i in range(len(prof) - 1):
        za, ra = prof[i]
        zb, rb = prof[i + 1]
        _lcyl(bm, p0, t, n, yaw, sc, dc, z_base + 0.70 + 0.5 * (za + zb),
              radius * ra, radius * rb, zb - za, 4, M_ZINC)

    # Circular oculus dormer on front face
    _lcyl(bm, p0, t, n, yaw, sc, d_front - 0.12, z_base + 1.95, 0.56, 0.52, 0.42, 12,
          M_ZINC, rot_x=math.pi * 0.5)
    _lcyl(bm, p0, t, n, yaw, sc, d_front + 0.08, z_base + 1.95, 0.38, 0.38, 0.08, 12,
          M_GLASS_DARK, rot_x=math.pi * 0.5)

    # Flared square lantern collar & eaves
    z_lat = z_base + 4.35
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_lat + 0.35, 0.52, 0.52, 0.70, 4, M_ZINC)
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_lat + 0.78, 0.62, 0.92, 0.22, 4, M_ZINC)
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_lat + 0.96, 0.92, 0.88, 0.14, 4, M_ZINC)

    # Tall slender 4-sided tapering needle spire
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_lat + 2.85, 0.44, 0.10, 3.70, 4, M_ZINC)
    # Orb + foliate finial collar + rod
    cx, cy, cz = _pt(p0, t, n, sc, dc, z_lat + 5.00)
    add_uv_sphere_o1(bm, (cx, cy, cz), (0.24, 0.24, 0.24), segs=8, rings=6, mat_idx=M_ZINC)
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_lat + 6.45, 0.06, 0.03, 2.75, 6, M_ZINC)
    # 1890 pennant weathervane flag
    _lbox(bm, p0, t, n, yaw, sc - 0.15, sc + 1.25, dc - 0.03, dc + 0.03, z_lat + 6.85, z_lat + 7.22, M_ZINC)


def _lcentral_clock_tower(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                          sc: float, d_front: float, z_base: float,
                          width: float = 8.00) -> None:
    """Iconic central clock tower of Hirschska huset (photo-verified from close-up _02.jpg):
    brick attic with stone quoins, bifora arched window, deep cornice, curved bell dome,
    clock dormer with round clock & hands, flared octagonal balustrade with gold knobs,
    open arched lantern, spire & gilded winged weathervane."""
    hw = width * 0.5
    d_back = d_front - 7.80
    dc = 0.5 * (d_front + d_back)
    attic_h = 4.20
    z_att_top = z_base + attic_h

    # Flanking zinc obelisk pinnacles on parapet corners outside tower
    for side in (-1.0, 1.0):
        sp = sc + side * (hw + 0.62)
        _lbox(bm, p0, t, n, yaw, sp - 0.34, sp + 0.34, d_front - 0.55, d_front + 0.15, z_base, z_base + 0.65, M_STONE)
        _lcyl(bm, p0, t, n, yaw, sp, d_front - 0.20, z_base + 1.80, 0.28, 0.05, 2.30, 4, M_ZINC)

    # Lower square brick attic storey
    _lbox(bm, p0, t, n, yaw, sc - hw + 0.25, sc + hw - 0.25, d_back + 0.45, d_front - 0.05, z_base, z_att_top, M_BRICK)
    # Cream sandstone rusticated corner quoins / pilasters
    for side in (-1.0, 1.0):
        qs = sc + side * (hw - 0.62)
        _lbox(bm, p0, t, n, yaw, qs - 0.48, qs + 0.48, d_front - 0.40, d_front + 0.10, z_base, z_att_top, M_STONE)
        # Quoin bands
        for qi in range(7):
            qz = z_base + 0.25 + qi * 0.56
            _lbox(bm, p0, t, n, yaw, qs - 0.56, qs + 0.56, d_front - 0.12, d_front + 0.16, qz, qz + 0.28, M_BUFF)

    # Paired (bifora) round-arched central window in cream surround
    _lbox(bm, p0, t, n, yaw, sc - 1.72, sc + 1.72, d_front - 0.10, d_front + 0.14, z_base + 0.25, z_base + 3.45, M_STONE)
    for off in (-0.70, 0.70):
        _lwindow_arched(bm, p0, t, n, yaw, sc + off, d_front + 0.12, z_base + 0.45, 0.94, 2.48, warm=True)
    # Hood cornice above bifora
    _lbox(bm, p0, t, n, yaw, sc - 1.90, sc + 1.90, d_front - 0.10, d_front + 0.28, z_base + 3.40, z_base + 3.66, M_STONE)

    # Deep overhanging attic cornice
    _lbox(bm, p0, t, n, yaw, sc - hw - 0.10, sc + hw + 0.10, d_back + 0.15, d_front + 0.36, z_att_top, z_att_top + 0.32, M_BUFF)
    _lbox(bm, p0, t, n, yaw, sc - hw - 0.28, sc + hw + 0.28, d_back - 0.05, d_front + 0.56, z_att_top + 0.32, z_att_top + 0.64, M_STONE)

    # Curved bell-shaped green-zinc dome (8-sided stacked frustums)
    z_dome = z_att_top + 0.64
    r_base = hw - 0.18
    dome_prof = (
        (0.00, 1.00),
        (0.85, 0.97),
        (1.75, 0.90),
        (2.65, 0.79),
        (3.45, 0.66),
        (4.15, 0.52),
        (4.75, 0.38),
        (5.15, 0.30),
    )
    for i in range(len(dome_prof) - 1):
        za, ra = dome_prof[i]
        zb, rb = dome_prof[i + 1]
        _lcyl(bm, p0, t, n, yaw, sc, dc, z_dome + 0.5 * (za + zb),
              r_base * ra, r_base * rb, zb - za, 8, M_ZINC)

    # Front clock dormer housing (cream sandstone + semicircular pediment)
    z_clk = z_dome + 1.55
    _lbox(bm, p0, t, n, yaw, sc - 1.72, sc + 1.72, d_front - 2.60, d_front + 0.28, z_dome, z_dome + 3.05, M_STONE)
    # Flanking clock pilasters & urns
    for side in (-1.0, 1.0):
        ps = sc + side * 1.48
        _lbox(bm, p0, t, n, yaw, ps - 0.26, ps + 0.26, d_front - 0.20, d_front + 0.42, z_dome + 0.12, z_dome + 3.00, M_BUFF)
        cx, cy, cz = _pt(p0, t, n, ps, d_front + 0.15, z_dome + 3.22)
        add_uv_sphere_o1(bm, (cx, cy, cz), (0.24, 0.24, 0.30), segs=8, rings=6, mat_idx=M_ZINC)
    # Clock dormer cornice & arched pediment
    _lbox(bm, p0, t, n, yaw, sc - 1.90, sc + 1.90, d_front - 2.60, d_front + 0.46, z_dome + 3.00, z_dome + 3.26, M_STONE)
    _lcyl(bm, p0, t, n, yaw, sc, d_front - 0.28, z_dome + 3.26, 1.48, 1.48, 1.32, 14, M_STONE, rot_x=math.pi * 0.5)
    # Circular clock surround & luminous white dial
    _lcyl(bm, p0, t, n, yaw, sc, d_front + 0.28, z_clk, 0.94, 0.90, 0.18, 16, M_BUFF, rot_x=math.pi * 0.5)
    _lcyl(bm, p0, t, n, yaw, sc, d_front + 0.34, z_clk, 0.78, 0.78, 0.10, 16, M_IRON, rot_x=math.pi * 0.5)
    _lcyl(bm, p0, t, n, yaw, sc, d_front + 0.38, z_clk, 0.72, 0.72, 0.08, 16, M_CLOCK, rot_x=math.pi * 0.5)
    # Clock hands (~10:10)
    _lbox(bm, p0, t, n, yaw, sc - 0.05, sc + 0.05, d_front + 0.40, d_front + 0.45, z_clk - 0.05, z_clk + 0.46, M_IRON)
    _lbox(bm, p0, t, n, yaw, sc - 0.04, sc + 0.36, d_front + 0.40, d_front + 0.45, z_clk - 0.04, z_clk + 0.05, M_IRON)

    # Flared octagonal gallery cornice + iron balustrade with gilded knobs
    z_gal = z_dome + 5.15
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_gal + 0.36, 1.65, 2.05, 0.72, 8, M_ZINC)
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_gal + 0.80, 2.08, 2.02, 0.18, 8, M_ZINC)
    # 8 gallery balustrade posts with gilded spheres
    for i in range(8):
        ang = 2.0 * math.pi * (i / 8.0) + math.pi / 8.0
        ps = sc + math.cos(ang) * 1.88
        pd = dc + math.sin(ang) * 1.88
        _lbox(bm, p0, t, n, yaw, ps - 0.04, ps + 0.04, pd - 0.04, pd + 0.04, z_gal + 0.88, z_gal + 1.65, M_IRON)
        cx, cy, cz = _pt(p0, t, n, ps, pd, z_gal + 1.72)
        add_uv_sphere_o1(bm, (cx, cy, cz), (0.09, 0.09, 0.09), segs=6, rings=4, mat_idx=M_GOLD)

    # Open octagonal arched lantern (8 slender columns + inner dark core)
    z_lan = z_gal + 0.88
    lan_h = 2.35
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_lan + lan_h * 0.5, 0.62, 0.62, lan_h, 8, M_GLASS_DARK)
    for i in range(8):
        ang = 2.0 * math.pi * (i / 8.0) + math.pi / 8.0
        ps = sc + math.cos(ang) * 1.24
        pd = dc + math.sin(ang) * 1.24
        _lcyl(bm, p0, t, n, yaw, ps, pd, z_lan + lan_h * 0.5, 0.14, 0.13, lan_h, 6, M_ZINC)
    # Lantern cornice & small ribbed dome
    z_ld = z_lan + lan_h
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_ld + 0.18, 1.48, 1.56, 0.36, 8, M_ZINC)
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_ld + 0.78, 1.38, 0.88, 0.84, 8, M_ZINC)
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_ld + 1.42, 0.88, 0.32, 0.48, 8, M_ZINC)

    # Lantern pinnacle spire + gilded winged dragon/gryphon weathervane
    z_sp = z_ld + 1.66
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_sp + 1.45, 0.28, 0.07, 2.90, 8, M_ZINC)
    cx, cy, cz = _pt(p0, t, n, sc, dc, z_sp + 3.05)
    add_uv_sphere_o1(bm, (cx, cy, cz), (0.18, 0.18, 0.18), segs=8, rings=6, mat_idx=M_GOLD)
    _lcyl(bm, p0, t, n, yaw, sc, dc, z_sp + 4.25, 0.045, 0.025, 2.35, 6, M_GOLD)
    # Gilded winged weathervane silhouette
    _lbox(bm, p0, t, n, yaw, sc - 0.18, sc + 0.92, dc - 0.04, dc + 0.04, z_sp + 4.65, z_sp + 5.10, M_GOLD)
    _lbox(bm, p0, t, n, yaw, sc - 0.05, sc + 0.38, dc - 0.32, dc + 0.32, z_sp + 4.92, z_sp + 5.38, M_GOLD)


def _lfacade_segment_shell(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                           s0: float, s1: float, d_front: float, is_hero: bool = True) -> None:
    """Build the layered masonry wall shell, rusticated plinth, horizontal belt courses,
    entablature frieze & projecting cornice for a facade segment [s0..s1]."""
    d_back = d_front - 0.85
    # Granite plinth
    _lbox(bm, p0, t, n, yaw, s0, s1, d_back, d_front + 0.12, 0.0, Z_PLINTH, M_GRANITE)
    # Ground floor cream-ochre rusticated ashlar wall
    _lbox(bm, p0, t, n, yaw, s0, s1, d_back, d_front, Z_PLINTH, Z_F1_TOP, M_BUFF)
    if is_hero:
        # Rusticated horizontal ashlar courses on ground floor
        z = Z_PLINTH + 0.32
        while z < Z_F1_TOP - 0.25:
            _lbox(bm, p0, t, n, yaw, s0, s1, d_front, d_front + 0.055, z, z + 0.28, M_STONE)
            z += 0.44
    # Belt course 1 (above ground floor)
    _lbox(bm, p0, t, n, yaw, s0 - 0.06, s1 + 0.06, d_back, d_front + 0.28, Z_F1_TOP, Z_BELT1_TOP, M_STONE)

    # Floors 2, 3, 4 brick wall backing
    _lbox(bm, p0, t, n, yaw, s0, s1, d_back, d_front, Z_BELT1_TOP, Z_F4_TOP, M_BRICK)
    if is_hero:
        # Floor 2 alternating cream-stone horizontal zebra stripes
        _lband_stripes(bm, p0, t, n, yaw, s0, s1, d_front, Z_BELT1_TOP, Z_F2_TOP)

    # Belt course 2 (above floor 2)
    _lbox(bm, p0, t, n, yaw, s0 - 0.05, s1 + 0.05, d_back, d_front + 0.26, Z_F2_TOP, Z_BELT2_TOP, M_STONE)
    # Belt course 3 (above floor 3)
    _lbox(bm, p0, t, n, yaw, s0 - 0.05, s1 + 0.05, d_back, d_front + 0.24, Z_F3_TOP, Z_BELT3_TOP, M_STONE)

    # Upper entablature frieze + dentils + strongly projecting main cornice
    _lbox(bm, p0, t, n, yaw, s0 - 0.08, s1 + 0.08, d_back, d_front + 0.16, Z_F4_TOP, Z_F4_TOP + 0.42, M_BUFF)
    _lbox(bm, p0, t, n, yaw, s0 - 0.14, s1 + 0.14, d_back, d_front + 0.36, Z_F4_TOP + 0.42, Z_F4_TOP + 0.72, M_STONE)
    _lbox(bm, p0, t, n, yaw, s0 - 0.22, s1 + 0.22, d_back, d_front + 0.72, Z_F4_TOP + 0.72, Z_CORNICE_TOP, M_STONE)
    if is_hero:
        # Dentil corbel row beneath main cornice
        s = s0 + 0.28
        while s < s1 - 0.20:
            _lbox(bm, p0, t, n, yaw, s - 0.09, s + 0.09, d_front + 0.14, d_front + 0.42,
                  Z_F4_TOP + 0.34, Z_F4_TOP + 0.56, M_STONE)
            s += 0.48


def _lmansard_slope(bm: bmesh.types.BMesh, p0, t, n, yaw: float,
                    s0: float, s1: float, d_front: float,
                    setback: float = 1.95, z0: float = Z_CORNICE_TOP, z1: float = Z_MANSARD_TOP) -> None:
    """Sloped patinated grey-green zinc mansard roof face + raised standing-seam ribs."""
    q0 = _pt(p0, t, n, s0, d_front + 0.18, z0)
    q1 = _pt(p0, t, n, s1, d_front + 0.18, z0)
    q2 = _pt(p0, t, n, s1, d_front - setback, z1)
    q3 = _pt(p0, t, n, s0, d_front - setback, z1)
    add_quad_o1(bm, q0, q1, q2, q3, mat_idx=M_ZINC)
    # Standing-seam ribs
    rib_sp = 0.85
    sr = s0 + rib_sp * 0.5
    while sr < s1 - 0.25:
        p_b = _pt(p0, t, n, sr, d_front + 0.21, z0)
        p_t = _pt(p0, t, n, sr, d_front - setback + 0.04, z1)
        p_b2 = _pt(p0, t, n, sr + 0.04, d_front + 0.21, z0)
        p_t2 = _pt(p0, t, n, sr + 0.04, d_front - setback + 0.04, z1)
        add_quad_o1(bm, p_b, p_b2, p_t2, p_t, mat_idx=M_ZINC)
        sr += rib_sp
    # Flat upper deck cap
    q4 = _pt(p0, t, n, s0, d_front - setback - 4.80, z1)
    q5 = _pt(p0, t, n, s1, d_front - setback - 4.80, z1)
    add_quad_o1(bm, q3, q2, q5, q4, mat_idx=M_ZINC)


# ---------------------------------------------------------------------------
# Hero East Front (23 main bays across 60.30m facing Stora Torget)
# ---------------------------------------------------------------------------

def _build_east_front(bm: bmesh.types.BMesh, p_se: tuple[float, float], p_ne: tuple[float, float]) -> None:
    L, t, n, yaw = _frame(p_se, p_ne)
    # Exact photo-verified 7 symmetric zones scaled cleanly to real OSM length L (~60.30m)
    raw_zones = [
        ("end_s",     5.60, 2, 0.00),
        ("risalit_s", 12.80, 5, 0.48),
        ("curtain_s", 7.75, 3, 0.00),
        ("tower",     8.00, 3, 0.72),
        ("curtain_n", 7.75, 3, 0.00),
        ("risalit_n", 12.80, 5, 0.48),
        ("end_n",     5.60, 2, 0.00),
    ]
    raw_sum = sum(z[1] for z in raw_zones)
    scale = L / raw_sum

    cursor = 0.0
    for kind, w_raw, n_bays, proj in raw_zones:
        zw = w_raw * scale
        s0, s1 = cursor, cursor + zw
        sc = 0.5 * (s0 + s1)
        cursor = s1

        # Masonry shell + rustication + belts + cornice
        _lfacade_segment_shell(bm, p_se, t, n, yaw, s0, s1, proj, is_hero=True)

        # Cream-stone vertical quoin pilasters framing projecting risalits & central tower
        if proj > 0.1:
            for side_s in (s0 + 0.24, s1 - 0.24):
                _lbox(bm, p_se, t, n, yaw, side_s - 0.28, side_s + 0.28,
                      proj - 0.06, proj + 0.16, Z_BELT1_TOP, Z_F4_TOP, M_STONE)
                # Quoin bosses
                for qz in (6.1, 7.1, 8.1, 10.2, 11.3, 12.4, 14.5, 15.6):
                    _lbox(bm, p_se, t, n, yaw, side_s - 0.34, side_s + 0.34,
                          proj, proj + 0.20, qz, qz + 0.36, M_BUFF)

        # Sloped mansard roof behind cornice
        _lmansard_slope(bm, p_se, t, n, yaw, s0, s1, proj)

        # Bay spacing inside this zone
        pad = 0.65 if proj > 0.1 else 0.55
        bay_span = (zw - 2.0 * pad) / n_bays
        centers = [s0 + pad + (i + 0.5) * bay_span for i in range(n_bays)]

        for i, bc in enumerate(centers):
            warm = ((i + hash(kind)) % 5 == 0)
            is_door = (kind == "tower" and i == 1) or (kind == "risalit_n" and i == 2) or (kind == "end_s" and i == 0)
            # Ground-floor arched storefront / door
            _lstorefront_arch(bm, p_se, t, n, yaw, bc, proj,
                              w=min(1.88, bay_span * 0.72),
                              awning=(kind in ("tower", "curtain_s", "curtain_n", "risalit_s")),
                              is_door=is_door)
            # Floor 2 round-arched window
            _lwindow_arched(bm, p_se, t, n, yaw, bc, proj,
                            z_sill=Z_BELT1_TOP + 0.62, w=1.18, h=2.36, warm=warm)
            # Floor 3 piano-nobile ornate round-arched window
            _lwindow_arched(bm, p_se, t, n, yaw, bc, proj,
                            z_sill=Z_BELT2_TOP + 0.68, w=1.22, h=2.60,
                            warm=warm or (kind == "tower"),
                            with_apron=True, rich_hood=True)
            # Floor 4 rectangular window with hood
            _lwindow_rect(bm, p_se, t, n, yaw, bc, proj,
                          z_sill=Z_BELT3_TOP + 0.58, w=1.18, h=2.04, warm=warm)

            # Pier medallions (floor 3) & vertical cartouche panels (floor 4) on curtain & end bays!
            if kind in ("end_s", "end_n", "curtain_s", "curtain_n") and i < n_bays - 1:
                pm = 0.5 * (centers[i] + centers[i + 1])
                _lmedallion(bm, p_se, t, n, yaw, pm, proj, Z_BELT2_TOP + 1.98, r=0.44)
                _lcartouche(bm, p_se, t, n, yaw, pm, proj, Z_BELT3_TOP + 1.58, w=0.58, h=1.45)

        # Wrought-iron balconies on stone corbels
        if kind in ("risalit_s", "risalit_n"):
            # Spans center 3 bays on floor 3
            _lbalcony(bm, p_se, t, n, yaw, centers[1] - 0.85, centers[3] + 0.85, proj, Z_BELT2_TOP + 0.04, depth=0.92)
            # Ornate Renaissance scroll gable + 2 flanking arched dormers
            _lscroll_gable(bm, p_se, t, n, yaw, sc, proj, Z_CORNICE_TOP, width=6.60)
            _ldormer_arched(bm, p_se, t, n, yaw, s0 + 1.45, proj - 0.45, Z_CORNICE_TOP + 0.55)
            _ldormer_arched(bm, p_se, t, n, yaw, s1 - 1.45, proj - 0.45, Z_CORNICE_TOP + 0.55)
        elif kind == "tower":
            # Balconies on BOTH floor 3 AND floor 4 spanning all 3 tower bays!
            _lbalcony(bm, p_se, t, n, yaw, s0 + 0.45, s1 - 0.45, proj, Z_BELT2_TOP + 0.04, depth=1.05)
            _lbalcony(bm, p_se, t, n, yaw, s0 + 0.55, s1 - 0.55, proj, Z_BELT3_TOP + 0.04, depth=0.88)
            # Iconic central clock tower dome & lantern!
            _lcentral_clock_tower(bm, p_se, t, n, yaw, sc, proj, Z_CORNICE_TOP, width=zw)
        elif kind in ("curtain_s", "curtain_n"):
            # 2 arched dormers on each curtain mansard slope
            _ldormer_arched(bm, p_se, t, n, yaw, s0 + zw * 0.28, proj - 0.45, Z_CORNICE_TOP + 0.55)
            _ldormer_arched(bm, p_se, t, n, yaw, s0 + zw * 0.72, proj - 0.45, Z_CORNICE_TOP + 0.55)


# ---------------------------------------------------------------------------
# Chamfered Corner Bay + Spire Turret
# ---------------------------------------------------------------------------

def _build_chamfer_corner(bm: bmesh.types.BMesh, p0: tuple[float, float], p1: tuple[float, float]) -> None:
    L, t, n, yaw = _frame(p0, p1)
    sc = L * 0.5
    _lfacade_segment_shell(bm, p0, t, n, yaw, 0.0, L, 0.0, is_hero=True)
    # Corner pilasters flanking the single chamfer bay
    for sp in (0.32, L - 0.32):
        _lbox(bm, p0, t, n, yaw, sp - 0.28, sp + 0.28, -0.10, 0.18, Z_BELT1_TOP, Z_F4_TOP, M_STONE)
        # Sculpted herm/caryatid head capital accent below main cornice (photo _07.jpg & _16.jpg)
        _lbox(bm, p0, t, n, yaw, sp - 0.34, sp + 0.34, 0.02, 0.30, Z_F4_TOP - 0.55, Z_F4_TOP + 0.12, M_BUFF)
        cx, cy, cz = _pt(p0, t, n, sp, 0.26, Z_F4_TOP - 0.22)
        add_uv_sphere_o1(bm, (cx, cy, cz), (0.16, 0.14, 0.20), segs=8, rings=6, mat_idx=M_STONE)

    _lstorefront_arch(bm, p0, t, n, yaw, sc, 0.0, w=min(1.85, L * 0.52), awning=False, is_door=True)
    _lwindow_arched(bm, p0, t, n, yaw, sc, 0.0, z_sill=Z_BELT1_TOP + 0.62, w=1.18, h=2.36)
    _lwindow_arched(bm, p0, t, n, yaw, sc, 0.0, z_sill=Z_BELT2_TOP + 0.68, w=1.22, h=2.60, with_apron=True, rich_hood=True)
    _lwindow_rect(bm, p0, t, n, yaw, sc, 0.0, z_sill=Z_BELT3_TOP + 0.58, w=1.18, h=2.04)
    # Matching corner turret dome & 1890 weathervane spire
    _lcorner_turret(bm, p0, t, n, yaw, sc, 0.15, Z_CORNICE_TOP, radius=min(2.10, L * 0.48))


# ---------------------------------------------------------------------------
# Side Street (Torggatan / Storgatan) & Courtyard Facades
# ---------------------------------------------------------------------------

def _build_side_facade(bm: bmesh.types.BMesh, p0: tuple[float, float], p1: tuple[float, float],
                       is_street: bool) -> None:
    L, t, n, yaw = _frame(p0, p1)
    if L < 2.2:
        _lfacade_segment_shell(bm, p0, t, n, yaw, 0.0, L, 0.0, is_hero=False)
        return
    _lfacade_segment_shell(bm, p0, t, n, yaw, 0.0, L, 0.0, is_hero=is_street)
    _lmansard_slope(bm, p0, t, n, yaw, 0.0, L, 0.0)

    n_bays = max(1, int(round(L / 2.85)))
    pad = 0.65 if L > 6.0 else 0.35
    span = (L - 2.0 * pad) / n_bays
    for i in range(n_bays):
        bc = pad + (i + 0.5) * span
        if is_street:
            _lstorefront_arch(bm, p0, t, n, yaw, bc, 0.0, w=min(1.80, span * 0.68), awning=(i % 3 == 1))
        else:
            _lwindow_rect(bm, p0, t, n, yaw, bc, 0.0, z_sill=1.35, w=min(1.15, span * 0.55), h=2.30)
        _lwindow_arched(bm, p0, t, n, yaw, bc, 0.0, z_sill=Z_BELT1_TOP + 0.62, w=min(1.15, span * 0.58), h=2.30)
        _lwindow_arched(bm, p0, t, n, yaw, bc, 0.0, z_sill=Z_BELT2_TOP + 0.68, w=min(1.18, span * 0.58), h=2.55,
                        with_apron=is_street, rich_hood=is_street)
        _lwindow_rect(bm, p0, t, n, yaw, bc, 0.0, z_sill=Z_BELT3_TOP + 0.58, w=min(1.14, span * 0.58), h=2.00)
        if is_street and i % 2 == 1 and L > 10.0:
            _ldormer_arched(bm, p0, t, n, yaw, bc, -0.45, Z_CORNICE_TOP + 0.55, w=1.55, h=2.25)


# ---------------------------------------------------------------------------
# Solid Core Mass & Flat Roof Deck + Chimneys
# ---------------------------------------------------------------------------

def _build_core_and_roof(bm: bmesh.types.BMesh, fp_ccw: Sequence[tuple[float, float]]) -> None:
    """Extrude the exact OSM footprint core wall-to-roof (inset slightly inward so
    minor OSM polygon midpoint bows never poke past the hero curtain facade plane)."""
    cx = sum(p[0] for p in fp_ccw) / len(fp_ccw)
    cy = sum(p[1] for p in fp_ccw) / len(fp_ccw)
    core_pts: list[tuple[float, float]] = []
    for x, y in fp_ccw:
        dx, dy = cx - x, cy - y
        d = math.hypot(dx, dy)
        if d > 1e-4:
            # Pull inward by 0.55m (clears the +0.27m midpoint bow on east front)
            core_pts.append((x + dx / d * 0.55, y + dy / d * 0.55))
        else:
            core_pts.append((x, y))
    n = len(core_pts)
    vb = [bm.verts.new((x, y, 0.0)) for x, y in core_pts]
    vt = [bm.verts.new((x, y, Z_CORNICE_TOP)) for x, y in core_pts]
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((vb[i], vb[j], vt[j], vt[i]))
        f.material_index = M_BRICK
    # Flat upper roof slab closing the mansard interior
    vr = [bm.verts.new((x, y, Z_MANSARD_TOP - 0.15)) for x, y in core_pts]
    try:
        ft = bm.faces.new(vr)
        ft.material_index = M_ZINC
    except ValueError:
        pass
    try:
        fb = bm.faces.new(vt)
        fb.material_index = M_ZINC
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# Local Materials (non-destructive additions to shared library)
# ---------------------------------------------------------------------------

def _get_hirschska_materials(mats: dict[str, bpy.types.Material]) -> list[bpy.types.Material]:
    zinc = _make_running_brick_mat(
        "Mat_HirschskaZincRoof",
        (0.32, 0.42, 0.40), (0.25, 0.34, 0.33), (0.18, 0.25, 0.24),
        brick_w=0.45, row_h=0.38, mortar_sz=0.022, rough=0.42, bump_str=0.28, grime_fac=0.18,
    )
    wood = _make_solid_mat(
        "Mat_HirschskaWindowWood", (0.24, 0.11, 0.07), rough=0.48, noise_var=0.08, noise_scale=8.0, bump_str=0.08,
    )
    flag = _make_solid_mat(
        "Mat_HirschskaFlagWhite", (0.92, 0.91, 0.88), rough=0.82, noise_var=0.04, noise_scale=3.0, bump_str=0.05,
    )
    return [
        mats["brick_warm"],          # M_BRICK (warm terracotta-red brick matching photos)
        mats["stone_cream"],         # M_STONE
        mats["stone_buff"],          # M_BUFF (ochre sandstone rustication/quoins)
        mats["stone_granite_base"],  # M_GRANITE
        zinc,                        # M_ZINC (patinated grey-green zinc/copper roofs & domes)
        mats["glass_dark"],          # M_GLASS_DARK
        mats["glass_warm"],          # M_GLASS_WARM
        mats["iron_dark"],           # M_IRON
        wood,                        # M_WOOD
        mats["bronze_gold"],         # M_GOLD
        mats["clock_face"],          # M_CLOCK
        mats["awning_red"],          # M_AWNING
        flag,                        # M_FLAG
    ]


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------

def build_hirschska(
    city: dict,
    align: dict,
    col: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> list[bpy.types.Object]:
    """Build hero 3D Hirschska huset on its exact OSM footprint polygon."""
    target = None
    for b in city.get("buildings", []):
        if b.get("id") in HANDLED_IDS:
            target = b
            break
    if target is None:
        print("[facade_hirschska] WARNING: way/208415906 not found in city JSON")
        return []

    fp = ensure_ccw(target["footprint"])
    ue = align["u_east"]
    vn = align["v_north"]

    bm = bmesh.new()
    _build_core_and_roof(bm, fp)

    # Classify each edge geometrically against rotated street-grid basis
    n_pts = len(fp)
    east_edges: list[tuple[int, tuple[float, float], tuple[float, float]]] = []
    chamfer_edges: list[tuple[int, tuple[float, float], tuple[float, float]]] = []
    street_edges: list[tuple[int, tuple[float, float], tuple[float, float]]] = []
    court_edges: list[tuple[int, tuple[float, float], tuple[float, float]]] = []

    for i in range(n_pts):
        p0 = fp[i]
        p1 = fp[(i + 1) % n_pts]
        L, _t, norm, _yaw = _frame(p0, p1)
        dot_e = norm[0] * ue[0] + norm[1] * ue[1]
        dot_n = norm[0] * vn[0] + norm[1] * vn[1]
        if dot_e > 0.90 and L > 10.0:
            east_edges.append((i, p0, p1))
        elif dot_e > 0.45 and abs(dot_n) > 0.45 and 2.5 < L < 6.5:
            chamfer_edges.append((i, p0, p1))
        elif abs(dot_n) > 0.88 and L > 18.0:
            street_edges.append((i, p0, p1))
        else:
            court_edges.append((i, p0, p1))

    # Merge colinear east-front edges (SE -> NE) into one continuous 60.30m hero facade
    if east_edges:
        # In CCW order, east edges run sequentially from SE corner to NE corner
        east_indices = {e[0] for e in east_edges}
        # Find start edge whose p0 is NOT a p1 of another east edge
        start_e = next((e for e in east_edges if ((e[0] - 1) % n_pts) not in east_indices), east_edges[0])
        end_e = next((e for e in east_edges if ((e[0] + 1) % n_pts) not in east_indices), east_edges[-1])
        _build_east_front(bm, start_e[1], end_e[2])
    else:
        print("[facade_hirschska] WARNING: no east front edge detected")

    # Build chamfered turret corners
    for _i, p0, p1 in chamfer_edges:
        _build_chamfer_corner(bm, p0, p1)

    # Build North (Torggatan) & South (Storgatan) side street facades
    for _i, p0, p1 in street_edges:
        _build_side_facade(bm, p0, p1, is_street=True)

    # Build West E-shaped courtyard wings
    for _i, p0, p1 in court_edges:
        _build_side_facade(bm, p0, p1, is_street=False)

    # Roof chimneys along ridge of east wing
    if east_edges:
        east_indices = {e[0] for e in east_edges}
        start_e = next((e for e in east_edges if ((e[0] - 1) % n_pts) not in east_indices), east_edges[0])
        end_e = next((e for e in east_edges if ((e[0] + 1) % n_pts) not in east_indices), east_edges[-1])
        L, t, nrm, yaw = _frame(start_e[1], end_e[2])
        for frac in (0.14, 0.36, 0.64, 0.86):
            _lbox(bm, start_e[1], t, nrm, yaw, L * frac - 0.52, L * frac + 0.52,
                  -4.2, -3.4, Z_MANSARD_TOP - 0.3, Z_MANSARD_TOP + 1.85, M_BRICK)
            _lbox(bm, start_e[1], t, nrm, yaw, L * frac - 0.62, L * frac + 0.62,
                  -4.3, -3.3, Z_MANSARD_TOP + 1.85, Z_MANSARD_TOP + 2.08, M_STONE)

    mat_list = _get_hirschska_materials(mats)
    obj = finalize_bmesh(bm, "Hero_HirschskaHuset", mat_list, col, smooth=False)
    obj["osm_id"] = "way/208415906"
    obj["building_name"] = "Hirschska huset"
    print(
        f"[facade_hirschska] Built Hero_HirschskaHuset: "
        f"{len(obj.data.vertices)} verts, {len(obj.data.polygons)} faces "
        f"(east={len(east_edges)}, chamfers={len(chamfer_edges)}, "
        f"street={len(street_edges)}, court={len(court_edges)})"
    )
    return [obj]
