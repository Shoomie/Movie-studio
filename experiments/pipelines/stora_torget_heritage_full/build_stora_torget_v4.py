#!/usr/bin/env python3
"""Master assembler & storm/daylight renderer for Stora Torget Heritage v4.

Upgrades v3 with:
  - `builders/water_features_v4.py`    — Warp-simulated fountain basin waves + plaza puddle ripples + ornate fountains
  - `builders/flags_and_awnings_v4.py` — Warp cloth-simulated rooftop flags (9 flags) + gust-fluttering awnings
  - `builders/storefronts_3d.py`       — Original fictional Swedish heritage signage (12 PNGs) + cinema-grade interiors
  - `builders/storm_atmosphere.py`     — Multi-scale fractal branching lightning + plasma halo + anvil cloud glow + FOG_GLOW compositor
  - `generate_storm_audio.py`          — 15.0s 48kHz stereo thunder WAV locked to flash_frames & Warp gust_envelope.json

Mandatory Blender 5.3.1 & RTX 4070 settings:
  - Cycles GPU OPTIX with `denoising_use_gpu=True`, `use_persistent_data=True`, `compression=10`, fixed `seed=42`.
  - Strictly 1 GPU job at a time (run Warp CUDA pre-bakes first before launching Blender renders).

Usage:
  # Build .blend + render 5 verification stills:
  blender --background --python build_stora_torget_v4.py -- --mood storm --render-stills

  # Build .blend only:
  blender --background --python build_stora_torget_v4.py -- --mood storm --skip-render

  # Render 15-second 1920x1080 30fps showcase pan frames (to out/storm_pan_v4_frames/):
  blender --background out/stora_torget_heritage_v4.blend --python build_stora_torget_v4.py -- --render-video-only --samples 48 --res 1920x1080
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
from builders.flags_and_awnings_v4 import build_flags_and_awnings_v4  # noqa: E402
from builders.foliage_and_props import build_foliage_and_props  # noqa: E402
from builders.plaza_and_parks import build_plaza_and_parks  # noqa: E402
from builders.statue_gustav_adolf import build_statue_gustav_adolf  # noqa: E402
from builders.storefronts_3d import build_storefronts_3d  # noqa: E402
from builders.storm_atmosphere import build_storm_atmosphere, setup_world_daylight  # noqa: E402
from builders.water_features_v4 import build_water_features_v4  # noqa: E402
from builders.window_materials import upgrade_window_materials  # noqa: E402

CITY_JSON = Path(
    "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_gis/data/stora_torget_city.json"
)
ALIGN_JSON = ROOT / "gis_alignment.json"
OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(parents=True, exist_ok=True)
BLEND_OUT = OUT_DIR / "stora_torget_heritage_v4.blend"
FRAMES_DIR = OUT_DIR / "storm_pan_v4_frames"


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


def set_linear_fcurves(obj: bpy.types.Object) -> None:
    if obj.animation_data and obj.animation_data.action:
        act = obj.animation_data.action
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


def make_showcase_orbit_camera(
    name: str,
    center: tuple[float, float],
    fountain_pos: tuple[float, float],
    total_frames: int,
    base_radius: float = 26.5,
    cam_z: float = 5.4,
    lens: float = 22.0,
    col: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    """Smooth 15-second (450-frame) cinematic pan inside the tree ring (~26-27 m).

    Sweeps 360 deg around Gustav II Adolf while subtly easing the aim target toward
    the hero plaza fountain and waving rooftop flags/storefronts for visual storytelling.
    """
    cam_data = bpy.data.cameras.new(name)
    cam_data.type = "PERSP"
    cam_data.lens = lens
    cam_data.clip_start = 0.2
    cam_data.clip_end = 1500.0
    cam_obj = bpy.data.objects.new(name, cam_data)
    (col or bpy.context.scene.collection).objects.link(cam_obj)

    cx, cy = center
    fx, fy = fountain_pos

    tgt = bpy.data.objects.new(f"{name}_Target", None)
    tgt.empty_display_type = "PLAIN_AXES"
    tgt.location = Vector((cx, cy, 7.2))
    (col or bpy.context.scene.collection).objects.link(tgt)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = tgt
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    step = 5
    frames = list(range(1, total_frames + 1, step))
    if frames[-1] != total_frames:
        frames.append(total_frames)

    start_ang = math.radians(-22.0)
    sweep_rad = math.radians(360.0)

    for f in frames:
        t = (f - 1) / max(1, total_frames - 1)
        ang = start_ang + sweep_rad * t

        # Strictly stay near 25.0–27.5 m radius to never graze foreground tree branches
        r_mod = base_radius + 1.0 * math.sin(2.0 * math.pi * t) - 0.8 * math.exp(-((t - 0.14) / 0.10) ** 2)
        # Dip closer during fountain & storefront showcase beats, rise slightly for rooftop flags/lightning
        fountain_beat = math.exp(-((t - 0.10) / 0.09) ** 2)
        flag_beat = math.exp(-((t - 0.50) / 0.13) ** 2)
        z_mod = cam_z - 1.9 * fountain_beat + 1.5 * flag_beat + 0.5 * math.sin(2.0 * math.pi * t + 0.5)

        cam_obj.location = Vector((cx + math.cos(ang) * r_mod, cy + math.sin(ang) * r_mod, z_mod))
        cam_obj.keyframe_insert(data_path="location", frame=f)

        # Gently pull aim toward the hero fountain early, upward toward sky/flags at midpoint
        tx = cx * (1.0 - 0.45 * fountain_beat) + fx * (0.45 * fountain_beat)
        ty = cy * (1.0 - 0.45 * fountain_beat) + fy * (0.45 * fountain_beat)
        tz = 6.8 - 3.6 * fountain_beat + 3.4 * flag_beat
        tgt.location = Vector((tx, ty, tz))
        tgt.keyframe_insert(data_path="location", frame=f)

    set_linear_fcurves(cam_obj)
    set_linear_fcurves(tgt)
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
    p.add_argument("--res", type=str, default="1920x1080")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--duration", type=float, default=15.0)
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

    cam_orbit = bpy.data.objects.get("Cam_Storm_Orbit_V4") or bpy.data.objects.get("Cam_Storm_Orbit")
    if cam_orbit is None:
        raise RuntimeError("Cam_Storm_Orbit_V4 not found in .blend!")
    scene.camera = cam_orbit

    f_start = args.frame_start
    f_end = args.frame_end if args.frame_end > 0 else scene.frame_end
    scene.frame_start = f_start
    scene.frame_end = f_end
    scene.render.filepath = str(FRAMES_DIR / "frame_")
    scene.render.use_file_extension = True
    scene.render.image_settings.file_format = "PNG"

    print(f"[video] Rendering v4 frames {f_start}..{f_end} at {res_x}x{res_y}, {args.samples} samples ({args.engine})...")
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
    col_water = get_col("Water_Features_V4")
    col_cams = get_col("Cameras")

    # 2. Build all base + upgraded v4 geometry modules
    objs_plaza = build_plaza_and_parks(
        city, align, col_plaza, mats, storm_mode=storm_mode, include_legacy_trees_and_planters=False
    )
    objs_foliage = build_foliage_and_props(city, align, col_foliage, mats, storm_mode=storm_mode)
    objs_shops = build_storefronts_3d(city, align, col_shops, mats, storm_mode=storm_mode)
    objs_hirsch = build_hirschska(city, align, col_heroes, mats)
    objs_ns = build_north_south(city, align, col_heroes, mats)
    objs_ew = build_east_west(city, align, col_district, mats, exclude_ids=hero_ids)
    objs_statue = build_statue_gustav_adolf(city, align, col_statue, mats)

    # 3. Atmosphere (storm vs daylight) + Blender 5.3.1 FOG_GLOW compositor
    storm_meta: dict = {"peak_flash_frame": 1, "flash_frames": []}
    if storm_mode:
        storm_meta = build_storm_atmosphere(
            scene, align, col_storm, mats, fps=args.fps, duration_s=args.duration, enable_compositor=True
        )
        default_exposure = -0.35
    else:
        setup_world_daylight(scene)
        default_exposure = -0.95

    # 4. v4 Warp-simulated water features + plaza puddle ripple normal wiring
    water_info = build_water_features_v4(
        total_frames=total_frames,
        fps=args.fps,
        ripple_dir=OUT_DIR / "warp_ripples",
        fountain_dir=OUT_DIR / "warp_fountain",
        align=align,
        city=city,
        col=col_water,
        mats=mats,
    )

    # 5. v4 Warp cloth-simulated rooftop flags (9 flags) + gust-fluttering awnings
    flags_info = build_flags_and_awnings_v4(
        total_frames=total_frames,
        fps=args.fps,
        cache_dir=OUT_DIR / "warp_flags",
    )

    all_meshes = [o for o in scene.objects if o.type == "MESH"]
    total_verts = sum(len(o.data.vertices) for o in all_meshes)
    total_faces = sum(len(o.data.polygons) for o in all_meshes)
    dt = time.perf_counter() - t0
    print(
        f"[build] v4 ({args.mood}) assembled {len(all_meshes)} mesh objects "
        f"({total_verts:,} verts, {total_faces:,} faces) in {dt:.2f}s"
    )
    print(
        f"[build] plaza={len(objs_plaza)} foliage={len(objs_foliage)} shops={len(objs_shops)} "
        f"hirschska={len(objs_hirsch)} ns={len(objs_ns)} ew={len(objs_ew)} statue={len(objs_statue)}"
    )
    print(f"[build] water_v4={water_info}")
    print(f"[build] flags_v4={flags_info}")

    # 6. Cameras anchored cleanly in exact -13.4623 deg plaza frame
    cx, cy = float(align["plaza_center"][0]), float(align["plaza_center"][1])
    sx, sy = float(align["statue_pos"][0]), float(align["statue_pos"][1])
    ux, uy = float(align["u_east"][0]), float(align["u_east"][1])
    vx, vy = float(align["v_north"][0]), float(align["v_north"][1])

    def pc(du: float, dv: float, z: float) -> tuple[float, float, float]:
        return (cx + du * ux + dv * vx, cy + du * uy + dv * vy, z)

    def st(du: float, dv: float, z: float) -> tuple[float, float, float]:
        return (sx + du * ux + dv * vx, sy + du * uy + dv * vy, z)

    peak_frame = int(storm_meta.get("peak_flash_frame", 228))
    hirschska_bolt_frame = 52
    for s in storm_meta.get("strikes", []):
        if "Hirschska" in s.get("name", ""):
            hirschska_bolt_frame = int(s["frame"])
            break

    cameras = {
        "v4_fountain_water_closeup": (
            make_camera(
                "Cam_V4_FountainWater",
                location=(20.074, -19.547, 2.35),
                target=(14.904, -11.934, 1.05),
                lens=32.0,
                col=col_cams,
            ),
            peak_frame if storm_mode else 1,
        ),
        "v4_flags_and_sky_arc": (
            make_camera(
                "Cam_V4_FlagsAndSky",
                location=(-14.0, -16.0, 20.5),
                target=(-48.5, 11.0, 32.0),
                lens=26.0,
                col=col_cams,
            ),
            hirschska_bolt_frame if storm_mode else 1,
        ),
        "v4_swedish_storefront_closeup": (
            make_camera(
                "Cam_V4_SwedishStorefront",
                location=(-40.1, -8.5, 1.82),
                target=(-44.96, -6.67, 1.95),
                lens=36.0,
                col=col_cams,
            ),
            max(1, peak_frame - 22) if storm_mode else 1,
        ),
        "v4_puddle_ripples_closeup": (
            make_camera(
                "Cam_V4_PuddleRipples",
                location=st(14.5, -15.5, 1.85),
                target=st(3.0, -4.5, 0.05),
                lens=34.0,
                col=col_cams,
            ),
            peak_frame if storm_mode else 1,
        ),
        "v4_hero_storm_wide": (
            make_camera(
                "Cam_V4_HeroStormWide",
                location=pc(18.0, 17.0, 5.8),
                target=pc(-20.0, -14.0, 9.2),
                lens=22.0,
                col=col_cams,
            ),
            peak_frame if storm_mode else 1,
        ),
    }

    cam_orbit = make_showcase_orbit_camera(
        "Cam_Storm_Orbit_V4",
        center=(cx - 1.5, cy + 0.5),
        fountain_pos=(14.904, -11.934),
        total_frames=total_frames,
        base_radius=26.5,
        cam_z=5.4,
        lens=22.0,
        col=col_cams,
    )
    scene.camera = cam_orbit

    exp = args.exposure if args.exposure != 0.0 else default_exposure
    res_x, res_y = (int(v) for v in args.res.lower().split("x"))
    configure_render(scene, args.engine, args.samples, res_x, res_y, exposure=exp, motion_blur=False)

    # Set playhead to peak flash frame when saving so opening the .blend shows the hero storm beat
    scene.frame_set(peak_frame if storm_mode else 1)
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
