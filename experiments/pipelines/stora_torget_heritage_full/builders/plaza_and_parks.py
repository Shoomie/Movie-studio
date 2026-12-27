"""Rotated, GIS-aligned plaza, parks, street furniture, and OSM trees for Stora Torget v2.

Everything is constructed in the exact OSM street-grid basis (u_east, v_north) from
`gis_alignment.json` — ZERO hard-coded axis-aligned rectangles.
"""

from __future__ import annotations

import math
from typing import Any

import bmesh
import bpy

from .common import (
    add_box_o1,
    add_cyl_o1,
    add_oriented_box_o1,
    add_prism_o1,
    add_uv_sphere_o1,
    finalize_bmesh,
    uv_to_xy,
    xy_to_uv,
)


def _add_uv_box(
    bm: bmesh.types.BMesh,
    u_center: float,
    v_center: float,
    z_center: float,
    su: float,
    sv: float,
    sz: float,
    align: dict,
    local_rot: float = 0.0,
    mat_idx: int = 0,
) -> None:
    cx, cy = uv_to_xy(u_center, v_center, align)
    az = float(align["azimuth_rad"])
    add_box_o1(bm, (cx, cy, z_center), (su, sv, sz), rot_z=az + local_rot, mat_idx=mat_idx)


def build_plaza_and_parks(
    city: dict[str, Any],
    align: dict[str, Any],
    col: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    storm_mode: bool = False,
    include_legacy_trees_and_planters: bool = True,
) -> list[bpy.types.Object]:
    """Build Stora Torget granite plaza, Esplanaden, Stadshusparken, Vängåvan, furniture & OSM trees.

    When `include_legacy_trees_and_planters=False`, skips the legacy sphere trees
    (`Trees_Trunks`, `Trees_CanopiesMain`, `Trees_CanopiesAlt`), the 4 octagonal
    planters + `Plaza_PlanterSoil`, and the 4 legacy benches (including stone legs),
    while keeping bollards (`Plaza_Bollards`) and 5-globe streetlamps.
    """
    _ = storm_mode  # Material wet/storm state is configured via build_material_library(storm_mode=...)
    created: list[bpy.types.Object] = []

    az = float(align["azimuth_rad"])
    pc_x, pc_y = float(align["plaza_center"][0]), float(align["plaza_center"][1])
    hu, hv = float(align["plaza_half_size"][0]), float(align["plaza_half_size"][1])
    uv_bounds = align.get("plaza_uv_bounds", {})
    if uv_bounds:
        u_min = float(uv_bounds["u_min"])
        u_max = float(uv_bounds["u_max"])
        v_min = float(uv_bounds["v_min"])
        v_max = float(uv_bounds["v_max"])
        cu = 0.5 * (u_min + u_max)
        cv = 0.5 * (v_min + v_max)
    else:
        cu, cv = xy_to_uv(pc_x, pc_y, align)
        u_min, u_max = cu - hu, cu + hu
        v_min, v_max = cv - hv, cv + hv

    sx_statue, sy_statue = float(align["statue_pos"][0]), float(align["statue_pos"][1])
    su, sv = xy_to_uv(sx_statue, sy_statue, align)

    # 1. Base city asphalt ground (aligned to street grid)
    bm_asph = bmesh.new()
    add_box_o1(bm_asph, (0.0, 0.0, -0.09), (520.0, 520.0, 0.14), rot_z=az)
    created.append(finalize_bmesh(bm_asph, "Ground_CityAsphalt", mats["asphalt"], col))

    # 2. Existing OSM pedestrian plaza polygons (rendered directly in real OSM coords, UV-aligned to grid)
    bm_osm_plazas = bmesh.new()
    for pl in city.get("plazas", []):
        poly = pl.get("polygon", [])
        if len(poly) >= 3:
            add_prism_o1(bm_osm_plazas, poly, -0.02, 0.012, mat_idx=0, cap_top=True, uv_align=align)
    created.append(finalize_bmesh(bm_osm_plazas, "Plaza_OSMPedestrianAreas", mats["plaza_light"], col))

    # 3. Stora Torget warm-granite main field (exact rotated rectangle from align)
    bm_warm = bmesh.new()
    _add_uv_box(bm_warm, cu, cv, 0.0, u_max - u_min, v_max - v_min, 0.04, align)
    created.append(finalize_bmesh(bm_warm, "Plaza_WarmGranite", mats["plaza_warm"], col))

    # 4. Outer perimeter walk, octagonal inner ring & 4 radiating X-cross bands
    bm_light = bmesh.new()
    walk_w = 4.2
    _add_uv_box(bm_light, u_min + walk_w * 0.5, cv, 0.022, walk_w, v_max - v_min, 0.022, align)
    _add_uv_box(bm_light, u_max - walk_w * 0.5, cv, 0.022, walk_w, v_max - v_min, 0.022, align)
    _add_uv_box(bm_light, cu, v_min + walk_w * 0.5, 0.022, u_max - u_min, walk_w, 0.022, align)
    _add_uv_box(bm_light, cu, v_max - walk_w * 0.5, 0.022, u_max - u_min, walk_w, 0.022, align)

    # Central octagonal light-granite ring centered on the EXACT OSM statue coordinates
    oct_r = 11.2
    oct_side = 2.0 * oct_r * math.tan(math.pi / 8.0) + 1.0
    for i in range(8):
        ang = i * (math.pi / 4.0)
        ru = su + math.cos(ang) * oct_r
        rv = sv + math.sin(ang) * oct_r
        _add_uv_box(bm_light, ru, rv, 0.026, oct_side, 2.25, 0.022, align, local_rot=ang + math.pi * 0.5)

    # Inner circular granite apron directly under the statue pedestal (UV-aligned to plaza grid)
    add_cyl_o1(bm_light, (sx_statue, sy_statue, 0.032), 4.6, 4.4, 0.04, segs=24, rot_z=az, uv_align=align)

    # 4 radiating diagonal X-cross bands connecting the octagonal ring to the 4 true rotated corners
    corners_uv = [
        (u_max - walk_w * 0.5, v_max - walk_w * 0.5),
        (u_min + walk_w * 0.5, v_max - walk_w * 0.5),
        (u_min + walk_w * 0.5, v_min + walk_w * 0.5),
        (u_max - walk_w * 0.5, v_min + walk_w * 0.5),
    ]
    for cu_c, cv_c in corners_uv:
        du = cu_c - su
        dv = cv_c - sv
        dist = math.hypot(du, dv)
        if dist <= oct_r + 1.0:
            continue
        ux, uy = du / dist, dv / dist
        p0 = uv_to_xy(su + ux * (oct_r - 0.6), sv + uy * (oct_r - 0.6), align)
        p1 = uv_to_xy(cu_c, cv_c, align)
        add_oriented_box_o1(bm_light, p0, p1, 0.015, 0.040, thickness=2.6, outward_offset=0.0)

    # Esplanaden longitudinal pedestrian walk flanks
    _add_uv_box(bm_light, 68.5, -5.0, 0.018, 3.2, 235.0, 0.025, align)
    _add_uv_box(bm_light, 89.5, -5.0, 0.018, 3.2, 235.0, 0.025, align)

    # Fountain stone rings in Stadshusparken & Vängåvan
    esp_u = 78.8
    # Derive Stadshusparken & Vängåvan centers from real OSM tree clusters (with clean fallback)
    st_pts = [xy_to_uv(t["pos"][0], t["pos"][1], align) for t in city.get("trees", [])]
    sh_trees = [p for p in st_pts if -35.0 <= p[0] <= 35.0 and -155.0 <= p[1] <= -95.0]
    van_trees = [p for p in st_pts if 100.0 <= p[0] <= 155.0 and -40.0 <= p[1] <= 40.0]

    if sh_trees:
        sh_u = sum(p[0] for p in sh_trees) / len(sh_trees)
        sh_v = sum(p[1] for p in sh_trees) / len(sh_trees)
    else:
        sh_u, sh_v = -2.0, -120.0

    if van_trees:
        van_u = sum(p[0] for p in van_trees) / len(van_trees)
        van_v = sum(p[1] for p in van_trees) / len(van_trees)
    else:
        van_u, van_v = 124.0, 4.0

    sh_x, sh_y = uv_to_xy(sh_u, sh_v, align)
    van_x, van_y = uv_to_xy(van_u, van_v, align)
    add_cyl_o1(bm_light, (sh_x, sh_y, 0.055), 8.2, 8.0, 0.09, segs=28, rot_z=az, uv_align=align)
    add_cyl_o1(bm_light, (van_x, van_y, 0.055), 8.4, 8.2, 0.09, segs=28, rot_z=az, uv_align=align)
    created.append(finalize_bmesh(bm_light, "Plaza_LightBands", mats["plaza_light"], col))

    # 5. Raised granite curb stones framing Stora Torget and Esplanaden
    bm_curb = bmesh.new()
    c_corners = [
        uv_to_xy(u_min, v_min, align),
        uv_to_xy(u_max, v_min, align),
        uv_to_xy(u_max, v_max, align),
        uv_to_xy(u_min, v_max, align),
    ]
    for i in range(4):
        add_oriented_box_o1(bm_curb, c_corners[i], c_corners[(i + 1) % 4], 0.0, 0.16, thickness=0.38, outward_offset=0.19)
    # Esplanaden median curbs
    esp_trees = [p for p in st_pts if 65.0 <= p[0] <= 92.0]
    if esp_trees:
        esp_u = sum(p[0] for p in esp_trees) / len(esp_trees)
        esp_v0 = min(p[1] for p in esp_trees) - 8.0
        esp_v1 = max(p[1] for p in esp_trees) + 8.0
    else:
        esp_v0, esp_v1 = -135.0, 120.0
    for side in (-8.5, 8.5):
        p0 = uv_to_xy(esp_u + side, esp_v0, align)
        p1 = uv_to_xy(esp_u + side, esp_v1, align)
        add_oriented_box_o1(bm_curb, p0, p1, 0.0, 0.16, thickness=0.36, outward_offset=0.0)
    created.append(finalize_bmesh(bm_curb, "Plaza_CurbStones", mats["plaza_curb"], col))

    # 6. Green parks strictly aligned to OSM street grid & tree clusters
    bm_grass = bmesh.new()
    # Esplanaden tree boulevard grass median
    _add_uv_box(bm_grass, esp_u, 0.5 * (esp_v0 + esp_v1), 0.035, 16.6, esp_v1 - esp_v0, 0.08, align)
    # Stadshusparken circular lawn
    add_cyl_o1(bm_grass, (sh_x, sh_y, 0.035), 26.5, 26.5, 0.08, segs=36)
    # Vängåvan park circular lawn
    add_cyl_o1(bm_grass, (van_x, van_y, 0.035), 24.5, 24.5, 0.08, segs=36)
    created.append(finalize_bmesh(bm_grass, "Parks_Grass", mats["grass"], col))

    # 7. Granite bollards, stone planters, and park benches around Stora Torget
    bm_stone_furn = bmesh.new()
    bm_soil = bmesh.new()
    bm_wood_iron = bmesh.new()

    # Bollards along east (Esplanaden) and north (Storgatan) edges
    n_bol_v = 11
    for i in range(n_bol_v):
        bv = v_min + 4.0 + i * ((v_max - v_min - 8.0) / (n_bol_v - 1))
        bx, by = uv_to_xy(u_max - 0.65, bv, align)
        add_cyl_o1(bm_stone_furn, (bx, by, 0.44), 0.17, 0.14, 0.88, segs=10)
        add_uv_sphere_o1(bm_stone_furn, (bx, by, 0.90), (0.14, 0.14, 0.09), segs=8, rings=5)

    n_bol_u = 10
    for i in range(n_bol_u):
        bu = u_min + 5.0 + i * ((u_max - u_min - 10.0) / (n_bol_u - 1))
        bx, by = uv_to_xy(bu, v_max - 0.65, align)
        add_cyl_o1(bm_stone_furn, (bx, by, 0.44), 0.17, 0.14, 0.88, segs=10)
        add_uv_sphere_o1(bm_stone_furn, (bx, by, 0.90), (0.14, 0.14, 0.09), segs=8, rings=5)

    # Planters & benches flanking the octagonal statue ring (aligned to grid!)
    if include_legacy_trees_and_planters:
        for i in range(4):
            ang = i * (math.pi * 0.5)
            pu = su + math.cos(ang) * (oct_r + 1.8)
            pv = sv + math.sin(ang) * (oct_r + 1.8)
            px, py = uv_to_xy(pu, pv, align)
            # Octagonal granite planter
            add_cyl_o1(bm_stone_furn, (px, py, 0.36), 0.95, 1.05, 0.72, segs=8)
            add_cyl_o1(bm_soil, (px, py, 0.68), 0.84, 0.84, 0.12, segs=8)

            # Two benches near the inner octagon ring on the diagonal offsets
            bang = ang + math.pi * 0.25
            bu = su + math.cos(bang) * (oct_r - 1.6)
            bv = sv + math.sin(bang) * (oct_r - 1.6)
            _add_uv_box(bm_wood_iron, bu, bv, 0.46, 2.1, 0.54, 0.08, align, local_rot=bang + math.pi * 0.5)
            _add_uv_box(bm_wood_iron, bu, bv, 0.76, 2.1, 0.08, 0.46, align, local_rot=bang + math.pi * 0.5)
            for off in (-0.82, 0.82):
                lu = bu + math.cos(bang + math.pi * 0.5) * off
                lv = bv + math.sin(bang + math.pi * 0.5) * off
                _add_uv_box(bm_stone_furn, lu, lv, 0.22, 0.14, 0.48, 0.44, align, local_rot=bang + math.pi * 0.5)

        created.append(finalize_bmesh(bm_stone_furn, "Plaza_BollardsAndPlanters", mats["plaza_curb"], col))
        created.append(finalize_bmesh(bm_soil, "Plaza_PlanterSoil", mats["soil"], col))
        created.append(finalize_bmesh(bm_wood_iron, "Plaza_Benches", mats["wood_bark"], col))
    else:
        bm_soil.free()
        bm_wood_iron.free()
        created.append(finalize_bmesh(bm_stone_furn, "Plaza_Bollards", mats["plaza_curb"], col))

    # 8. Heritage 5-globe vintage streetlamps rotated to the exact street grid
    bm_poles = bmesh.new()
    bm_globes = bmesh.new()
    lamp_uvs = [
        (u_min + 6.0, v_min + 8.0),
        (u_min + 6.0, cv),
        (u_min + 6.0, v_max - 8.0),
        (cu - 16.0, v_min + 8.0),
        (cu + 16.0, v_min + 8.0),
        (u_max - 6.0, v_min + 8.0),
        (u_max - 6.0, cv),
        (u_max - 6.0, v_max - 8.0),
        (cu + 16.0, v_max - 8.0),
        (cu - 16.0, v_max - 8.0),
        (su - 14.0, sv),
        (su + 14.0, sv),
    ]
    for lu, lv in lamp_uvs:
        lx, ly = uv_to_xy(lu, lv, align)
        add_cyl_o1(bm_poles, (lx, ly, 0.35), 0.24, 0.18, 0.70, segs=10)
        add_cyl_o1(bm_poles, (lx, ly, 2.85), 0.13, 0.085, 4.60, segs=10)
        add_uv_sphere_o1(bm_globes, (lx, ly, 5.42), (0.28, 0.28, 0.28), segs=10, rings=7)
        for i in range(4):
            a = az + i * (math.pi * 0.5)
            ox, oy = math.cos(a) * 0.52, math.sin(a) * 0.52
            add_oriented_box_o1(bm_poles, (lx, ly), (lx + ox, ly + oy), 4.88, 4.96, thickness=0.07)
            add_uv_sphere_o1(bm_globes, (lx + ox, ly + oy, 5.14), (0.22, 0.22, 0.22), segs=8, rings=6)
    created.append(finalize_bmesh(bm_poles, "Plaza_LampPoles", mats["iron_dark"], col))
    created.append(finalize_bmesh(bm_globes, "Plaza_LampGlobes", mats["lamp_glow"], col, smooth=True))

    # 9. All 136 real OSM trees (trunks + multi-lobe organic canopies)
    if include_legacy_trees_and_planters:
        bm_trunks = bmesh.new()
        bm_leaves_a = bmesh.new()
        bm_leaves_b = bmesh.new()
        for idx, tr in enumerate(city.get("trees", [])):
            tx, ty = float(tr["pos"][0]), float(tr["pos"][1])
            # Deterministic natural height/radius variation per tree
            h_scale = 0.86 + ((idx * 37) % 100) / 100.0 * 0.34
            r_scale = 0.88 + ((idx * 53) % 100) / 100.0 * 0.30
            trunk_h = 4.9 * h_scale
            add_cyl_o1(bm_trunks, (tx, ty, 0.45), 0.34 * r_scale, 0.26 * r_scale, 0.9, segs=7)
            add_cyl_o1(bm_trunks, (tx, ty, trunk_h * 0.5), 0.25 * r_scale, 0.14 * r_scale, trunk_h, segs=7)
            bm_leaf = bm_leaves_a if (idx % 3 != 0) else bm_leaves_b
            cz = trunk_h + 1.5 * h_scale
            add_uv_sphere_o1(bm_leaf, (tx, ty, cz), (2.7 * r_scale, 2.5 * r_scale, 2.4 * h_scale), segs=9, rings=6)
            ang = (idx * 1.9) % (2.0 * math.pi)
            add_uv_sphere_o1(
                bm_leaf,
                (tx + math.cos(ang) * 1.15 * r_scale, ty + math.sin(ang) * 1.15 * r_scale, cz - 0.55),
                (1.9 * r_scale, 1.8 * r_scale, 1.7 * h_scale),
                segs=8,
                rings=5,
            )
            add_uv_sphere_o1(
                bm_leaf,
                (tx - math.cos(ang + 0.5) * 1.05 * r_scale, ty - math.sin(ang + 0.5) * 1.05 * r_scale, cz - 0.35),
                (1.8 * r_scale, 1.7 * r_scale, 1.6 * h_scale),
                segs=8,
                rings=5,
            )

        created.append(finalize_bmesh(bm_trunks, "Trees_Trunks", mats["wood_bark"], col))
        created.append(finalize_bmesh(bm_leaves_a, "Trees_CanopiesMain", mats["foliage"], col, smooth=True))
        created.append(finalize_bmesh(bm_leaves_b, "Trees_CanopiesAlt", mats["foliage_alt"], col, smooth=True))

    return created
