"""Animated storm-gusting rooftop flags & fluttering storefront awnings for Stora Torget v4.

Replaces rigid static rooftop flag quads/boxes on:
  - Hirschska huset   (2 gable flags)
  - Holmströmska huset (4 turret/ridge flags)
  - Stadshuset         (3 civic roof flags)

Drives UV-mapped Swedish heritage blue/gold cloth meshes from NVIDIA Warp XPBD
caches (`out/warp_flags/*.npz`) baked by `warp_sim/bake_flags_cloth.py`, stored
portably inside the `.blend` using sampled relative shape keys across frames
1..total_frames. Falls back gracefully to procedural storm-wave shape keys if a
cache file is missing.

Also extracts hero storefront awning faces into a lightweight child mesh
`Hero_Awnings_Flutter` and applies subtle gust-synchronized wind flutter.

Blender 5.3.1 compliant (`ShaderNodeMix` with `data_type='RGBA'`, never `MixRGB`).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import bmesh
import bpy
import numpy as np


# Exact world-space flagpole hoist coordinates extracted from v3 blend geometry.
# `hoist_xy`: flagpole centerline (x, y)
# `z_top`: top of flag attached near the flagpole finial
# `width`, `height`: flag cloth dimensions in meters (must match bake_flags_cloth.py)
FLAG_PLACEMENTS: list[dict[str, Any]] = [
    # Hirschska huset (west hero, behind both Renaissance scroll gables)
    {
        "id": "hirschska_south",
        "object": "Hero_HirschskaHuset",
        "building": "Hirschska huset",
        "hoist_xy": (-49.169, -8.036),
        "z_top": 29.42,
        "width": 2.35,
        "height": 1.46,
    },
    {
        "id": "hirschska_north",
        "object": "Hero_HirschskaHuset",
        "building": "Hirschska huset",
        "hoist_xy": (-40.784, 27.281),
        "z_top": 29.42,
        "width": 2.35,
        "height": 1.46,
    },
    # Holmströmska huset (north hero, copper corner turret + 3 ridge flagpoles)
    {
        "id": "holmstromska_turret",
        "object": "Hero_Holmstromska_Huset",
        "building": "Holmströmska huset",
        "hoist_xy": (-20.227, 55.351),
        "z_top": 28.34,
        "width": 2.25,
        "height": 1.40,
    },
    {
        "id": "holmstromska_ridge_1",
        "object": "Hero_Holmstromska_Huset",
        "building": "Holmströmska huset",
        "hoist_xy": (-5.340, 56.440),
        "z_top": 27.34,
        "width": 2.15,
        "height": 1.34,
    },
    {
        "id": "holmstromska_ridge_2",
        "object": "Hero_Holmstromska_Huset",
        "building": "Holmströmska huset",
        "hoist_xy": (-1.940, 55.607),
        "z_top": 27.34,
        "width": 2.15,
        "height": 1.34,
    },
    {
        "id": "holmstromska_ridge_3",
        "object": "Hero_Holmstromska_Huset",
        "building": "Holmströmska huset",
        "hoist_xy": (1.751, 54.703),
        "z_top": 27.34,
        "width": 2.15,
        "height": 1.34,
    },
    # Stadshuset (south hero, central pediment + west/east roof flagpoles)
    {
        "id": "stadshuset_center",
        "object": "Hero_Stadshuset",
        "building": "Stadshuset",
        "hoist_xy": (-13.393, -40.539),
        "z_top": 29.24,
        "width": 2.65,
        "height": 1.66,
    },
    {
        "id": "stadshuset_west",
        "object": "Hero_Stadshuset",
        "building": "Stadshuset",
        "hoist_xy": (-36.841, -67.575),
        "z_top": 27.94,
        "width": 2.20,
        "height": 1.38,
    },
    {
        "id": "stadshuset_east",
        "object": "Hero_Stadshuset",
        "building": "Stadshuset",
        "hoist_xy": (-4.841, -75.075),
        "z_top": 27.94,
        "width": 2.20,
        "height": 1.38,
    },
]

# Unified WNW -> ESE storm wind direction across Stora Torget
DEFAULT_WIND_DIR_XY: tuple[float, float] = (0.94, -0.34)


def _get_or_create_collection(name: str) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col


def _set_input(node: bpy.types.Node, name: str, value: Any) -> None:
    sock = node.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def _build_swedish_flag_material(name: str = "Mat_SwedishFlag_StormCloth") -> bpy.types.Material:
    """Blender 5.3.1 procedural Swedish flag (blue #006AA7, Nordic cross gold #FECC00)."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (920, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (560, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # UV coordinates for official Swedish 5:2:9 (horiz) x 4:2:4 (vert) cross proportions
    uv_node = nt.nodes.new("ShaderNodeTexCoord")
    uv_node.location = (-760, 120)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-560, 120)
    nt.links.new(uv_node.outputs["UV"], sep.inputs["Vector"])

    # Horizontal bar mask: v in [0.40, 0.60] -> |v - 0.50| < 0.10
    sub_v = nt.nodes.new("ShaderNodeMath")
    sub_v.operation = "SUBTRACT"
    sub_v.inputs[1].default_value = 0.50
    sub_v.location = (-340, 220)
    nt.links.new(sep.outputs["Y"], sub_v.inputs[0])

    abs_v = nt.nodes.new("ShaderNodeMath")
    abs_v.operation = "ABSOLUTE"
    abs_v.location = (-160, 220)
    nt.links.new(sub_v.outputs["Value"], abs_v.inputs[0])

    lt_v = nt.nodes.new("ShaderNodeMath")
    lt_v.operation = "LESS_THAN"
    lt_v.inputs[1].default_value = 0.10
    lt_v.location = (20, 220)
    nt.links.new(abs_v.outputs["Value"], lt_v.inputs[0])

    # Vertical bar mask: u in [0.3125, 0.4375] -> |u - 0.375| < 0.0625
    sub_u = nt.nodes.new("ShaderNodeMath")
    sub_u.operation = "SUBTRACT"
    sub_u.inputs[1].default_value = 0.375
    sub_u.location = (-340, 20)
    nt.links.new(sep.outputs["X"], sub_u.inputs[0])

    abs_u = nt.nodes.new("ShaderNodeMath")
    abs_u.operation = "ABSOLUTE"
    abs_u.location = (-160, 20)
    nt.links.new(sub_u.outputs["Value"], abs_u.inputs[0])

    lt_u = nt.nodes.new("ShaderNodeMath")
    lt_u.operation = "LESS_THAN"
    lt_u.inputs[1].default_value = 0.0625
    lt_u.location = (20, 20)
    nt.links.new(abs_u.outputs["Value"], lt_u.inputs[0])

    # Combine horizontal | vertical bar mask
    cross_mask = nt.nodes.new("ShaderNodeMath")
    cross_mask.operation = "MAXIMUM"
    cross_mask.location = (200, 140)
    nt.links.new(lt_v.outputs["Value"], cross_mask.inputs[0])
    nt.links.new(lt_u.outputs["Value"], cross_mask.inputs[1])

    # Mix blue & gold using Blender 5.3.1 ShaderNodeMix (RGBA)
    mix_flag = nt.nodes.new("ShaderNodeMix")
    mix_flag.data_type = "RGBA"
    mix_flag.location = (360, 160)
    # Dampened storm-wet Swedish Blue (#006AA7 slightly darkened for realism)
    mix_flag.inputs["A"].default_value = (0.003, 0.125, 0.365, 1.0)
    # Dampened Swedish Gold (#FECC00)
    mix_flag.inputs["B"].default_value = (0.940, 0.560, 0.008, 1.0)
    nt.links.new(cross_mask.outputs["Value"], mix_flag.inputs["Factor"])

    # Subtle fabric weave variation & bump
    weave = nt.nodes.new("ShaderNodeTexNoise")
    weave.location = (-200, -240)
    weave.inputs["Scale"].default_value = 140.0
    weave.inputs["Detail"].default_value = 4.0
    weave.inputs["Roughness"].default_value = 0.6
    nt.links.new(uv_node.outputs["UV"], weave.inputs["Vector"])

    mix_damp = nt.nodes.new("ShaderNodeMix")
    mix_damp.data_type = "RGBA"
    mix_damp.blend_type = "MULTIPLY"
    mix_damp.inputs["Factor"].default_value = 0.14
    mix_damp.location = (440, 20)
    nt.links.new(mix_flag.outputs["Result"], mix_damp.inputs["A"])
    nt.links.new(weave.outputs["Color"], mix_damp.inputs["B"])
    nt.links.new(mix_damp.outputs["Result"], bsdf.inputs["Base Color"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (320, -240)
    bump.inputs["Strength"].default_value = 0.14
    bump.inputs["Distance"].default_value = 0.008
    nt.links.new(weave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Damp outdoor woven nylon/wool flag look with soft backlit translucency
    _set_input(bsdf, "Roughness", 0.58)
    _set_input(bsdf, "Sheen Weight", 0.45)
    _set_input(bsdf, "Sheen Roughness", 0.42)
    _set_input(bsdf, "Coat Weight", 0.22)
    _set_input(bsdf, "Coat Roughness", 0.28)
    _set_input(bsdf, "Subsurface Weight", 0.18)
    _set_input(bsdf, "Subsurface Scale", 0.025)
    return mat


def _build_brass_finial_material(name: str = "Mat_FlagpoleBrassFinial") -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is not None:
        _set_input(bsdf, "Base Color", (0.86, 0.64, 0.22, 1.0))
        _set_input(bsdf, "Metallic", 0.94)
        _set_input(bsdf, "Roughness", 0.24)
    return mat


def _remove_static_flag_polys(obj_names: set[str]) -> int:
    """Remove rigid static flag polygons (matching 'flag' in material name) while keeping poles."""
    removed_total = 0
    for name in obj_names:
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != "MESH":
            continue
        mat_names = [m.name.lower() if m else "" for m in obj.data.materials]
        flag_slots = {i for i, mn in enumerate(mat_names) if "flag" in mn and "swedish" not in mn}
        if not flag_slots:
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        to_del = [f for f in bm.faces if f.material_index in flag_slots]
        if to_del:
            removed_total += len(to_del)
            bmesh.ops.delete(bm, geom=to_del, context="FACES")
            bm.to_mesh(obj.data)
            obj.data.update()
        bm.free()
    return removed_total


def _default_gust_envelope(total_frames: int, fps: int) -> list[float]:
    dur = max(1.0, float(total_frames) / max(1.0, float(fps)))
    env = []
    for f in range(total_frames):
        t = f / max(1.0, float(fps))
        u = t / dur
        g = (
            0.34
            + 0.32 * math.exp(-((u - 0.22) / 0.09) ** 2)
            + 0.56 * math.exp(-((u - 0.50) / 0.11) ** 2)
            + 0.40 * math.exp(-((u - 0.79) / 0.10) ** 2)
            + 0.07 * math.sin(2.0 * math.pi * t * 0.85 + 0.3)
            + 0.05 * math.sin(2.0 * math.pi * t * 1.93 + 1.1)
        )
        env.append(max(0.12, min(1.0, g)))
    return env


def _procedural_flag_frames(
    nx: int,
    ny: int,
    width: float,
    height: float,
    total_frames: int,
    fps: int,
    gust_env: list[float],
    phase: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Graceful procedural wave fallback when a Warp `.npz` cache is unavailable."""
    n_verts = nx * ny
    pos = np.empty((total_frames, n_verts, 3), dtype=np.float32)
    uv = np.zeros((n_verts, 2), dtype=np.float32)

    us = np.linspace(0.0, 1.0, nx, dtype=np.float32)
    vs = np.linspace(0.0, 1.0, ny, dtype=np.float32)
    for j, v in enumerate(vs):
        for i, u in enumerate(us):
            uv[j * nx + i] = (u, v)

    faces = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            faces.append((a, a + 1, a + nx + 1, a + nx))
    faces_np = np.asarray(faces, dtype=np.int32)

    uu, vv = np.meshgrid(us, vs)
    env_u = (uu * uu * 0.65 + uu * 0.35)
    for fi in range(total_frames):
        t = fi / max(1.0, float(fps))
        g = gust_env[min(fi, len(gust_env) - 1)]
        amp = 0.08 + 0.24 * g
        sag = (1.0 - g) * 0.28 * (uu ** 1.6)
        x = uu * width * (0.94 + 0.05 * g)
        y = env_u * amp * (
            np.sin(t * 9.5 - uu * 6.5 + phase)
            + 0.45 * np.sin(t * 15.2 - uu * 11.2 + vv * 2.8 + phase * 1.5)
        )
        z = vv * height - sag + env_u * 0.07 * g * np.cos(t * 7.2 - uu * 5.0 + phase)
        pos[fi, :, 0] = x.ravel()
        pos[fi, :, 1] = y.ravel()
        pos[fi, :, 2] = z.ravel()
    return pos, uv, faces_np


def _create_flag_mesh_with_shapekeys(
    name: str,
    positions: np.ndarray,
    uvs: np.ndarray,
    faces: np.ndarray,
    hoist_xy: tuple[float, float],
    z_top: float,
    height: float,
    wind_dir_xy: tuple[float, float],
    total_frames: int,
    sample_step: int,
    mat_flag: bpy.types.Material,
    mat_brass: bpy.types.Material,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Create a UV-mapped waving cloth flag object driven by sampled relative shape keys."""
    mesh = bpy.data.meshes.new(name)
    base_verts = positions[0].tolist()
    mesh.from_pydata(base_verts, [], faces.tolist())
    mesh.update()

    # Assign UV map on all face loops
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for loop_idx in poly.loop_indices:
            vi = mesh.loops[loop_idx].vertex_index
            uv_layer.data[loop_idx].uv = (float(uvs[vi, 0]), float(uvs[vi, 1]))

    # Smooth shading on cloth for crisp fabric folds
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.materials.append(mat_flag)
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    wx, wy = wind_dir_xy
    yaw = math.atan2(wy, wx)
    obj.location = (hoist_xy[0], hoist_xy[1], z_top - height)
    obj.rotation_euler = (0.0, 0.0, yaw)
    col.objects.link(obj)

    # Create Basis + sampled frame shape keys (linearly cross-faded for smooth motion)
    obj.shape_key_add(name="Basis", from_mix=False)
    n_cache = int(positions.shape[0])
    # Sample every `sample_step` frames, always including first and last frame
    sample_frames = list(range(0, n_cache, sample_step))
    if sample_frames[-1] != n_cache - 1:
        sample_frames.append(n_cache - 1)

    keys: list[tuple[int, bpy.types.ShapeKey]] = []
    for ci in sample_frames:
        if ci == 0:
            continue
        sk = obj.shape_key_add(name=f"Warp_F{ci + 1:03d}", from_mix=False)
        flat = positions[ci].astype(np.float32).ravel()
        sk.data.foreach_set("co", flat)
        sk.value = 0.0
        keys.append((ci, sk))

    # Keyframe triangular activation weights across frames 1..total_frames
    # (At sample k, key k = 1.0 and neighbors = 0.0 -> exact linear interpolation of vertex positions!)
    key_count = len(keys)
    for k_idx, (ci, sk) in enumerate(keys):
        frame_cur = ci + 1
        frame_prev = (keys[k_idx - 1][0] + 1) if k_idx > 0 else 1
        frame_next = (keys[k_idx + 1][0] + 1) if k_idx + 1 < key_count else None

        if frame_prev < frame_cur:
            sk.value = 0.0
            sk.keyframe_insert(data_path="value", frame=frame_prev)
        sk.value = 1.0
        sk.keyframe_insert(data_path="value", frame=frame_cur)
        if frame_next is not None and frame_next > frame_cur:
            sk.value = 0.0
            sk.keyframe_insert(data_path="value", frame=frame_next)

    # Set linear interpolation on all shape key F-curves so blend sums cleanly to 1.0
    if mesh.shape_keys and mesh.shape_keys.animation_data and mesh.shape_keys.animation_data.action:
        act = mesh.shape_keys.animation_data.action
        fcurves = getattr(act, "fcurves", None)
        if fcurves is None and hasattr(act, "layers"):
            # Blender 5.x slotted action fallback
            for layer in act.layers:
                for strip in getattr(layer, "strips", []):
                    for bag in getattr(strip, "channelbags", []):
                        for fc in getattr(bag, "fcurves", []):
                            for kp in fc.keyframe_points:
                                kp.interpolation = "LINEAR"
        elif fcurves is not None:
            for fc in fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    # Clamp frame 1 cleanly
    bpy.context.scene.frame_set(1)

    # Subtle gilded brass finial sphere perched at top of flagpole above hoist
    finial_bm = bmesh.new()
    bmesh.ops.create_uvsphere(finial_bm, u_segments=10, v_segments=6, radius=0.075)
    f_mesh = bpy.data.meshes.new(f"{name}_Finial")
    finial_bm.to_mesh(f_mesh)
    finial_bm.free()
    f_mesh.polygons.foreach_set("use_smooth", [True] * len(f_mesh.polygons))
    f_mesh.materials.append(mat_brass)
    f_obj = bpy.data.objects.new(f"{name}_Finial", f_mesh)
    f_obj.location = (hoist_xy[0], hoist_xy[1], z_top + 0.09)
    col.objects.link(f_obj)

    return obj


def _build_fluttering_awnings(
    gust_env: list[float],
    total_frames: int,
    fps: int,
    col: bpy.types.Collection,
) -> list[str]:
    """Extract hero storefront awning faces into tiny meshes with subtle gust-driven flutter."""
    source_objs = ["Hero_HirschskaHuset", "Hero_Holmstromska_Huset", "Hero_Granska_Huset"]
    built: list[str] = []

    for src_name in source_objs:
        src = bpy.data.objects.get(src_name)
        if src is None or src.type != "MESH":
            continue
        mat_names = [m.name.lower() if m else "" for m in src.data.materials]
        awning_slots = [i for i, mn in enumerate(mat_names) if "awning" in mn]
        if not awning_slots:
            continue

        bm_src = bmesh.new()
        bm_src.from_mesh(src.data)
        bm_src.faces.ensure_lookup_table()
        awning_faces = [f for f in bm_src.faces if f.material_index in awning_slots]
        if not awning_faces:
            bm_src.free()
            continue

        # Copy awning geometry into a dedicated lightweight mesh in world space
        bm_awn = bmesh.new()
        vmap: dict[int, bmesh.types.BMVert] = {}
        slot_remap: dict[int, int] = {}
        new_mats: list[bpy.types.Material] = []
        mw = src.matrix_world

        for f in awning_faces:
            if f.material_index not in slot_remap:
                slot_remap[f.material_index] = len(new_mats)
                new_mats.append(src.data.materials[f.material_index])
            verts_new = []
            for v in f.verts:
                nv = vmap.get(v.index)
                if nv is None:
                    nv = bm_awn.verts.new(mw @ v.co)
                    vmap[v.index] = nv
                verts_new.append(nv)
            try:
                nf = bm_awn.faces.new(verts_new)
                nf.material_index = slot_remap[f.material_index]
            except ValueError:
                pass

        # Remove extracted awning faces from static building mesh so zero z-fighting
        bmesh.ops.delete(bm_src, geom=awning_faces, context="FACES")
        bm_src.to_mesh(src.data)
        src.data.update()
        bm_src.free()

        awn_name = f"Awnings_Flutter_{src_name.replace('Hero_', '')}"
        awn_mesh = bpy.data.meshes.new(awn_name)
        bm_awn.to_mesh(awn_mesh)
        bm_awn.free()
        for m in new_mats:
            awn_mesh.materials.append(m)
        awn_mesh.update()

        awn_obj = bpy.data.objects.new(awn_name, awn_mesh)
        col.objects.link(awn_obj)

        # Compute per-vertex bottom-edge weight (top edge anchored to facade, lower lip shivers)
        n_v = len(awn_mesh.vertices)
        coords = np.empty(n_v * 3, dtype=np.float32)
        awn_mesh.vertices.foreach_get("co", coords)
        coords = coords.reshape((n_v, 3))
        z_min = float(coords[:, 2].min())
        z_max = float(coords[:, 2].max())
        z_span = max(0.25, z_max - z_min)
        # Weight = 0 at top attachment to wall, 1 at bottom dangling lip
        lip_w = np.clip((z_max - coords[:, 2]) / z_span, 0.0, 1.0) ** 1.4

        awn_obj.shape_key_add(name="Basis", from_mix=False)
        # Single high-frequency shiver basis shape key driven by gust envelope * wave
        sk_up = awn_obj.shape_key_add(name="Gust_Flutter", from_mix=False)
        phase_v = coords[:, 0] * 1.4 + coords[:, 1] * 1.7
        disp = np.zeros_like(coords)
        # Subtle outward/upward canvas flutter (1.8–3.2 cm max — crisp & realistic, never tearing)
        disp[:, 0] = 0.018 * lip_w * np.cos(phase_v)
        disp[:, 1] = 0.018 * lip_w * np.sin(phase_v)
        disp[:, 2] = 0.032 * lip_w * (0.65 + 0.35 * np.sin(phase_v * 2.1))
        sk_up.data.foreach_set("co", (coords + disp).ravel())

        # Keyframe every 3 frames modulated by the shared storm gust envelope
        for fi in range(0, total_frames, 3):
            t = fi / max(1.0, float(fps))
            g = gust_env[min(fi, len(gust_env) - 1)]
            val = g * (0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 14.5 + math.sin(t * 5.2) * 1.4)))
            sk_up.value = float(max(0.0, min(1.0, val)))
            sk_up.keyframe_insert(data_path="value", frame=fi + 1)

        built.append(awn_name)

    return built


def build_flags_and_awnings_v4(
    total_frames: int = 450,
    fps: int = 30,
    cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Replace static rooftop flags with Warp-simulated cloth flags & add awning flutter."""
    if cache_dir is None:
        cache_path = Path(__file__).resolve().parent.parent / "out" / "warp_flags"
    else:
        cache_path = Path(cache_dir)

    col = _get_or_create_collection("V4_Flags_And_Awnings")
    mat_flag = _build_swedish_flag_material()
    mat_brass = _build_brass_finial_material()

    # Load shared storm gust envelope if present
    env_path = cache_path / "gust_envelope.json"
    wind_dir_xy = DEFAULT_WIND_DIR_XY
    gust_env: list[float]
    used_env_file = False
    if env_path.is_file():
        env_data = json.loads(env_path.read_text(encoding="utf-8"))
        gust_env = [float(x) for x in env_data.get("gust_strength", [])]
        wd = env_data.get("wind_dir_xy")
        if isinstance(wd, list) and len(wd) == 2:
            norm = math.hypot(float(wd[0]), float(wd[1]))
            if norm > 1e-6:
                wind_dir_xy = (float(wd[0]) / norm, float(wd[1]) / norm)
        used_env_file = True
    else:
        print(f"[flags_and_awnings_v4] WARNING: {env_path} missing, using procedural gust envelope.")
        gust_env = _default_gust_envelope(total_frames, fps)

    if len(gust_env) < total_frames:
        gust_env = gust_env + [gust_env[-1] if gust_env else 0.5] * (total_frames - len(gust_env))

    # Remove rigid static flag quads/boxes from source hero meshes (keeping poles intact)
    source_objs = {p["object"] for p in FLAG_PLACEMENTS}
    removed_polys = _remove_static_flag_polys(source_objs)

    # Sample every 3 frames (~150 shape keys max for 450 frames -> smooth & lightweight)
    sample_step = max(2, int(round(total_frames / 150.0)))

    flags_built: list[str] = []
    flag_positions: dict[str, list[float]] = {}
    used_warp_cache: dict[str, bool] = {}

    for idx, spec in enumerate(FLAG_PLACEMENTS):
        fid = spec["id"]
        npz_path = cache_path / f"{fid}.npz"
        if npz_path.is_file():
            data = np.load(npz_path)
            positions = np.asarray(data["positions"], dtype=np.float32)
            uvs = np.asarray(data["uvs"], dtype=np.float32)
            faces = np.asarray(data["faces"], dtype=np.int32)
            used_warp_cache[fid] = True
        else:
            print(f"[flags_and_awnings_v4] WARNING: {npz_path} missing — falling back to procedural wave for {fid}.")
            positions, uvs, faces = _procedural_flag_frames(
                nx=20,
                ny=13,
                width=float(spec["width"]),
                height=float(spec["height"]),
                total_frames=total_frames,
                fps=fps,
                gust_env=gust_env,
                phase=idx * 0.95,
            )
            used_warp_cache[fid] = False

        obj_name = f"Flag_Warp_{fid}"
        existing_obj = bpy.data.objects.get(obj_name)
        if existing_obj is not None:
            bpy.data.objects.remove(existing_obj, do_unlink=True)

        _create_flag_mesh_with_shapekeys(
            name=obj_name,
            positions=positions,
            uvs=uvs,
            faces=faces,
            hoist_xy=spec["hoist_xy"],
            z_top=float(spec["z_top"]),
            height=float(spec["height"]),
            wind_dir_xy=wind_dir_xy,
            total_frames=total_frames,
            sample_step=sample_step,
            mat_flag=mat_flag,
            mat_brass=mat_brass,
            col=col,
        )
        flags_built.append(obj_name)
        hx, hy = spec["hoist_xy"]
        flag_positions[fid] = [round(hx, 3), round(hy, 3), round(float(spec["z_top"]) - 0.5 * float(spec["height"]), 3)]

    awnings_built = _build_fluttering_awnings(gust_env, total_frames, fps, col)

    result = {
        "flags_built": flags_built,
        "flag_count": len(flags_built),
        "static_flag_polys_removed": removed_polys,
        "awning_flutter_objects": awnings_built,
        "used_warp_cache": used_warp_cache,
        "used_gust_envelope_file": used_env_file,
        "gust_envelope_path": str(env_path),
        "sample_step_frames": sample_step,
        "wind_dir_xy": list(wind_dir_xy),
        "flag_positions": flag_positions,
        "recommended_camera": {
            "location": [-18.0, -14.0, 22.0],
            "target": [-46.5, 9.5, 29.0],
            "lens_mm": 38.0,
            "note": "Frames both Hirschska scroll-gable Swedish flags against the dramatic storm sky arc and clock tower spire.",
        },
    }
    print(
        f"[flags_and_awnings_v4] Built {len(flags_built)} Warp flags "
        f"(removed {removed_polys} static polys, sample_step={sample_step}), "
        f"{len(awnings_built)} fluttering awning groups."
    )
    return result
