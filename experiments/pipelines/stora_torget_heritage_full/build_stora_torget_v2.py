#!/usr/bin/env python3
"""Master assembler & daylight verification renderer for Stora Torget Heritage v2.

Assembles all modular builders into `out/stora_torget_heritage_v2.blend`:
  - `builders/common.py`            — O(1) bmesh helpers & 30 procedural PBR shaders
  - `builders/plaza_and_parks.py`   — exact rotated OSM plaza, octagonal ring, X-bands, parks & 136 trees
  - `builders/facade_hirschska.py`  — photo-verified Hirschska huset (west hero)
  - `builders/facade_north_south.py`— Holmströmska / Granska / Tempohuset / Bernska / Stadshuset / Centralhotellet
  - `builders/facade_east_west.py`  — remaining named landmarks + all unnamed Stenstan buildings
  - `builders/statue_gustav_adolf.py`— 360° Gustav II Adolf statue (auto-loads .glb/.spz if present)

Usage:
  blender --background --python build_stora_torget_v2.py
  blender --background --python build_stora_torget_v2.py -- --skip-render
  blender --background --python build_stora_torget_v2.py -- --engine eevee --only overview_satellite_aligned,hero_hirschska
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from builders.common import build_material_library, uv_to_xy  # noqa: E402
from builders.facade_east_west import build_east_west  # noqa: E402
from builders.facade_hirschska import HANDLED_IDS as HIRSCHSKA_IDS, build_hirschska  # noqa: E402
from builders.facade_north_south import HANDLED_IDS as NS_IDS, build_north_south  # noqa: E402
from builders.plaza_and_parks import build_plaza_and_parks  # noqa: E402
from builders.statue_gustav_adolf import build_statue_gustav_adolf  # noqa: E402

CITY_JSON = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/data/stora_torget_city.json"
)
ALIGN_JSON = ROOT / "gis_alignment.json"
OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(parents=True, exist_ok=True)
BLEND_OUT = OUT_DIR / "stora_torget_heritage_v2.blend"


def get_col(name: str) -> bpy.types.Collection:
    c = bpy.data.collections.get(name)
    if not c:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def setup_world_daylight(scene: bpy.types.Scene) -> None:
    """Clear Swedish summer daylight sky (Nishita) angled across Stora Torget."""
    world = bpy.data.worlds.new("SundsvallDaylight")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.14
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = True
    sky.sun_elevation = math.radians(30.0)
    # Warm morning light raking from SE so east facades of Hirschska & south/east walls catch relief
    sky.sun_rotation = math.radians(128.0)
    sky.air_density = 1.15
    if hasattr(sky, "aerosol_density"):
        sky.aerosol_density = 0.9
    elif hasattr(sky, "dust_density"):
        sky.dust_density = 0.9
    sky.ozone_density = 1.2
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def configure_render(scene: bpy.types.Scene, engine: str, samples: int, res_x: int, res_y: int) -> None:
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.95

    if engine == "eevee":
        scene.render.engine = "BLENDER_EEVEE"
        try:
            scene.eevee.taa_render_samples = max(16, min(samples, 64))
        except Exception:
            pass
    else:
        scene.render.engine = "CYCLES"
        scene.cycles.samples = samples
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.025
        scene.cycles.use_denoising = True
        scene.cycles.max_bounces = 6
        scene.cycles.diffuse_bounces = 3
        scene.cycles.glossy_bounces = 3
        scene.cycles.transmission_bounces = 4
        scene.cycles.transparent_max_bounces = 6
        if engine == "gpu":
            prefs = bpy.context.preferences.addons["cycles"].preferences
            chosen = None
            for backend in ("OPTIX", "CUDA"):
                try:
                    prefs.compute_device_type = backend
                    prefs.get_devices()
                    gpus = [d for d in prefs.devices if d.type in ("OPTIX", "CUDA")]
                    if gpus:
                        for d in prefs.devices:
                            d.use = d.type in ("OPTIX", "CUDA")
                        chosen = backend
                        break
                except Exception:
                    continue
            if chosen:
                scene.cycles.device = "GPU"
                print(f"[render] Using Cycles GPU ({chosen})")
            else:
                scene.cycles.device = "CPU"
                print("[render] No GPU backend found; falling back to Cycles CPU")
        else:
            scene.cycles.device = "CPU"
            print("[render] Using Cycles CPU")


def make_camera(
    name: str,
    location: tuple[float, float, float],
    target: tuple[float, float, float],
    lens: float = 28.0,
    ortho_scale: float | None = None,
    col: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new(name)
    if ortho_scale is not None:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho_scale
    else:
        cam_data.type = "PERSP"
        cam_data.lens = lens
    cam_data.clip_start = 0.2
    cam_data.clip_end = 1500.0
    cam_obj = bpy.data.objects.new(name, cam_data)
    cam_obj.location = Vector(location)
    direction = Vector(target) - Vector(location)
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    (col or bpy.context.scene.collection).objects.link(cam_obj)
    return cam_obj


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--skip-render", action="store_true")
    p.add_argument("--engine", choices=("gpu", "cpu", "eevee"), default="gpu")
    p.add_argument("--samples", type=int, default=48)
    p.add_argument("--res", type=str, default="1600x1000")
    p.add_argument("--only", type=str, default="")
    return p.parse_args(argv)


def main() -> None:
    args = parse_args()
    t0 = time.perf_counter()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    city = json.loads(CITY_JSON.read_text(encoding="utf-8"))
    align = json.loads(ALIGN_JSON.read_text(encoding="utf-8"))

    # Guarantee strictly disjoint hero ID sets
    overlap = HIRSCHSKA_IDS & NS_IDS
    assert not overlap, f"Overlapping HANDLED_IDS between hirschska and north_south: {overlap}"
    hero_ids = set(HIRSCHSKA_IDS) | set(NS_IDS)

    mats = build_material_library()
    col_plaza = get_col("Plaza_And_Parks")
    col_heroes = get_col("Hero_Landmarks")
    col_district = get_col("Stenstan_District")
    col_statue = get_col("Statue_Gustav_II_Adolf")
    col_cams = get_col("Cameras")

    objs_plaza = build_plaza_and_parks(city, align, col_plaza, mats)
    objs_hirsch = build_hirschska(city, align, col_heroes, mats)
    objs_ns = build_north_south(city, align, col_heroes, mats)
    objs_ew = build_east_west(city, align, col_district, mats, exclude_ids=hero_ids)
    objs_statue = build_statue_gustav_adolf(city, align, col_statue, mats)

    all_meshes = [o for o in scene.objects if o.type == "MESH"]
    total_verts = sum(len(o.data.vertices) for o in all_meshes)
    total_faces = sum(len(o.data.polygons) for o in all_meshes)
    dt = time.perf_counter() - t0
    print(
        f"[build] Assembled {len(all_meshes)} mesh objects "
        f"({total_verts:,} verts, {total_faces:,} faces) in {dt:.2f}s"
    )
    print(
        f"[build] plaza={len(objs_plaza)} hirschska={len(objs_hirsch)} "
        f"north_south={len(objs_ns)} east_west={len(objs_ew)} statue={len(objs_statue)}"
    )
    print(f"[build] Grid azimuth: {align['azimuth_deg']:.4f}° (R4={align.get('r4_concentration', 0):.4f})")

    # Build verification cameras in the aligned (u_east, v_north) plaza frame
    cx, cy = align["plaza_center"]
    az = align["azimuth_rad"]
    # Helper relative to plaza center in aligned grid coords
    def rel_uv(du: float, dv: float, z: float) -> tuple[float, float, float]:
        x, y = uv_to_xy(du, dv, align)
        # Note: uv_to_xy is absolute from world origin, so add plaza center offset if desired
        return (x, y, z)

    # Cameras anchored relative to plaza_center using exact rotated basis vectors
    ux, uy = align["u_east"]
    vx, vy = align["v_north"]

    def pc(du: float, dv: float, z: float) -> tuple[float, float, float]:
        return (cx + du * ux + dv * vx, cy + du * uy + dv * vy, z)

    cameras = {
        "overview_satellite_aligned": make_camera(
            "Cam_Overview_Aligned",
            location=(cx + 0.0, cy - 0.5, 340.0),
            target=(cx, cy, 0.0),
            ortho_scale=295.0,
            col=col_cams,
        ),
        "hero_hirschska": make_camera(
            "Cam_Hero_Hirschska",
            location=pc(10.0, 12.0, 5.2),
            target=pc(-43.0, 6.0, 14.5),
            lens=25.0,
            col=col_cams,
        ),
        "hero_holmstromska": make_camera(
            "Cam_Hero_Holmstromska",
            location=pc(6.0, -26.0, 5.0),
            target=pc(6.0, 49.0, 13.5),
            lens=26.0,
            col=col_cams,
        ),
        "hero_stadshuset": make_camera(
            "Cam_Hero_Stadshuset",
            location=pc(8.0, 26.0, 5.0),
            target=pc(8.0, -47.0, 12.0),
            lens=28.0,
            col=col_cams,
        ),
        "brick_arch_closeup": make_camera(
            "Cam_Brick_Arch_Closeup",
            location=pc(-24.0, 10.0, 10.2),
            target=pc(-43.1, 10.0, 10.8),
            lens=46.0,
            col=col_cams,
        ),
    }

    scene.camera = cameras["hero_hirschska"]
    setup_world_daylight(scene)

    res_x, res_y = (int(v) for v in args.res.lower().split("x"))
    configure_render(scene, args.engine, args.samples, res_x, res_y)

    # Save master .blend BEFORE rendering so it's always preserved
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_OUT))
    print(f"[save] Saved {BLEND_OUT} ({BLEND_OUT.stat().st_size / (1024*1024):.2f} MB)")

    if args.skip_render:
        print("[render] Skipped (--skip-render).")
        return

    wanted = [k.strip() for k in args.only.split(",") if k.strip()] if args.only else list(cameras.keys())
    for name in wanted:
        cam = cameras.get(name)
        if not cam:
            print(f"[render] Unknown camera: {name}")
            continue
        scene.camera = cam
        out_path = OUT_DIR / f"{name}.png"
        scene.render.filepath = str(out_path)
        rt0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        print(f"[render] Rendered {out_path.name} in {time.perf_counter() - rt0:.1f}s")


if __name__ == "__main__":
    main()
