#!/usr/bin/env python3
"""Reusable, zero-LLM-token OpenStreetMap -> local-meter city JSON converter.

Takes an Overpass JSON export (`way["building"]`, `way["highway"]`,
`node["natural"="tree"]`, `node["historic"]`, `way["place"="square"]`) and
produces a clean, scale-accurate city JSON centered on (origin_lat, origin_lon)
in meters (Blender convention: +X = East, +Y = North, +Z = Up).

Usage:
    python3 osm_to_city_json.py \
        --osm data/stora_torget_osm.json \
        --out data/stora_torget_city.json \
        --origin-lat 62.3908 --origin-lon 17.3069
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

EARTH_R = 6_378_137.0


def latlon_to_xy(lat: float, lon: float, lat0: float, lon0: float) -> tuple[float, float]:
    """Equirectangular local tangent plane projection in meters (+X East, +Y North)."""
    cos_lat0 = math.cos(math.radians(lat0))
    x = math.radians(lon - lon0) * EARTH_R * cos_lat0
    y = math.radians(lat - lat0) * EARTH_R
    return round(x, 3), round(y, 3)


def parse_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().lower().replace("m", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def infer_height(tags: dict[str, Any]) -> tuple[float, str]:
    """Return (height_m, source) from OSM tags with sensible Nordic Stenstan defaults."""
    h = parse_float(tags.get("height"))
    if h is not None and 2.0 <= h <= 200.0:
        return round(h, 2), "osm:height"
    levels = parse_float(tags.get("building:levels"))
    if levels is not None and 0.5 <= levels <= 60.0:
        # 19th-century Stenstan stone houses have generous ~3.8m storeys + ground plinth
        floor_h = 3.75 if levels >= 3 else 3.4
        return round(levels * floor_h + 1.2, 2), "osm:levels"
    btype = str(tags.get("building", "yes")).lower()
    if btype in ("church", "cathedral"):
        return 22.0, "default:church"
    if btype in ("kiosk", "shed", "hut", "garage"):
        return 3.4, "default:small"
    if btype in ("commercial", "retail", "hotel", "apartments", "civic", "public", "office"):
        return 16.5, "default:stenstan_block"
    return 14.5, "default:urban"


def infer_palette(tags: dict[str, Any]) -> str:
    """Assign a coarse architectural style bucket for consistent Blender material assignment."""
    name = str(tags.get("name", "")).lower()
    colour = str(tags.get("building:colour", "")).lower()
    mat = str(tags.get("building:material", "")).lower()

    if "hirsch" in name:
        return "brick_red_hero"
    if "stadshus" in name:
        return "plaster_cream_hero"
    if "hedberg" in name or "holmström" in name or "bernska" in name:
        return "brick_red"
    if "knaust" in name or "riksbank" in name or "handelsbank" in name:
        return "stone_ochre"
    if "blå" in name:
        return "stone_slate"
    if "red" in colour or "brick" in mat or "terracotta" in colour:
        return "brick_red"
    if "yellow" in colour or "beige" in colour or "ochre" in colour:
        return "stone_ochre"
    if "white" in colour or "cream" in colour or "grey" in colour:
        return "plaster_cream"
    # Deterministic variety by building name/hash so adjacent houses read distinctly
    h = sum(ord(c) for c in (name or str(tags.get("addr:housenumber", "0")))) % 4
    return ("stone_ochre", "brick_red", "plaster_cream", "stone_warm")[h]


def poly_area_and_centroid(pts: list[tuple[float, float]]) -> tuple[float, tuple[float, float]]:
    if len(pts) < 3:
        return 0.0, (0.0, 0.0)
    area2 = 0.0
    cx = cy = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        cross = x1 * y2 - x2 * y1
        area2 += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(area2) < 1e-6:
        mx = sum(p[0] for p in pts) / n
        my = sum(p[1] for p in pts) / n
        return 0.0, (round(mx, 2), round(my, 2))
    return abs(area2) * 0.5, (round(cx / (3.0 * area2), 2), round(cy / (3.0 * area2), 2))


def clean_ring(pts: list[tuple[float, float]]) -> list[list[float]]:
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    out: list[list[float]] = []
    for x, y in pts:
        if not out or math.hypot(x - out[-1][0], y - out[-1][1]) > 0.05:
            out.append([x, y])
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--osm", required=True, help="Input Overpass JSON path")
    ap.add_argument("--out", required=True, help="Output city JSON path")
    ap.add_argument("--origin-lat", type=float, required=True)
    ap.add_argument("--origin-lon", type=float, required=True)
    ap.add_argument("--name", default="sundsvall_stora_torget")
    args = ap.parse_args()

    raw = json.loads(Path(args.osm).read_text(encoding="utf-8"))
    elements = raw.get("elements", [])

    nodes: dict[int, tuple[float, float]] = {}
    ways: dict[int, dict[str, Any]] = {}
    for el in elements:
        if el.get("type") == "node":
            nodes[el["id"]] = latlon_to_xy(el["lat"], el["lon"], args.origin_lat, args.origin_lon)
        elif el.get("type") == "way":
            ways[el["id"]] = el

    buildings: list[dict[str, Any]] = []
    streets: list[dict[str, Any]] = []
    plazas: list[dict[str, Any]] = []
    trees: list[dict[str, Any]] = []
    landmarks: list[dict[str, Any]] = []

    def add_building(b_id: str, ring_pts: list[tuple[float, float]], tags: dict[str, Any]) -> None:
        ring = clean_ring(ring_pts)
        if len(ring) < 3:
            return
        area, centroid = poly_area_and_centroid([(p[0], p[1]) for p in ring])
        if area < 4.0:
            return
        height, hsrc = infer_height(tags)
        buildings.append(
            {
                "id": b_id,
                "name": tags.get("name", ""),
                "type": tags.get("building", "yes"),
                "palette": infer_palette(tags),
                "height": height,
                "height_source": hsrc,
                "levels": parse_float(tags.get("building:levels")),
                "roof_shape": tags.get("roof:shape", "mansard" if height >= 12.0 else "flat"),
                "area": round(area, 1),
                "centroid": list(centroid),
                "footprint": ring,
            }
        )

    for wid, w in ways.items():
        tags = w.get("tags", {})
        nds = [nodes[nid] for nid in w.get("nodes", []) if nid in nodes]
        if len(nds) < 2:
            continue
        if "building" in tags:
            add_building(f"way/{wid}", nds, tags)
        elif tags.get("place") == "square" or (tags.get("highway") == "pedestrian" and tags.get("area") == "yes"):
            ring = clean_ring(nds)
            if len(ring) >= 3:
                area, centroid = poly_area_and_centroid([(p[0], p[1]) for p in ring])
                plazas.append(
                    {
                        "id": f"way/{wid}",
                        "name": tags.get("name", ""),
                        "area": round(area, 1),
                        "centroid": list(centroid),
                        "polygon": ring,
                    }
                )
        elif "highway" in tags:
            hw = tags["highway"]
            width = {
                "primary": 11.0,
                "secondary": 9.5,
                "tertiary": 8.0,
                "residential": 7.0,
                "unclassified": 6.5,
                "service": 4.2,
                "pedestrian": 5.5,
                "footway": 2.4,
                "cycleway": 2.4,
                "steps": 2.6,
            }.get(hw, 5.0)
            streets.append(
                {
                    "id": f"way/{wid}",
                    "name": tags.get("name", ""),
                    "highway": hw,
                    "width": width,
                    "points": [[p[0], p[1]] for p in nds],
                }
            )

    # Multipolygon building relations (outer rings only for clean baseline extrusion)
    for el in elements:
        if el.get("type") == "relation" and "building" in el.get("tags", {}):
            tags = el.get("tags", {})
            outer_ways = [m["ref"] for m in el.get("members", []) if m.get("type") == "way" and m.get("role") == "outer"]
            for ow in outer_ways:
                if ow in ways:
                    nds = [nodes[nid] for nid in ways[ow].get("nodes", []) if nid in nodes]
                    if len(nds) >= 3:
                        add_building(f"rel/{el['id']}/w{ow}", nds, tags)

    for el in elements:
        if el.get("type") != "node":
            continue
        tags = el.get("tags", {})
        xy = nodes[el["id"]]
        if tags.get("natural") == "tree":
            trees.append({"id": f"node/{el['id']}", "pos": [xy[0], xy[1]]})
        elif "historic" in tags:
            landmarks.append(
                {
                    "id": f"node/{el['id']}",
                    "kind": tags.get("historic"),
                    "memorial": tags.get("memorial", ""),
                    "name": tags.get("name", ""),
                    "pos": [xy[0], xy[1]],
                }
            )

    city = {
        "name": args.name,
        "origin": {"lat": args.origin_lat, "lon": args.origin_lon},
        "stats": {
            "buildings": len(buildings),
            "streets": len(streets),
            "plazas": len(plazas),
            "trees": len(trees),
            "landmarks": len(landmarks),
        },
        "buildings": buildings,
        "plazas": plazas,
        "streets": streets,
        "trees": trees,
        "landmarks": landmarks,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(city, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[osm_to_city_json] Wrote {out_path}")
    print(f"  Stats: {city['stats']}")
    for b in sorted(buildings, key=lambda x: -x["area"]):
        if b["name"] in ("Hirschska huset", "Stadshuset", "Holmströmska huset", "Hedbergska huset", "Bernska huset", "Rahmska huset", "Centralhotellet"):
            print(f"  Hero: {b['name']:22s} center={b['centroid']} h={b['height']}m ({b['height_source']}) area={b['area']}m2")
    for lm in landmarks:
        print(f"  Landmark: {lm['name']} ({lm['memorial'] or lm['kind']}) pos={lm['pos']}")


if __name__ == "__main__":
    main()
