#!/usr/bin/env python3
"""Compute exact real-world GIS street-grid alignment for Sundsvall Stora Torget.

Reads:
  - stora_torget_osm.json  (raw Overpass OSM dump)
  - stora_torget_city.json (projected local meter coordinates)

Outputs:
  - gis_alignment.json containing:
      azimuth_rad, azimuth_deg (CCW rotation of east-west grid axis from world +X)
      u_east, v_north          (2D unit vectors in local meter coords)
      plaza_center             (exact centroid of Stora torget in local meters)
      plaza_half_size          (exact [half_u, half_v] along u_east and v_north)
      plaza_polygon_osm        (4 corners of the exact plaza boundary in local meters)
      street_bearings          (per-street computed angles, lengths, residuals, counts)
      named_buildings          (map of named OSM buildings with id, name, centroid, height,
                                levels, roof_shape, footprint, area)
      statue_pos               (exact OSM coordinates of Gustav II Adolf statue)
"""

from __future__ import annotations

import json
import math
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
GIS_DATA = BASE_DIR.parent / "stora_torget_gis" / "data"
OSM_JSON = GIS_DATA / "stora_torget_osm.json"
CITY_JSON = GIS_DATA / "stora_torget_city.json"
OUT_JSON = BASE_DIR / "gis_alignment.json"

TARGET_STREETS = [
    "Stora torget",
    "Torggatan",
    "Storgatan",
    "Kyrkogatan",
    "Esplanaden",
]

EARTH_RADIUS_M = 6378137.0


def ll_to_xy(lat: float, lon: float, lat0: float, lon0: float) -> tuple[float, float]:
    """Equirectangular local tangent-plane projection matching stora_torget_city.json."""
    cos_lat = math.cos(math.radians(lat0))
    x = math.radians(lon - lon0) * EARTH_RADIUS_M * cos_lat
    y = math.radians(lat - lat0) * EARTH_RADIUS_M
    return x, y


def wrap_angle_deg(angle_deg: float, half_period: float = 90.0) -> float:
    """Wrap angle into (-half_period/2, half_period/2]."""
    p = half_period
    a = (angle_deg + p * 0.5) % p - p * 0.5
    return a


def circular_mean_mod90(segments: list[tuple[float, float]]) -> tuple[float, float]:
    """Length-weighted 4-fold circular mean of segment angles (radians).

    Maps every street segment (whether E-W or N-S) onto the same orthogonal
    grid rotation angle theta in (-pi/4, pi/4].
    Returns (mean_rad, resultant_length_R).
    """
    if not segments:
        return 0.0, 0.0
    sw = 0.0
    sc = 0.0
    ss = 0.0
    for theta, length in segments:
        if length <= 0.0:
            continue
        sw += length
        sc += length * math.cos(4.0 * theta)
        ss += length * math.sin(4.0 * theta)
    if sw <= 0.0:
        return 0.0, 0.0
    mean_rad = math.atan2(ss, sc) / 4.0
    r = math.hypot(sc, ss) / sw
    return mean_rad, r


def circular_mean_mod180(segments: list[tuple[float, float]]) -> tuple[float, float]:
    """Length-weighted 2-fold circular mean of undirected line angles (radians).

    Returns (mean_rad in (-pi/2, pi/2], resultant_length_R).
    """
    if not segments:
        return 0.0, 0.0
    sw = 0.0
    sc = 0.0
    ss = 0.0
    for theta, length in segments:
        if length <= 0.0:
            continue
        sw += length
        sc += length * math.cos(2.0 * theta)
        ss += length * math.sin(2.0 * theta)
    if sw <= 0.0:
        return 0.0, 0.0
    mean_rad = math.atan2(ss, sc) / 2.0
    r = math.hypot(sc, ss) / sw
    return mean_rad, r


def dot2(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1]


