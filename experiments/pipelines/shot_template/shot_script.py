"""Layer 2 anime/film shot script template (nano-code2video style).

Opens a reusable Layer 1 real-world 3D set (<place>_heritage.blend), applies
a declarative SHOTS table, switches between photoreal Cycles and stylized
anime look, and renders exact N_FRAMES to build/f####.png.
"""
from math import radians
from pathlib import Path
import bpy
from mathutils import Vector

W, H, FPS, DUR = 1920, 1080, 30, 10.0
N_FRAMES = int(round(DUR * FPS))
SET_BLEND = Path("../stora_torget_heritage_full/out/stora_torget_heritage_v4.blend")
STYLE = "photoreal"  # "photoreal" | "anime_cel"

# (f0, f1, cam_loc, cam_target, lens_mm)
SHOTS = [
    (1, 120, (24.0, -14.0, 4.8), (0.0, 0.0, 6.0), 28.0),
    (121, 210, (19.5, -18.5, 2.3), (14.9, -11.9, 1.1), 35.0),
    (211, N_FRAMES, (-39.5, -8.5, 1.85), (-45.0, -6.7, 1.95), 36.0),
]

bpy.ops.wm.open_mainfile(filepath=str(SET_BLEND.resolve()))
sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y, sc.render.fps = W, H, FPS
sc.frame_start, sc.frame_end = 1, N_FRAMES
sc.render.filepath = str(Path("build/f").resolve())
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.compression = 10

if STYLE == "anime_cel":
    sc.render.engine = "BLENDER_EEVEE"
    sc.view_settings.view_transform = "Standard"
    sc.render.use_freestyle = True
    try:
        sc.view_layers[0].freestyle_settings.crease_angle = radians(130)
    except Exception:
        pass
else:
    sc.render.engine = "CYCLES"
    sc.cycles.device = "GPU"
    sc.cycles.samples = 48
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.use_denoising = True
    sc.cycles.seed = 42
    sc.cycles.use_animated_seed = False
    sc.render.use_persistent_data = True
    if hasattr(sc.cycles, "denoising_use_gpu"):
        sc.cycles.denoising_use_gpu = True
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            gpus = [d for d in prefs.devices if d.type in ("OPTIX", "CUDA")]
            if gpus:
                for d in prefs.devices:
                    d.use = d.type in ("OPTIX", "CUDA")
                break
        except Exception:
            continue

# Clear old markers and build one camera per shot row
sc.timeline_markers.clear()
for i, (f0, _f1, loc, tgt, lens) in enumerate(SHOTS, 1):
    cd = bpy.data.cameras.new(f"ShotCam_{i:02d}")
    cd.lens, cd.clip_start, cd.clip_end = lens, 0.2, 1500.0
    co = bpy.data.objects.new(f"ShotCam_{i:02d}", cd)
    co.location = Vector(loc)
    co.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    sc.collection.objects.link(co)
    mk = sc.timeline_markers.new(f"Shot_{i:02d}", frame=f0)
    mk.camera = co
sc.camera = sc.timeline_markers[0].camera
