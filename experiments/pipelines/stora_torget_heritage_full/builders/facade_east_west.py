"""East/West & surrounding Stenstan heritage facade builder for Stora Torget v2.

Builds true 3D Neo-Renaissance / Late-19th-Century masonry relief directly on every
real-world OSM building footprint in `stora_torget_city.json` NOT listed in `exclude_ids`:
- Named East/West landmarks (`Rahmska huset`, `Handelsbankens hus`,
  `Sundsvallsbankens hus`, `Hedbergska huset`, `Kihlmanska huset`,
  `Nya Sparbankshuset`, `Försäkringsbolaget Sveas hus`, `Hantverksföreningens hus`,
  `Gamla Riksbankshuset`, `Thulehuset`, `Medelpads folkbank`, etc.) with bespoke
  palettes, arched voussoirs, wrought-iron balconies, corner quoins, turrets, and
  copper/slate roof accents.
- Cohesive photo-faithful procedural Stenstan 3D relief for all remaining unnamed
  OSM buildings (zero flat wallpaper boxes!).

Performance rule:
- Strictly O(1) bmesh insertion using `builders/common.py` helpers ONLY.
- NEVER calls `bmesh.ops.create_cube` or `bmesh.ops.recalc_face_normals`.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import bmesh
import bpy

from .common import (
    add_box_o1,
    add_cyl_o1,
    add_oriented_box_o1,
    add_prism_o1,
    add_quad_o1,
    ensure_ccw,
    finalize_bmesh,
)


# ---------------------------------------------------------------------------
# Material slot table (single multi-material bmesh keeps draw calls lean!)
# ---------------------------------------------------------------------------

MAT_ORDER = (
    "brick_red",          # 0
    "brick_dark_red",     # 1
    "brick_warm",         # 2
    "stone_cream",        # 3
    "stone_ochre",        # 4
    "stone_terracotta",   # 5
    "stone_buff",         # 6
    "stone_grey",         # 7
    "stone_granite_base", # 8
    "roof_slate",         # 9
    "copper_verdigris",   # 10
    "iron_dark",          # 11
    "glass_dark",         # 12
    "glass_warm",         # 13
    "awning_red",         # 14
    "awning_green",       # 15
    "awning_blue",        # 16
)

MAT_IDX: dict[str, int] = {k: i for i, k in enumerate(MAT_ORDER)}


# ---------------------------------------------------------------------------
# Curated profiles for named East/West/Stenstan landmarks
# (wall_mat, trim_mat, base_mat, roof_mat, is_hero, corner_turret, has_balconies, has_awnings)
# ---------------------------------------------------------------------------

LANDMARK_PROFILES: dict[str, dict[str, Any]] = {
    # East of Stora Torget / Esplanaden corner (visible in Storgatan photo 01c)
    "Rahmska huset": {
        "wall": "brick_red", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": True, "turret": True, "balconies": True,
        "awnings": True, "arched_floors": (0, 1), "gables": True,
    },
    # Monumental bank palace east of Esplanaden / Vängåvan
    "Handelsbankens hus": {
        "wall": "stone_ochre", "trim": "stone_cream", "base": "stone_grey",
        "roof": "roof_slate", "hero": True, "turret": True, "balconies": True,
        "awnings": False, "arched_floors": (0, 1), "gables": False,
    },
    # Grand southeast banking palace
    "Sundsvallsbankens hus": {
        "wall": "stone_terracotta", "trim": "stone_buff", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": True, "turret": True, "balconies": True,
        "awnings": False, "arched_floors": (0,), "gables": True,
    },
    # West Storgatan Neo-Renaissance landmark
    "Hedbergska huset": {
        "wall": "stone_buff", "trim": "stone_cream", "base": "stone_grey",
        "roof": "roof_slate", "hero": True, "turret": True, "balconies": True,
        "awnings": True, "arched_floors": (0, 1), "gables": True,
    },
    # Other notable Stenstan named landmarks
    "Nya Sparbankshuset": {
        "wall": "brick_warm", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": True, "turret": False, "balconies": True,
        "awnings": True, "arched_floors": (0,), "gables": False,
    },
    "Kihlmanska huset": {
        "wall": "stone_cream", "trim": "stone_buff", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": True, "turret": False, "balconies": True,
        "awnings": True, "arched_floors": (0, 1), "gables": False,
    },
    "Försäkringsbolaget Sveas hus": {
        "wall": "brick_dark_red", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": True, "turret": True, "balconies": True,
        "awnings": False, "arched_floors": (0, 1), "gables": True,
    },
    "Hantverksföreningens hus": {
        "wall": "brick_red", "trim": "stone_buff", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": True, "arched_floors": (0,), "gables": False,
    },
    "Gamla Riksbankshuset": {
        "wall": "stone_grey", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": True, "turret": False, "balconies": False,
        "awnings": False, "arched_floors": (0,), "gables": False,
    },
    "Gamla Sparbankshuset": {
        "wall": "stone_ochre", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": False, "arched_floors": (0,), "gables": False,
    },
    "Medelpads folkbank": {
        "wall": "stone_cream", "trim": "stone_buff", "base": "stone_grey",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": True, "arched_floors": (0,), "gables": False,
    },
    "Thulehuset": {
        "wall": "stone_ochre", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": True, "turret": True, "balconies": True,
        "awnings": True, "arched_floors": (0,), "gables": False,
    },
    "Strömbergska huset": {
        "wall": "brick_warm", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": True, "arched_floors": (0,), "gables": False,
    },
    "EPA-huset": {
        "wall": "stone_grey", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": False,
        "awnings": True, "arched_floors": (), "gables": False,
    },
    "Blå huset": {
        "wall": "stone_grey", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": True, "arched_floors": (0,), "gables": False,
    },
    "Sundsvalls tidnings hus": {
        "wall": "stone_terracotta", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": False, "arched_floors": (0,), "gables": False,
    },
    "Sveateatern": {
        "wall": "stone_cream", "trim": "stone_buff", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": True, "arched_floors": (0,), "gables": True,
    },
    "Tryckeribolagets hus": {
        "wall": "brick_red", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": False, "arched_floors": (0,), "gables": False,
    },
    "Wikströmska huset": {
        "wall": "brick_dark_red", "trim": "stone_buff", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": False, "arched_floors": (0,), "gables": False,
    },
    "Fiskaren Sundmans hus": {
        "wall": "stone_ochre", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": False,
        "awnings": False, "arched_floors": (0,), "gables": False,
    },
    "Sjömanshotellet": {
        "wall": "stone_buff", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": False,
        "awnings": True, "arched_floors": (), "gables": True,
    },
    "Telehuset": {
        "wall": "stone_terracotta", "trim": "stone_buff", "base": "stone_grey",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": False,
        "awnings": False, "arched_floors": (0,), "gables": False,
    },
    "Sundsvalls konsumentförening": {
        "wall": "stone_cream", "trim": "stone_buff", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": False,
        "awnings": True, "arched_floors": (), "gables": False,
    },
    "Villa Port Arthur": {
        "wall": "stone_buff", "trim": "stone_cream", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": True,
        "awnings": False, "arched_floors": (), "gables": True,
    },
    "Pingstkyrkan": {
        "wall": "stone_cream", "trim": "stone_buff", "base": "stone_granite_base",
        "roof": "roof_slate", "hero": False, "turret": False, "balconies": False,
        "awnings": False, "arched_floors": (), "gables": False,
    },
}

_UNNAMED_PALETTES = (
    ("stone_ochre", "stone_cream"),
    ("stone_buff", "stone_cream"),
    ("stone_cream", "stone_buff"),
    ("brick_red", "stone_cream"),
    ("brick_warm", "stone_cream"),
    ("stone_terracotta", "stone_buff"),
)


def _select_profile(bldg: dict, seed: int) -> dict[str, Any]:
    name = (bldg.get("name") or "").strip()
    if name in LANDMARK_PROFILES:
        return LANDMARK_PROFILES[name]

    # Map OSM palette tag cleanly to our Stenstan masonry library
    osm_pal = bldg.get("palette") or ""
    if "brick_red" in osm_pal:
        wall, trim = "brick_red", "stone_cream"
    elif "plaster_cream" in osm_pal:
        wall, trim = "stone_cream", "stone_buff"
    elif "stone_slate" in osm_pal:
        wall, trim = "stone_grey", "stone_cream"
    elif "stone_warm" in osm_pal:
        wall, trim = "brick_warm", "stone_cream"
    else:
        wall, trim = _UNNAMED_PALETTES[seed % len(_UNNAMED_PALETTES)]

    h = float(bldg.get("height") or 12.0)
    return {
        "wall": wall,
        "trim": trim,
        "base": "stone_granite_base",
        "roof": "roof_slate",
        "hero": False,
        "turret": False,
        "balconies": h >= 12.0 and (seed % 3 == 0),
        "awnings": h >= 10.0 and (seed % 2 == 0),
        "arched_floors": (0,) if h >= 11.0 and (seed % 2 == 0) else (),
        "gables": (bldg.get("roof_shape") == "gabled"),
    }


# ---------------------------------------------------------------------------
# O(1) Architectural detail builders
# ---------------------------------------------------------------------------

def _add_arch_voussoirs(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    cz: float,
    tx: float,
    ty: float,
    nx: float,
    ny: float,
    r_inner: float,
    r_outer: float,
    depth: float,
    mat_idx: int,
    n_stones: int = 7,
) -> None:
    """Place individual wedge-like 3D arch voussoir stones + projecting keystone in O(n_stones)."""
    r_mid = 0.5 * (r_inner + r_outer)
    span_r = r_outer - r_inner
    arc_step = math.pi / n_stones
    tang_w = r_mid * arc_step * 0.90
    yaw = math.atan2(ty, tx)

    for k in range(n_stones):
        theta = (k + 0.5) * arc_step
        ct = math.cos(theta)
        st = math.sin(theta)
        is_key = (k == n_stones // 2)
        h_stone = span_r * (1.28 if is_key else 1.0)
        d_stone = depth * (1.24 if is_key else 1.0)
        sx = cx + tx * (r_mid * ct) + nx * (0.5 * d_stone)
        sy = cy + ty * (r_mid * ct) + ny * (0.5 * d_stone)
        sz = cz + r_mid * st
        # Rotate voussoir wedge cleanly in wall plane using tilted local box
        add_box_o1(
            bm,
            (sx, sy, sz),
            (tang_w * (1.12 if is_key else 1.0), d_stone, h_stone),
            rot_z=yaw,
            rot_y=(theta - 0.5 * math.pi),
            mat_idx=mat_idx,
        )


def _add_balcony(
    bm: bmesh.types.BMesh,
    bx: float,
    by: float,
    bz: float,
    tx: float,
    ty: float,
    nx: float,
    ny: float,
    yaw: float,
    width: float,
    trim_idx: int,
    iron_idx: int,
) -> None:
    """3D projecting stone balcony slab + corbel brackets + wrought-iron railing & balusters."""
    depth = 0.88
    cx = bx + nx * (depth * 0.5)
    cy = by + ny * (depth * 0.5)
    # Stone floor slab + subtle underside molding
    add_box_o1(bm, (cx, cy, bz - 0.08), (width, depth, 0.16), rot_z=yaw, mat_idx=trim_idx)
    add_box_o1(bm, (bx + nx * 0.28, by + ny * 0.28, bz - 0.22), (width - 0.12, 0.56, 0.12), rot_z=yaw, mat_idx=trim_idx)
    # Scrolled stone corbel brackets under balcony
    for off in (-width * 0.34, width * 0.34):
        kx = bx + tx * off + nx * 0.26
        ky = by + ty * off + ny * 0.26
        add_box_o1(bm, (kx, ky, bz - 0.42), (0.20, 0.52, 0.32), rot_z=yaw, mat_idx=trim_idx)

    # Wrought-iron top/bottom rails (front + sides)
    rail_h = 0.92
    fx = bx + nx * (depth - 0.06)
    fy = by + ny * (depth - 0.06)
    add_box_o1(bm, (fx, fy, bz + rail_h), (width - 0.06, 0.06, 0.06), rot_z=yaw, mat_idx=iron_idx)
    add_box_o1(bm, (fx, fy, bz + 0.10), (width - 0.06, 0.05, 0.05), rot_z=yaw, mat_idx=iron_idx)
    for side in (-1.0, 1.0):
        sx = bx + tx * (side * (width * 0.5 - 0.04)) + nx * (depth * 0.5)
        sy = by + ty * (side * (width * 0.5 - 0.04)) + ny * (depth * 0.5)
        add_box_o1(bm, (sx, sy, bz + rail_h), (0.06, depth, 0.06), rot_z=yaw, mat_idx=iron_idx)
        add_box_o1(bm, (sx, sy, bz + 0.10), (0.05, depth, 0.05), rot_z=yaw, mat_idx=iron_idx)
    # Front balusters
    n_bal = max(4, int(width / 0.28))
    for i in range(n_bal + 1):
        u = -0.5 * (width - 0.14) + (width - 0.14) * (i / n_bal)
        px = fx + tx * u
        py = fy + ty * u
        add_box_o1(bm, (px, py, bz + 0.5 * rail_h), (0.04, 0.04, rail_h), rot_z=yaw, mat_idx=iron_idx)


def _add_dormer(
    bm: bmesh.types.BMesh,
    dx: float,
    dy: float,
    dz: float,
    yaw: float,
    trim_idx: int,
    roof_idx: int,
    glass_idx: int,
) -> None:
    """Classic Stenstan arched/pedimented mansard dormer window in O(1)."""
    add_box_o1(bm, (dx, dy, dz), (1.36, 1.50, 1.60), rot_z=yaw, mat_idx=trim_idx)
    # Glass facing outward (+Y in local rotated frame? Wait: outward normal is -Y when yaw = atan2(dy, dx) for CCW!)
    # Shift glass along local -Y by 0.78m
    nx = math.sin(yaw)
    ny = -math.cos(yaw)
    add_box_o1(bm, (dx + nx * 0.76, dy + ny * 0.76, dz - 0.04), (0.92, 0.08, 1.12), rot_z=yaw, mat_idx=glass_idx)
    # Cross mullion
    add_box_o1(bm, (dx + nx * 0.80, dy + ny * 0.80, dz + 0.06), (0.92, 0.05, 0.06), rot_z=yaw, mat_idx=trim_idx)
    add_box_o1(bm, (dx + nx * 0.80, dy + ny * 0.80, dz - 0.04), (0.06, 0.05, 1.12), rot_z=yaw, mat_idx=trim_idx)
    # Slate cap + pediment rim
    add_box_o1(bm, (dx, dy, dz + 0.86), (1.58, 1.72, 0.16), rot_z=yaw, mat_idx=roof_idx)
    add_box_o1(bm, (dx + nx * 0.12, dy + ny * 0.12, dz + 1.04), (1.18, 1.38, 0.24), rot_z=yaw, mat_idx=roof_idx)


def _add_corner_turret(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    h: float,
    trim_idx: int,
    wall_idx: int,
    copper_idx: int,
    glass_idx: int,
) -> None:
    """Signature Sundsvall Neo-Renaissance corner oriel turret with verdigris copper bell spire."""
    r = 1.65
    # Stepped corbelled base
    add_cyl_o1(bm, (cx, cy, h - 4.8), r * 0.55, r * 0.96, 1.35, segs=8, mat_idx=trim_idx)
    # Octagonal turret drum
    add_cyl_o1(bm, (cx, cy, h - 1.9), r, r, 4.4, segs=8, mat_idx=wall_idx)
    # Turret windows on outer sides
    for k in range(8):
        ang = k * (math.pi / 4.0)
        wx = cx + math.cos(ang) * (r * 0.94)
        wy = cy + math.sin(ang) * (r * 0.94)
        add_box_o1(bm, (wx, wy, h - 1.9), (0.14, 0.62, 1.65), rot_z=ang, mat_idx=glass_idx)
    # Cornice ring
    add_cyl_o1(bm, (cx, cy, h + 0.42), r * 1.02, r * 1.18, 0.42, segs=8, mat_idx=trim_idx)
    # Ogee bell-shaped copper dome + lantern + finial spire
    add_cyl_o1(bm, (cx, cy, h + 2.1), r * 1.16, r * 0.68, 3.0, segs=10, mat_idx=copper_idx)
    add_cyl_o1(bm, (cx, cy, h + 4.35), r * 0.70, r * 0.22, 1.8, segs=10, mat_idx=copper_idx)
    add_cyl_o1(bm, (cx, cy, h + 6.45), 0.14, 0.03, 2.8, segs=8, mat_idx=copper_idx)


def _add_roof_for_polygon(
    bm: bmesh.types.BMesh,
    pts: list[tuple[float, float]],
    h: float,
    roof_shape: str,
    roof_idx: int,
    trim_idx: int,
    iron_idx: int,
    is_hero: bool,
) -> None:
    n = len(pts)
    if n < 3:
        return
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n

    if h < 6.0 or roof_shape in ("flat", "skillion"):
        # Parapet rim + flat cap
        for i in range(n):
            p0 = pts[i]
            p1 = pts[(i + 1) % n]
            add_oriented_box_o1(bm, p0, p1, h, h + 0.42, 0.36, outward_offset=0.04, mat_idx=trim_idx)
        add_prism_o1(bm, pts, h, h + 0.18, mat_idx=roof_idx, cap_top=True, cap_bottom=False)
        return

    if roof_shape == "pyramidal":
        apex = (cx, cy, h + 2.4)
        for i in range(n):
            p0 = pts[i]
            p1 = pts[(i + 1) % n]
            v0 = bm.verts.new((p0[0], p0[1], h))
            v1 = bm.verts.new((p1[0], p1[1], h))
            va = bm.verts.new(apex)
            f = bm.faces.new((v0, v1, va))
            f.material_index = roof_idx
        return

    if roof_shape in ("hipped", "side_hipped"):
        inset = 0.42
        rh = 3.2 if h >= 12.0 else 2.2
    elif roof_shape == "gabled":
        inset = 0.56
        rh = 3.4 if h >= 12.0 else 2.4
    else:
        # Classic Stenstan mansard!
        inset = 0.78 if h >= 10.0 else 0.88
        rh = 2.95 if h >= 10.0 else 1.85

    top_pts = [(cx + (x - cx) * inset, cy + (y - cy) * inset) for x, y in pts]
    for i in range(n):
        j = (i + 1) % n
        add_quad_o1(
            bm,
            (pts[i][0], pts[i][1], h),
            (pts[j][0], pts[j][1], h),
            (top_pts[j][0], top_pts[j][1], h + rh),
            (top_pts[i][0], top_pts[i][1], h + rh),
            mat_idx=roof_idx,
        )
    # Flat upper roof deck cap
    try:
        vt = [bm.verts.new((x, y, h + rh)) for x, y in top_pts]
        f = bm.faces.new(vt)
        f.material_index = roof_idx
    except ValueError:
        pass

    # Subtle iron ridge cresting along the upper eaves of hero mansard buildings
    if is_hero and roof_shape == "mansard":
        for i in range(n):
            p0 = top_pts[i]
            p1 = top_pts[(i + 1) % n]
            if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= 4.0:
                add_oriented_box_o1(bm, p0, p1, h + rh, h + rh + 0.36, 0.08, outward_offset=0.0, mat_idx=iron_idx)


def _dress_facade_edge(
    bm: bmesh.types.BMesh,
    p0: tuple[float, float],
    p1: tuple[float, float],
    h: float,
    profile: dict[str, Any],
    levels_hint: float | None,
    seed: int,
    edge_idx: int,
) -> None:
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 3.4:
        return
    tx = dx / length
    ty = dy / length
    # Outward normal for CCW polygon
    nx = ty
    ny = -tx
    yaw = math.atan2(dy, dx)
    mx = 0.5 * (p0[0] + p1[0])
    my = 0.5 * (p0[1] + p1[1])

    trim_i = MAT_IDX[profile["trim"]]
    base_i = MAT_IDX[profile["base"]]
    roof_i = MAT_IDX[profile["roof"]]
    iron_i = MAT_IDX["iron_dark"]
    g_dark = MAT_IDX["glass_dark"]
    g_warm = MAT_IDX["glass_warm"]
    wall_i = MAT_IDX[profile["wall"]]
    is_hero = bool(profile["hero"])

    # Determine floor count from OSM levels or building height
    if levels_hint and levels_hint >= 1.0:
        n_floors = max(1, min(6, int(round(levels_hint))))
        floor_h = max(3.2, min(4.6, (h - 0.8) / n_floors))
    else:
        floor_h = 3.80
        n_floors = max(1, min(6, int((h - 0.9) / floor_h)))

    # 1. Granite base plinth ledge
    plinth_h = min(0.92, h * 0.16)
    add_oriented_box_o1(bm, p0, p1, 0.0, plinth_h, 0.24, outward_offset=0.09, mat_idx=base_i)

    # 2. Horizontal stringcourses between storeys
    for fi in range(1, n_floors):
        zf = 0.35 + fi * floor_h
        if zf < h - 1.1:
            band_h = 0.34 if fi == 1 else 0.24
            band_d = 0.30 if fi == 1 else 0.22
            add_oriented_box_o1(bm, p0, p1, zf - band_h * 0.5, zf + band_h * 0.5, band_d, outward_offset=band_d * 0.45, mat_idx=trim_i)

    # 3. Projecting main cornice + dentil brackets on multi-storey walls
    corn_d = 0.62 if is_hero else 0.48
    add_oriented_box_o1(bm, p0, p1, h - 0.46, h + 0.04, corn_d, outward_offset=corn_d * 0.44, mat_idx=trim_i)
    if h >= 9.0 and length >= 6.0:
        n_dent = max(2, int(length / 1.35))
        for di in range(n_dent):
            s = (di + 0.5) * (length / n_dent)
            bx = p0[0] + tx * s + nx * (corn_d * 0.30)
            by = p0[1] + ty * s + ny * (corn_d * 0.30)
            add_box_o1(bm, (bx, by, h - 0.56), (0.18, 0.28, 0.22), rot_z=yaw, mat_idx=trim_idx_val(trim_i))

    # 4. Corner quoins / rusticated pilasters on tall multi-storey buildings
    if h >= 9.5 and length >= 7.5:
        n_quoins = max(4, int(h / 0.95))
        qh = (h - plinth_h - 0.6) / n_quoins
        for side_s, side_sign in ((0.28, 1.0), (length - 0.28, -1.0)):
            qx = p0[0] + tx * side_s + nx * 0.08
            qy = p0[1] + ty * side_s + ny * 0.08
            for qi in range(n_quoins):
                if qi % 2 == 0:
                    qw = 0.58 if is_hero else 0.44
                else:
                    qw = 0.36 if is_hero else 0.28
                qz = plinth_h + (qi + 0.5) * qh
                add_box_o1(bm, (qx + tx * side_sign * (qw * 0.15), qy + ty * side_sign * (qw * 0.15), qz), (qw, 0.18, qh * 0.86), rot_z=yaw, mat_idx=trim_i)

    # 5. Window bays
    bay_sp = 2.85 if is_hero else 3.40
    n_bays = max(1, int((length - 1.5) / bay_sp))
    start_s = 0.5 * (length - (n_bays - 1) * bay_sp)
    arched_floors = profile["arched_floors"]
    awning_choices = (MAT_IDX["awning_red"], MAT_IDX["awning_green"], MAT_IDX["awning_blue"])
    awning_i = awning_choices[(seed + edge_idx) % 3]

    for bi in range(n_bays):
        s = start_s + bi * bay_sp
        ux = p0[0] + tx * s
        uy = p0[1] + ty * s

        for fi in range(n_floors):
            zf = 1.05 + fi * floor_h if fi > 0 else 0.72
            win_w = 1.24 if fi > 0 else min(1.88, bay_sp * 0.62)
            win_h = min(2.05, floor_h * 0.56) if fi > 0 else min(2.55, floor_h * 0.66)
            if zf + win_h + 0.45 > h - 0.55:
                continue

            warm = ((seed * 17 + edge_idx * 11 + bi * 7 + fi * 5) % 4 == 0)
            gi = g_warm if warm else g_dark

            # Slightly recessed glass pane + proud stone surround frame
            gx = ux + nx * 0.04
            gy = uy + ny * 0.04
            add_box_o1(bm, (gx, gy, zf + win_h * 0.5), (win_w, 0.08, win_h), rot_z=yaw, mat_idx=gi)

            fx = ux + nx * 0.11
            fy = uy + ny * 0.11
            # Projecting sill slab
            add_box_o1(bm, (fx + nx * 0.03, fy + ny * 0.03, zf - 0.09), (win_w + 0.44, 0.28, 0.18), rot_z=yaw, mat_idx=trim_i)
            # Side jamb pilasters
            for side in (-1.0, 1.0):
                jx = fx + tx * side * (win_w * 0.5 + 0.10)
                jy = fy + ty * side * (win_w * 0.5 + 0.10)
                add_box_o1(bm, (jx, jy, zf + win_h * 0.5), (0.20, 0.22, win_h + 0.08), rot_z=yaw, mat_idx=trim_i)
            # Cross mullions
            add_box_o1(bm, (fx, fy, zf + win_h * 0.62), (win_w, 0.09, 0.07), rot_z=yaw, mat_idx=trim_i)
            add_box_o1(bm, (fx, fy, zf + win_h * 0.50), (0.07, 0.09, win_h), rot_z=yaw, mat_idx=trim_i)

            # Floor-specific lintel / arch voussoirs / pediment
            if fi in arched_floors and length >= 7.0:
                _add_arch_voussoirs(
                    bm,
                    ux + nx * 0.02,
                    uy + ny * 0.02,
                    zf + win_h - 0.10,
                    tx, ty, nx, ny,
                    win_w * 0.48,
                    win_w * 0.48 + 0.24,
                    0.24,
                    trim_i,
                    n_stones=7 if is_hero else 5,
                )
            elif fi == 1 and is_hero:
                # Piano-nobile projecting triangular/stepped pediment hood
                add_box_o1(bm, (fx + nx * 0.05, fy + ny * 0.05, zf + win_h + 0.14), (win_w + 0.56, 0.34, 0.20), rot_z=yaw, mat_idx=trim_i)
                add_box_o1(bm, (fx + nx * 0.04, fy + ny * 0.04, zf + win_h + 0.34), (win_w * 0.72, 0.26, 0.20), rot_z=yaw, mat_idx=trim_i)
            else:
                add_box_o1(bm, (fx + nx * 0.03, fy + ny * 0.03, zf + win_h + 0.13), (win_w + 0.48, 0.26, 0.20), rot_z=yaw, mat_idx=trim_i)

            # Ground-floor storefront awning on commercial streets
            if fi == 0 and profile["awnings"] and h >= 10.0 and length >= 10.0 and (bi % 2 == 0 or is_hero):
                ax = ux + nx * 0.62
                ay = uy + ny * 0.62
                add_box_o1(bm, (ax, ay, zf + win_h + 0.12), (win_w + 0.30, 1.18, 0.12), rot_z=yaw, rot_x=0.38, mat_idx=awning_i)

            # Wrought-iron balcony on selected piano-nobile / 3rd-floor bays
            if fi == 1 and profile["balconies"] and n_bays >= 3 and (bi == n_bays // 2 or (is_hero and bi in (1, n_bays - 2))):
                _add_balcony(
                    bm, ux, uy, zf - 0.04, tx, ty, nx, ny, yaw,
                    width=min(2.6, win_w + 0.85),
                    trim_idx=trim_i,
                    iron_idx=iron_i,
                )

    # 6. Mansard roof dormers on tall buildings
    if h >= 10.5 and length >= 8.5 and n_bays >= 2:
        for bi in range(n_bays):
            if is_hero or bi % 2 == 0:
                s = start_s + bi * bay_sp
                dx = p0[0] + tx * s - nx * 0.85
                dy = p0[1] + ty * s - ny * 0.85
                _add_dormer(bm, dx, dy, h + 1.05, yaw, trim_i, roof_i, g_dark)

    # 7. Decorative stepped gable on hero red-brick/landmark long facades
    if profile["gables"] and is_hero and length >= 14.0 and edge_idx % 2 == 0:
        gx = mx - nx * 0.25
        gy = my - ny * 0.25
        add_box_o1(bm, (gx, gy, h + 1.35), (5.2, 0.85, 2.7), rot_z=yaw, mat_idx=wall_i)
        add_box_o1(bm, (gx + nx * 0.12, gy + ny * 0.12, h + 2.78), (5.6, 1.05, 0.30), rot_z=yaw, mat_idx=trim_i)
        add_box_o1(bm, (gx, gy, h + 3.45), (2.8, 0.80, 1.25), rot_z=yaw, mat_idx=wall_i)
        add_box_o1(bm, (gx + nx * 0.10, gy + ny * 0.10, h + 4.18), (3.1, 0.96, 0.26), rot_z=yaw, mat_idx=trim_i)


def trim_idx_val(i: int) -> int:
    return i


def _find_corner_for_turret(pts: list[tuple[float, float]], plaza_center: tuple[float, float]) -> tuple[float, float]:
    """Choose the building footprint corner closest to Stora Torget / Esplanaden plaza center."""
    pcx, pcy = plaza_center
    return min(pts, key=lambda p: (p[0] - pcx) ** 2 + (p[1] - pcy) ** 2)


# ---------------------------------------------------------------------------
# Public builder entry point
# ---------------------------------------------------------------------------

def build_east_west(
    city: dict,
    align: dict,
    col: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    exclude_ids: set[str],
) -> list[bpy.types.Object]:
    """Build all East/West landmarks and remaining Stenstan buildings not in `exclude_ids`."""
    mat_list = [mats[k] for k in MAT_ORDER]
    bm_landmarks = bmesh.new()
    bm_district = bmesh.new()
    plaza_center = tuple(align.get("plaza_center", (0.0, 0.0)))

    handled_count = 0
    landmark_count = 0

    for seed, bldg in enumerate(city.get("buildings", [])):
        bid = str(bldg.get("id", ""))
        if bid in exclude_ids:
            continue
        raw_pts = bldg.get("footprint") or []
        if len(raw_pts) < 3:
            continue

        pts = ensure_ccw(raw_pts)
        h = float(bldg.get("height") or 12.0)
        roof_shape = str(bldg.get("roof_shape") or "mansard").lower()
        levels_hint = bldg.get("levels")
        name = (bldg.get("name") or "").strip()

        profile = _select_profile(bldg, seed)
        is_landmark = (name in LANDMARK_PROFILES) or bool(profile["hero"])
        bm = bm_landmarks if is_landmark else bm_district

        # Extrude main building shell
        add_prism_o1(bm, pts, 0.0, h, mat_idx=MAT_IDX[profile["wall"]], cap_top=True, cap_bottom=False)
        # Roof tailored to OSM roof_shape
        _add_roof_for_polygon(
            bm, pts, h, roof_shape,
            roof_idx=MAT_IDX[profile["roof"]],
            trim_idx=MAT_IDX[profile["trim"]],
            iron_idx=MAT_IDX["iron_dark"],
            is_hero=bool(profile["hero"]),
        )
        # Dress every facade edge with true 3D Neo-Renaissance relief
        n = len(pts)
        for ei in range(n):
            _dress_facade_edge(bm, pts[ei], pts[(ei + 1) % n], h, profile, levels_hint, seed, ei)

        # Signature corner turret with copper bell spire on hero East/West landmarks
        if profile["turret"] and h >= 12.0:
            tcx, tcy = _find_corner_for_turret(pts, plaza_center)
            _add_corner_turret(
                bm, tcx, tcy, h,
                trim_idx=MAT_IDX[profile["trim"]],
                wall_idx=MAT_IDX[profile["wall"]],
                copper_idx=MAT_IDX["copper_verdigris"],
                glass_idx=MAT_IDX["glass_dark"],
            )

        handled_count += 1
        if is_landmark:
            landmark_count += 1

    objs: list[bpy.types.Object] = []
    if len(bm_landmarks.faces) > 0:
        objs.append(finalize_bmesh(bm_landmarks, "Stenstan_EastWest_Landmarks", mat_list, col))
    else:
        bm_landmarks.free()

    if len(bm_district.faces) > 0:
        objs.append(finalize_bmesh(bm_district, "Stenstan_Surrounding_District", mat_list, col))
    else:
        bm_district.free()

    print(f"[facade_east_west] built {handled_count} buildings ({landmark_count} named/hero landmarks), excluded {len(exclude_ids)}")
    return objs
