#!/usr/bin/env python3
"""Master assembler & storm/daylight renderer for Stora Torget Heritage v3.

Integrates all v3 modules cleanly on top of v2:
  - `builders/common.py`            — O(1) bmesh helpers, metric UVMap, wet puddle shaders
  - `builders/window_materials.py`  — realistic reflective glass + selective 2700K-3200K rooms + clear shop glass
  - `builders/plaza_and_parks.py`   — exact -13.4623 deg grid plaza, octagonal ring, X-bands, bollards, 5-globe lamps
  - `builders/foliage_and_props.py` — 4 instanced branching tree archetypes (136 OSM pos), floral planters, benches
  - `builders/storefronts_3d.py`    — 52 shallow 3D projecting heritage shop vitrines with warm 2700K interiors
  - `builders/facade_hirschska.py`  — photo-verified Hirschska huset (west hero)
  - `builders/facade_north_south.py`— Holmströmska / Granska / Tempohuset / Bernska / Stadshuset / Centralhotellet
  - `builders/facade_east_west.py`  — remaining named landmarks + all unnamed Stenstan buildings
  - `builders/statue_gustav_adolf.py`— 360 deg Gustav II Adolf statue
  - `builders/storm_atmosphere.py`  — moody storm sky, 12 practical lamps, 3 lightning flashes + bolts, falling rain

Usage:
  # Build .blend + render 4 verification stills in storm mode (Cycles GPU OPTIX):
  blender --background --python build_stora_torget_v3.py -- --mood storm --render-stills

  # Build .blend only:
  blender --background --python build_stora_torget_v3.py -- --mood storm --skip-render

  # Render 10-second 1920x1080 30fps rotating pan frames (to out/storm_pan_frames/):
  blender --background out/stora_torget_heritage_v3.blend --python build_stora_torget_v3.py -- --render-video-only --samples 48 --res 1920x1080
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

from builders.common import build_material_library  # noqa: E402
from builders.facade_east_west import build_east_west  # noqa: E402
from builders.facade_hirschska import HANDLED_IDS as HIRSCHSKA_IDS, build_hirschska  # noqa: E402
from builders.facade_north_south import HANDLED_IDS as NS_IDS, build_north_south  # noqa: E402
from builders.foliage_and_props import build_foliage_and_props  # noqa: E402
from builders.plaza_and_parks import build_plaza_and_parks  # noqa: E402
from builders.statue_gustav_adolf import build_statue_gustav_adolf  # noqa: E402
from builders.storefronts_3d import build_storefronts_3d  # noqa: E402
from builders.storm_atmosphere import build_storm_atmosphere, setup_world_daylight  # noqa: E402
from builders.window_materials import upgrade_window_materials  # noqa: E402

CITY_JSON = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/data/stora_torget_city.json"
)
ALIGN_JSON = ROOT / "gis_alignment.json"
OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(parents=True, exist_ok=True)
BLEND_OUT = OUT_DIR / "stora_torget_heritage_v3.blend"
FRAMES_DIR = OUT_DIR / "storm_pan_frames"


def get_col(name: str) -> bpy.types.Collection:
    c = bpy.data.collections.get(name)
    if not c:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def configure_render(
    scene: bpy.types.Scene,
    engine: str,
    samples: int,
    res_x: int,
    res_y: int,
    exposure: float,
    motion_blur: bool = False,
) -> None:
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = exposure

    if motion_blur:
        scene.render.use_motion_blur = True
        scene.render.motion_blur_shutter = 0.45
    else:
        scene.render.use_motion_blur = False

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
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
            scene.cycles.denoising_prefilter = "ACCURATE"
            if hasattr(scene.cycles, "denoising_use_gpu"):
                scene.cycles.denoising_use_gpu = True
        except Exception:
            pass
        # Keep BVH/textures/shaders resident on GPU between animation frames
        scene.render.use_persistent_data = True
        # Minimal CPU PNG compression stall between GPU frames
        scene.render.image_settings.compression = 10
        # Fixed seed for zero-boil temporal stability
        scene.cycles.seed = 42
        scene.cycles.use_animated_seed = False
        scene.cycles.max_bounces = 6
        scene.cycles.diffuse_bounces = 3
        scene.cycles.glossy_bounces = 3
        scene.cycles.transmission_bounces = 4
        scene.cycles.transparent_max_bounces = 8
        scene.cycles.sample_clamp_indirect = 8.0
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
    col: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new(name)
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


def make_orbit_camera(
    name: str,
    center: tuple[float, float],
    radius: float,
    cam_z: float,
    target_z: float,
    total_frames: int,
    start_angle_rad: float,
    sweep_rad: float,
    lens: float = 24.0,
    col: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    """Create a smooth rotating pan camera orbiting around Stora Torget / Gustav II Adolf."""
    cam_data = bpy.data.cameras.new(name)
    cam_data.type = "PERSP"
    cam_data.lens = lens
    cam_data.clip_start = 0.2
    cam_data.clip_end = 1500.0
    cam_obj = bpy.data.objects.new(name, cam_data)
    (col or bpy.context.scene.collection).objects.link(cam_obj)

    cx, cy = center
    # Create target empty so Track To constraint keeps camera rotation silky smooth
    tgt = bpy.data.objects.new(f"{name}_Target", None)
    tgt.empty_display_type = "PLAIN_AXES"
    tgt.location = Vector((cx, cy, target_z))
    (col or bpy.context.scene.collection).objects.link(tgt)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = tgt
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # Keyframe orbital motion smoothly across frames 1..total_frames (every 5 frames, linear)
    step = 5
    frames = list(range(1, total_frames + 1, step))
    if frames[-1] != total_frames:
        frames.append(total_frames)

    for f in frames:
        t = (f - 1) / max(1, total_frames - 1)
        ang = start_angle_rad + sweep_rad * t
        # Gentle breathing in radius/height for cinematic parallax across all 4 facades
        r_mod = radius + 2.2 * math.sin(2.0 * math.pi * t)
        z_mod = cam_z + 0.85 * math.sin(2.0 * math.pi * t + 0.7)
        cam_obj.location = Vector((cx + math.cos(ang) * r_mod, cy + math.sin(ang) * r_mod, z_mod))
        cam_obj.keyframe_insert(data_path="location", frame=f)

    # Set linear interpolation for constant smooth angular velocity
    if cam_obj.animation_data and cam_obj.animation_data.action:
        act = cam_obj.animation_data.action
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

    return cam_obj


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--mood", choices=("daylight", "storm"), default="storm")
    p.add_argument("--skip-render", action="store_true")
    p.add_argument("--render-stills", action="store_true")
    p.add_argument("--render-video-only", action="store_true")
    p.add_argument("--engine", choices=("gpu", "cpu", "eevee"), default="gpu")
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--res", type=str, default="1600x1000")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--duration", type=float, default=10.0)
    p.add_argument("--frame-start", type=int, default=1)
    p.add_argument("--frame-end", type=int, default=0)
    p.add_argument("--only", type=str, default="")
    p.add_argument("--exposure", type=float, default=0.0)
    return p.parse_args(argv)


def render_video_from_current_blend(args: argparse.Namespace) -> None:
    scene = bpy.context.scene
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    res_x, res_y = (int(v) for v in args.res.lower().split("x"))
    exp = args.exposure if args.exposure != 0.0 else -0.35
    configure_render(scene, args.engine, args.samples, res_x, res_y, exposure=exp, motion_blur=True)

    cam_orbit = bpy.data.objects.get("Cam_Storm_Orbit")
    if cam_orbit is None:
        raise RuntimeError("Cam_Storm_Orbit not found in .blend!")
    scene.camera = cam_orbit

    f_start = args.frame_start
    f_end = args.frame_end if args.frame_end > 0 else scene.frame_end
    scene.frame_start = f_start
    scene.frame_end = f_end
    scene.render.filepath = str(FRAMES_DIR / "frame_")
    scene.render.use_file_extension = True
    scene.render.image_settings.file_format = "PNG"

    print(f"[video] Rendering frames {f_start}..{f_end} at {res_x}x{res_y}, {args.samples} samples ({args.engine})...")
    t0 = time.perf_counter()
    bpy.ops.render.render(animation=True)
    print(f"[video] Completed {f_end - f_start + 1} frames in {time.perf_counter() - t0:.1f}s")


def main() -> None:
    args = parse_args()
    if args.render_video_only:
        render_video_from_current_blend(args)
        return

    t0 = time.perf_counter()
    storm_mode = args.mood == "storm"

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = args.fps
    total_frames = int(round(args.fps * args.duration))
    scene.frame_start = 1
    scene.frame_end = total_frames

    city = json.loads(CITY_JSON.read_text(encoding="utf-8"))
    align = json.loads(ALIGN_JSON.read_text(encoding="utf-8"))

    # Guarantee strictly disjoint hero ID sets
    overlap = HIRSCHSKA_IDS & NS_IDS
    assert not overlap, f"Overlapping HANDLED_IDS between hirschska and north_south: {overlap}"
    hero_ids = set(HIRSCHSKA_IDS) | set(NS_IDS)

    # 1. Material library + upgraded window materials
    mats = build_material_library(storm_mode=storm_mode)
    mats = upgrade_window_materials(mats, storm_mode=storm_mode)

    col_plaza = get_col("Plaza_And_Parks")
    col_foliage = get_col("Foliage_And_Props")
    col_shops = get_col("Storefronts_3D")
    col_heroes = get_col("Hero_Landmarks")
    col_district = get_col("Stenstan_District")
    col_statue = get_col("Statue_Gustav_II_Adolf")
    col_storm = get_col("Storm_Atmosphere")
    col_cams = get_col("Cameras")

    # 2. Build all geometry modules cleanly with zero legacy overlap
    objs_plaza = build_plaza_and_parks(
        city, align, col_plaza, mats, storm_mode=storm_mode, include_legacy_trees_and_planters=False
    )
    objs_foliage = build_foliage_and_props(city, align, col_foliage, mats, storm_mode=storm_mode)
    objs_shops = build_storefronts_3d(city, align, col_shops, mats, storm_mode=storm_mode)
    objs_hirsch = build_hirschska(city, align, col_heroes, mats)
    objs_ns = build_north_south(city, align, col_heroes, mats)
    objs_ew = build_east_west(city, align, col_district, mats, exclude_ids=hero_ids)
    objs_statue = build_statue_gustav_adolf(city, align, col_statue, mats)

    # 3. Atmosphere (storm vs daylight)
    storm_meta: dict = {"peak_flash_frame": 1, "flash_frames": []}
    if storm_mode:
        storm_meta = build_storm_atmosphere(
            scene, align, col_storm, mats, fps=args.fps, duration_s=args.duration
        )
        default_exposure = -0.35
    else:
        setup_world_daylight(scene)
        default_exposure = -0.95

    all_meshes = [o for o in scene.objects if o.type == "MESH"]
    total_verts = sum(len(o.data.vertices) for o in all_meshes)
    total_faces = sum(len(o.data.polygons) for o in all_meshes)
    dt = time.perf_counter() - t0
    print(
        f"[build] v3 ({args.mood}) assembled {len(all_meshes)} mesh objects "
        f"({total_verts:,} verts, {total_faces:,} faces) in {dt:.2f}s"
    )
    print(
        f"[build] plaza={len(objs_plaza)} foliage={len(objs_foliage)} shops={len(objs_shops)} "
        f"hirschska={len(objs_hirsch)} ns={len(objs_ns)} ew={len(objs_ew)} statue={len(objs_statue)}"
    )

    # 4. Anchor verification cameras & orbital pan camera in exact plaza frame
    cx, cy = float(align["plaza_center"][0]), float(align["plaza_center"][1])
    sx, sy = float(align["statue_pos"][0]), float(align["statue_pos"][1])
    ux, uy = float(align["u_east"][0]), float(align["u_east"][1])
    vx, vy = float(align["v_north"][0]), float(align["v_north"][1])

    def pc(du: float, dv: float, z: float) -> tuple[float, float, float]:
        return (cx + du * ux + dv * vx, cy + du * uy + dv * vy, z)

    def st(du: float, dv: float, z: float) -> tuple[float, float, float]:
        return (sx + du * ux + dv * vx, sy + du * uy + dv * vy, z)

    # Hero bay coordinates from storefronts_3d custom props
    shops_obj = bpy.data.objects.get("Storefronts_3D_Interiors")
    if shops_obj is not None and "hero_bay_pos" in shops_obj:
        hbp = list(shops_obj["hero_bay_pos"])
        hbn = list(shops_obj["hero_bay_normal"])
        shop_cam_loc = (hbp[0] + hbn[0] * 6.0 + (-hbn[1]) * 1.6, hbp[1] + hbn[1] * 6.0 + hbn[0] * 1.6, 1.85)
        shop_cam_tgt = (hbp[0], hbp[1], 1.65)
    else:
        shop_cam_loc = (-38.8, -8.5, 1.85)
        shop_cam_tgt = (-45.0, -6.7, 1.65)

    # Verification cameras
    cameras = {
        "v3_ground_stones_closeup": (
            make_camera(
                "Cam_V3_GroundStones",
                location=st(14.5, -15.5, 2.35),
                target=st(3.0, -4.5, 0.05),
                lens=34.0,
                col=col_cams,
            ),
            storm_meta.get("peak_flash_frame", 1) if storm_mode else 1,
        ),
        "v3_trees_planters_closeup": (
            make_camera(
                "Cam_V3_TreesPlanters",
                location=st(18.5, -11.5, 2.15),
                target=st(12.2, 0.5, 2.2),
                lens=30.0,
                col=col_cams,
            ),
            storm_meta.get("peak_flash_frame", 1) if storm_mode else 1,
        ),
        "v3_storefront_closeup": (
            make_camera(
                "Cam_V3_Storefront",
                location=shop_cam_loc,
                target=shop_cam_tgt,
                lens=32.0,
                col=col_cams,
            ),
            max(1, storm_meta.get("peak_flash_frame", 1) - 18) if storm_mode else 1,
        ),
        "v3_storm_flash_frame": (
            make_camera(
                "Cam_V3_StormFlash",
                location=pc(18.0, 17.0, 5.8),
                target=pc(-20.0, -14.0, 8.2),
                lens=22.0,
                col=col_cams,
            ),
            storm_meta.get("peak_flash_frame", 150) if storm_mode else 1,
        ),
    }

    # 10-second smooth 360-degree rotating pan orbiting around Gustav II Adolf / Stora Torget
    cam_orbit = make_orbit_camera(
        "Cam_Storm_Orbit",
        center=(cx - 2.0, cy + 0.5),
        radius=31.5,
        cam_z=6.4,
        target_z=7.4,
        total_frames=total_frames,
        start_angle_rad=math.radians(38.0),
        sweep_rad=math.radians(360.0),
        lens=22.0,
        col=col_cams,
    )
    scene.camera = cam_orbit

    exp = args.exposure if args.exposure != 0.0 else default_exposure
    res_x, res_y = (int(v) for v in args.res.lower().split("x"))
    configure_render(scene, args.engine, args.samples, res_x, res_y, exposure=exp, motion_blur=False)

    # Set playhead to peak flash frame when saving so opening the .blend shows the hero storm beat
    scene.frame_set(storm_meta.get("peak_flash_frame", 1))
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_OUT))
    print(f"[save] Saved {BLEND_OUT} ({BLEND_OUT.stat().st_size / (1024*1024):.2f} MB)")

    if args.skip_render and not args.render_stills:
        print("[render] Skipped (--skip-render).")
        return

    wanted = [k.strip() for k in args.only.split(",") if k.strip()] if args.only else list(cameras.keys())
    for name in wanted:
        entry = cameras.get(name)
        if not entry:
            print(f"[render] Unknown camera: {name}")
            continue
        cam, frame_num = entry
        scene.camera = cam
        scene.frame_set(frame_num)
        out_path = OUT_DIR / f"{name}.png"
        scene.render.filepath = str(out_path)
        rt0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        print(f"[render] Rendered {out_path.name} (frame {frame_num}) in {time.perf_counter() - rt0:.1f}s")


if __name__ == "__main__":
    main()