def main() -> None:
    with OSM_JSON.open("r", encoding="utf-8") as f:
        osm = json.load(f)
    with CITY_JSON.open("r", encoding="utf-8") as f:
        city = json.load(f)

    lat0 = float(city["origin"]["lat"])
    lon0 = float(city["origin"]["lon"])

    nodes: dict[int, tuple[float, float]] = {}
    for el in osm.get("elements", []):
        if el.get("type") == "node":
            nodes[el["id"]] = (float(el["lat"]), float(el["lon"]))

    # Collect straight segment vectors from raw OSM ways for each target street
    street_segments: dict[str, list[tuple[float, float]]] = {s: [] for s in TARGET_STREETS}
    street_way_counts: dict[str, int] = {s: 0 for s in TARGET_STREETS}
    lookup = {s.lower(): s for s in TARGET_STREETS}

    for el in osm.get("elements", []):
        if el.get("type") != "way":
            continue
        tags = el.get("tags", {})
        raw_name = (tags.get("name") or "").strip()
        key = lookup.get(raw_name.lower())
        if not key:
            continue
        nids = el.get("nodes", [])
        if len(nids) < 2:
            continue
        street_way_counts[key] += 1
        pts = [ll_to_xy(*nodes[nid], lat0, lon0) for nid in nids if nid in nodes]
        for i in range(len(pts) - 1):
            dx = pts[i + 1][0] - pts[i][0]
            dy = pts[i + 1][1] - pts[i][1]
            seg_len = math.hypot(dx, dy)
            if seg_len < 1.0:
                continue
            ang = math.atan2(dy, dx)
            street_segments[key].append((ang, seg_len))

    all_segments: list[tuple[float, float]] = []
    for s in TARGET_STREETS:
        all_segments.extend(street_segments[s])

    azimuth_rad, overall_r = circular_mean_mod90(all_segments)
    azimuth_deg = math.degrees(azimuth_rad)

    u_east = (math.cos(azimuth_rad), math.sin(azimuth_rad))
    v_north = (-math.sin(azimuth_rad), math.cos(azimuth_rad))

    print("=" * 72)
    print("SUNDSVALL STORA TORGET — EXACT OSM STREET-GRID ALIGNMENT")
    print("=" * 72)
    print(f"Origin: lat={lat0}, lon={lon0}")
    print(f"Computed grid azimuth (u_east from world +X, CCW): {azimuth_deg:+.4f} deg ({azimuth_rad:+.6f} rad)")
    print(f"4-fold circular concentration R: {overall_r:.6f}")
    print(f"u_east  = ({u_east[0]:+.6f}, {u_east[1]:+.6f})")
    print(f"v_north = ({v_north[0]:+.6f}, {v_north[1]:+.6f})")
    print("-" * 72)
    print(f"{'Street':<16} {'Ways':>4} {'Segs':>5} {'Len(m)':>8} {'Axis180°':>10} {'Mod90°':>9} {'Residual°':>10} {'R2':>7}")
    print("-" * 72)

    street_bearings: dict[str, dict] = {}
    for s in TARGET_STREETS:
        segs = street_segments[s]
        tot_len = sum(l for _, l in segs)
        if segs:
            ang180_rad, r2 = circular_mean_mod180(segs)
            ang180_deg = math.degrees(ang180_rad)
            ang90_rad, r4 = circular_mean_mod90(segs)
            ang90_deg = math.degrees(ang90_rad)
            resid_deg = wrap_angle_deg(ang90_deg - azimuth_deg, 90.0)
            axis_label = "E-W" if abs(ang180_deg) < 45.0 else "N-S"
        else:
            ang180_deg = None
            ang90_deg = None
            resid_deg = None
            r2 = None
            r4 = None
            axis_label = "NONE"

        street_bearings[s] = {
            "way_count": street_way_counts[s],
            "segment_count": len(segs),
            "total_length_m": round(tot_len, 2),
            "axis": axis_label,
            "bearing_mod180_deg": round(ang180_deg, 4) if ang180_deg is not None else None,
            "grid_mod90_deg": round(ang90_deg, 4) if ang90_deg is not None else None,
            "orthogonal_residual_deg": round(resid_deg, 4) if resid_deg is not None else None,
            "concentration_r2": round(r2, 6) if r2 is not None else None,
            "concentration_r4": round(r4, 6) if r4 is not None else None,
        }
        if segs:
            print(
                f"{s:<16} {street_way_counts[s]:>4} {len(segs):>5} {tot_len:>8.1f} "
                f"{ang180_deg:>+9.3f}° {ang90_deg:>+8.3f}° {resid_deg:>+9.3f}° {r2:>7.4f}"
            )
        else:
            print(f"{s:<16} {street_way_counts[s]:>4} {0:>5} {0.0:>8.1f} {'(no OSM way)':>38}")
    print("-" * 72)

    # Exact Gustav II Adolf statue position from OSM
    statue_pos = None
    for lm in city.get("landmarks", []):
        if lm.get("memorial") == "statue" or "gustav" in (lm.get("name") or "").lower():
            statue_pos = [round(float(lm["pos"][0]), 3), round(float(lm["pos"][1]), 3)]
            break

    # Named buildings map
    named_buildings: dict[str, dict] = {}
    for b in city.get("buildings", []):
        name = (b.get("name") or "").strip()
        if not name:
            continue
        entry = {
            "id": b["id"],
            "name": name,
            "centroid": b["centroid"],
            "height": b.get("height"),
            "levels": b.get("levels"),
            "roof_shape": b.get("roof_shape"),
            "area": b.get("area"),
            "palette": b.get("palette"),
            "footprint": b.get("footprint", []),
        }
        # Preserve duplicates by appending id suffix if name already present
        key = name
        if key in named_buildings:
            key = f"{name} ({b['id']})"
        named_buildings[key] = entry

    # Exact Stora torget plaza bounds derived from surrounding OSM building facades
    # (in the rotated (u_east, v_north) basis, centered around the statue).
    ref_xy = tuple(statue_pos) if statue_pos else (0.0, 0.0)
    ref_u = dot2(ref_xy, u_east)
    ref_v = dot2(ref_xy, v_north)

    def bldg_uv_bounds(b: dict) -> tuple[float, float, float, float]:
        us = [dot2((p[0], p[1]), u_east) for p in b["footprint"]]
        vs = [dot2((p[0], p[1]), v_north) for p in b["footprint"]]
        return min(us), max(us), min(vs), max(vs)

    # Check if an explicit Stora torget plaza polygon exists in city['plazas']
    explicit_plaza = None
    for pl in city.get("plazas", []):
        if (pl.get("name") or "").strip().lower() == "stora torget":
            explicit_plaza = pl
            break

    if explicit_plaza:
        poly = [[round(float(p[0]), 3), round(float(p[1]), 3)] for p in explicit_plaza["polygon"]]
        us = [dot2((p[0], p[1]), u_east) for p in poly]
        vs = [dot2((p[0], p[1]), v_north) for p in poly]
        u_min, u_max, v_min, v_max = min(us), max(us), min(vs), max(vs)
        plaza_source = f"osm:{explicit_plaza['id']}"
    else:
        # Derive exact bounding edges from neighboring OSM buildings around the statue
        # Find nearest building edge along -u (west: Hirschska), +v (north: Holmströmska/Granska),
        # -v (south: Stadshuset), and Esplanaden west curb along +u (east).
        u_west_candidates = []
        v_south_candidates = []
        v_north_candidates = []
        u_east_candidates = []

        for b in city.get("buildings", []):
            fp = b.get("footprint", [])
            if len(fp) < 3 or float(b.get("area") or 0.0) < 50.0:
                continue
            bu0, bu1, bv0, bv1 = bldg_uv_bounds(b)
            # Only consider buildings overlapping the plaza corridor
            if bv1 > ref_v - 25.0 and bv0 < ref_v + 25.0:
                if bu1 < ref_u - 5.0 and bu1 > ref_u - 60.0:
                    u_west_candidates.append((bu1, b.get("name") or b["id"]))
                if bu0 > ref_u + 15.0 and bu0 < ref_u + 100.0:
                    u_east_candidates.append((bu0, b.get("name") or b["id"]))
            if bu1 > ref_u - 28.0 and bu0 < ref_u + 28.0:
                if bv1 < ref_v - 5.0 and bv1 > ref_v - 60.0:
                    v_south_candidates.append((bv1, b.get("name") or b["id"]))
                if bv0 > ref_v + 5.0 and bv0 < ref_v + 80.0:
                    v_north_candidates.append((bv0, b.get("name") or b["id"]))

        # Also check Esplanaden road centerline for east edge of plaza
        esplanaden_u = []
        for s in city.get("streets", []):
            if (s.get("name") or "").strip().lower() == "esplanaden":
                for p in s.get("points", []):
                    pu = dot2((p[0], p[1]), u_east)
                    pv = dot2((p[0], p[1]), v_north)
                    if abs(pv - ref_v) < 40.0 and pu > ref_u:
                        esplanaden_u.append(pu)

        # Curb setback from building facade into the granite square
        raw_u_west = max(u_west_candidates)[0] if u_west_candidates else ref_u - 35.0
        raw_v_south = max(v_south_candidates)[0] if v_south_candidates else ref_v - 38.0
        raw_v_north = min(v_north_candidates)[0] if v_north_candidates else ref_v + 42.0
        # East side of Stora torget runs up to the Esplanaden kerb
        if esplanaden_u:
            raw_u_east = min(esplanaden_u) - 8.0
        elif u_east_candidates:
            raw_u_east = min(u_east_candidates)[0]
        else:
            raw_u_east = ref_u + 35.0

        # Apply clean sidewalk clearance so granite plaza aligns tightly with real facades
        # without penetrating building walls (Kyrkogatan runs along north of Stadshuset,
        # Storgatan pedestrian strip runs along south of Holmströmska/Granska)
        u_min = raw_u_west + 4.5
        u_max = raw_u_east - 2.0
        v_min = raw_v_south + 9.0
        v_max = raw_v_north - 10.0

        def uv_to_xy(u: float, v: float) -> list[float]:
            return [
                round(u * u_east[0] + v * v_north[0], 3),
                round(u * u_east[1] + v * v_north[1], 3),
            ]

        poly = [
            uv_to_xy(u_min, v_min),
            uv_to_xy(u_max, v_min),
            uv_to_xy(u_max, v_max),
            uv_to_xy(u_min, v_max),
        ]
        plaza_source = "derived_from_osm_buildings_and_esplanaden"
        print("Plaza boundary anchors (raw UV):")
        print(f"  West  u={raw_u_west:.2f}  <- {max(u_west_candidates)[1] if u_west_candidates else 'fallback'}")
        print(f"  East  u={raw_u_east:.2f}  <- {'Esplanaden' if esplanaden_u else 'building'}")
        print(f"  South v={raw_v_south:.2f}  <- {max(v_south_candidates)[1] if v_south_candidates else 'fallback'}")
        print(f"  North v={raw_v_north:.2f}  <- {min(v_north_candidates)[1] if v_north_candidates else 'fallback'}")

    cu = 0.5 * (u_min + u_max)
    cv = 0.5 * (v_min + v_max)
    plaza_center = [
        round(cu * u_east[0] + cv * v_north[0], 3),
        round(cu * u_east[1] + cv * v_north[1], 3),
    ]
    plaza_half_size = [
        round(0.5 * (u_max - u_min), 3),
        round(0.5 * (v_max - v_min), 3),
    ]

    if statue_pos is None:
        statue_pos = list(plaza_center)

    out = {
        "origin": {"lat": lat0, "lon": lon0},
        "azimuth_rad": round(azimuth_rad, 6),
        "azimuth_deg": round(azimuth_deg, 4),
        "concentration_r4": round(overall_r, 6),
        "u_east": [round(u_east[0], 6), round(u_east[1], 6)],
        "v_north": [round(v_north[0], 6), round(v_north[1], 6)],
        "plaza_source": plaza_source,
        "plaza_center": plaza_center,
        "plaza_half_size": plaza_half_size,
        "plaza_uv_bounds": {
            "u_min": round(u_min, 3),
            "u_max": round(u_max, 3),
            "v_min": round(v_min, 3),
            "v_max": round(v_max, 3),
        },
        "plaza_polygon_osm": poly,
        "statue_pos": statue_pos,
        "street_bearings": street_bearings,
        "named_buildings": named_buildings,
    }

    with OUT_JSON.open("w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    print(f"Plaza center:    ({plaza_center[0]:.3f}, {plaza_center[1]:.3f}) m")
    print(f"Plaza half-size: ({plaza_half_size[0]:.3f} x {plaza_half_size[1]:.3f}) m  "
          f"(full {plaza_half_size[0]*2:.1f} x {plaza_half_size[1]*2:.1f} m)")
    print(f"Statue pos:      ({statue_pos[0]:.3f}, {statue_pos[1]:.3f}) m")
    print(f"Named buildings: {len(named_buildings)}")
    print(f"Wrote: {OUT_JSON}")


if __name__ == "__main__":
    main()
