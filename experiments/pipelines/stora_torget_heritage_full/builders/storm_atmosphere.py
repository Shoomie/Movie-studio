"""Dramatic Swedish summer thunderstorm atmosphere for Stora Torget v4.

Public exports:
  - setup_world_daylight(scene)
  - setup_world_storm(scene, base_strength=0.62) -> tuple[World, Node, Node]
  - setup_storm_compositor(scene, ...) -> dict
  - build_storm_atmosphere(scene, align, col, mats, fps=30, duration_s=15.0, enable_compositor=True) -> dict

Upgrades in v4:
  - Multi-scale fractal branching 3D lightning arcs (primary stepped leader +
    hair-thin secondary & tertiary sub-forks tapering smoothly to dissolved tips).
  - Dual-layer ionized plasma look: crisp white-blue hot inner core + wider
    translucent cyan-violet scatter halo shell (Layer Weight facing falloff).
  - Localized anvil-cloud illumination (soft point glow + procedural radial
    billboard glow card inside the storm deck) timed per strike.
  - Zero abrupt clipped bolt bottoms: all visible cloud-to-ground bolts tuck
    cleanly behind real Stenstan roof ridges (z = 6.0-7.5 m < 14.5-20 m roofs).
  - Blender 5.3.1 compositor Fog Glow glare helper using
    scene.compositing_node_group + CompositorNodeGlare('Fog Glow') + NodeGroupOutput.
  - 5 varied storm events across 15.0 s (450 frames @ 30 fps): close overhead
    whip-crack hero bolt, mid-distance Stenstan ridge bolts, and distant
    anvil sheet-lightning flashes.

Blender 5.3.1 safe:
  - Uses ShaderNodeTexSky sky_type="MULTIPLE_SCATTERING" and aerosol_density.
  - Uses ShaderNodeMix (data_type="RGBA" / "FLOAT"), never legacy MixRGB.
  - Handles both legacy action.fcurves and Blender 4.4+/5.x layered actions.
  - Uses O(1) bmesh primitives (no bpy.ops.mesh loops).
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Any

import bmesh
import bpy
from mathutils import Vector

from .common import finalize_bmesh, link_obj, uv_to_xy, xy_to_uv


# ---------------------------------------------------------------------------
# Internal Blender 5.x animation helpers
# ---------------------------------------------------------------------------

def _iter_fcurves(id_block: Any):
    """Yield FCurves for legacy and Blender 4.4+/5.x layered actions."""
    anim = getattr(id_block, "animation_data", None)
    if anim is None or anim.action is None:
        return
    action = anim.action
    if hasattr(action, "fcurves") and action.fcurves:
        yield from action.fcurves
        return
    layers = getattr(action, "layers", None)
    if not layers:
        return
    for layer in layers:
        for strip in getattr(layer, "strips", ()):
            for cbag in getattr(strip, "channelbags", ()):
                for fc in getattr(cbag, "fcurves", ()):
                    yield fc


def _set_interpolation(id_block: Any, mode: str = "LINEAR") -> None:
    """Set keyframe interpolation on all FCurves owned by id_block."""
    for fc in _iter_fcurves(id_block):
        for kp in fc.keyframe_points:
            kp.interpolation = mode


def _keyframe_hide_render(obj: bpy.types.Object, frame: int, hidden: bool) -> None:
    obj.hide_render = hidden
    obj.hide_viewport = hidden
    obj.keyframe_insert(data_path="hide_render", frame=frame)
    obj.keyframe_insert(data_path="hide_viewport", frame=frame)


# ---------------------------------------------------------------------------
# Blender 5.3.1 Compositor Glare ('Fog Glow') helper
# ---------------------------------------------------------------------------

def setup_storm_compositor(
    scene: bpy.types.Scene,
    threshold: float = 1.65,
    strength: float = 0.55,
    size: float = 0.62,
    quality: str = "High",
    smoothness: float = 0.25,
    saturation: float = 1.05,
    clamp_max: float = 8.0,
) -> dict[str, Any]:
    """Configure organic Fog Glow compositor glare safe on Blender 5.3.1 and <5.0.

    In Blender 5.3.1:
      - Scene.node_tree no longer exists; compositing uses Scene.compositing_node_group
        assigned a 'CompositorNodeTree' data-block.
      - Output uses 'NodeGroupOutput' with an interface socket created via
        nt.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor').
      - CompositorNodeGlare configures via inputs['Type']='Fog Glow', 'Quality',
        'Threshold', 'Smoothness', 'Strength', 'Saturation', 'Size', 'Clamp', 'Maximum'.
    """
    info: dict[str, Any] = {"enabled": False, "api": "none", "glare_type": "Fog Glow"}
    try:
        if hasattr(scene.render, "use_compositing"):
            scene.render.use_compositing = True

        # Blender 5.x modern API
        if hasattr(scene, "compositing_node_group"):
            nt = bpy.data.node_groups.get("StormCompositor")
            if nt is None or nt.bl_idname != "CompositorNodeTree":
                nt = bpy.data.node_groups.new("StormCompositor", "CompositorNodeTree")
            else:
                nt.nodes.clear()
                nt.links.clear()
                # Ensure clean output interface socket
                for item in list(nt.interface.items_tree):
                    nt.interface.remove(item)

            scene.compositing_node_group = nt
            rl = nt.nodes.new("CompositorNodeRLayers")
            rl.location = (-400, 0)

            glare = nt.nodes.new("CompositorNodeGlare")
            glare.name = "StormFogGlow"
            glare.location = (-80, 0)
            glare.inputs["Type"].default_value = "Fog Glow"
            glare.inputs["Quality"].default_value = quality
            glare.inputs["Threshold"].default_value = float(threshold)
            glare.inputs["Smoothness"].default_value = float(smoothness)
            glare.inputs["Clamp"].default_value = True
            glare.inputs["Maximum"].default_value = float(clamp_max)
            glare.inputs["Strength"].default_value = float(strength)
            glare.inputs["Saturation"].default_value = float(saturation)
            glare.inputs["Size"].default_value = float(size)

            out = nt.nodes.new("NodeGroupOutput")
            out.location = (240, 0)
            nt.interface.new_socket(
                name="Image", in_out="OUTPUT", socket_type="NodeSocketColor"
            )

            nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
            nt.links.new(glare.outputs["Image"], out.inputs["Image"])

            info.update({
                "enabled": True,
                "api": "compositing_node_group",
                "threshold": threshold,
                "strength": strength,
                "size": size,
                "quality": quality,
            })
            print(
                f"[storm-comp] Configured Blender 5.x compositing_node_group Fog Glow "
                f"(threshold={threshold}, strength={strength}, size={size}, quality={quality})"
            )
            return info

        # Legacy Blender 3.x / 4.x fallback
        if hasattr(scene, "use_nodes"):
            scene.use_nodes = True
        nt = getattr(scene, "node_tree", None)
        if nt is None:
            print("[storm-comp] Warning: no compositor node tree available on scene.")
            return info

        nt.nodes.clear()
        rl = nt.nodes.new("CompositorNodeRLayers")
        glare = nt.nodes.new("CompositorNodeGlare")
        glare.name = "StormFogGlow"
        if hasattr(glare, "glare_type"):
            glare.glare_type = "FOG_GLOW"
            glare.quality = quality.upper()
            glare.threshold = float(threshold)
            glare.mix = -0.25
            glare.size = 7
        comp = nt.nodes.new("CompositorNodeComposite")
        nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
        nt.links.new(glare.outputs["Image"], comp.inputs["Image"])

        info.update({
            "enabled": True,
            "api": "legacy_node_tree",
            "threshold": threshold,
            "strength": strength,
            "size": size,
            "quality": quality,
        })
        print("[storm-comp] Configured legacy scene.node_tree FOG_GLOW glare.")
        return info

    except Exception as exc:
        print(f"[storm-comp] Warning: compositor setup skipped due to error: {exc}")
        info["error"] = str(exc)
        return info


# ---------------------------------------------------------------------------
# World shaders: daylight & moody Swedish summer thunderstorm
# ---------------------------------------------------------------------------

def setup_world_daylight(scene: bpy.types.Scene) -> None:
    """Clear Swedish summer daylight sky (MULTIPLE_SCATTERING) — Blender 5.3.1 safe."""
    world = bpy.data.worlds.get("SundsvallDaylight") or bpy.data.worlds.new("SundsvallDaylight")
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
    sky.sun_rotation = math.radians(128.0)
    sky.air_density = 1.15
    sky.aerosol_density = 0.9
    sky.ozone_density = 1.2

    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def setup_world_storm(
    scene: bpy.types.Scene,
    base_strength: float = 0.62,
) -> tuple[bpy.types.World, bpy.types.Node, bpy.types.Node]:
    """Build procedural dark blue-slate Swedish summer storm cloud world shader.

    Returns (world, background_node, flash_value_node) so lightning flashes can
    keyframe subtle sky-deck luminance and cool cyan-violet anvil glow.
    """
    world = bpy.data.worlds.get("SundsvallStormWorld") or bpy.data.worlds.new("SundsvallStormWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.name = "StormBackground"
    bg.inputs["Strength"].default_value = base_strength
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # World direction vector for dome projection
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    # Flatten Z slightly so cloud billows stretch horizontally across the sky dome
    comb_cloud = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(sep.outputs["X"], comb_cloud.inputs["X"])
    nt.links.new(sep.outputs["Y"], comb_cloud.inputs["Y"])
    z_stretch = nt.nodes.new("ShaderNodeMath")
    z_stretch.operation = "MULTIPLY"
    z_stretch.inputs[1].default_value = 3.4
    nt.links.new(sep.outputs["Z"], z_stretch.inputs[0])
    nt.links.new(z_stretch.outputs["Value"], comb_cloud.inputs["Z"])

    # Macro storm anvil billows
    noise_macro = nt.nodes.new("ShaderNodeTexNoise")
    noise_macro.inputs["Scale"].default_value = 2.5
    noise_macro.inputs["Detail"].default_value = 9.0
    noise_macro.inputs["Roughness"].default_value = 0.62
    noise_macro.inputs["Distortion"].default_value = 0.50
    nt.links.new(comb_cloud.outputs["Vector"], noise_macro.inputs["Vector"])

    # Secondary wispy turbulence layer
    noise_fine = nt.nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 8.2
    noise_fine.inputs["Detail"].default_value = 10.0
    noise_fine.inputs["Roughness"].default_value = 0.68
    nt.links.new(comb_cloud.outputs["Vector"], noise_fine.inputs["Vector"])

    # Blend cloud densities
    cloud_mix = nt.nodes.new("ShaderNodeMath")
    cloud_mix.operation = "MULTIPLY_ADD"
    cloud_mix.inputs[1].default_value = 0.64
    nt.links.new(noise_macro.outputs["Fac"], cloud_mix.inputs[0])
    fine_w = nt.nodes.new("ShaderNodeMath")
    fine_w.operation = "MULTIPLY"
    fine_w.inputs[1].default_value = 0.36
    nt.links.new(noise_fine.outputs["Fac"], fine_w.inputs[0])
    nt.links.new(fine_w.outputs["Value"], cloud_mix.inputs[2])

    # Dark indigo-charcoal to silver-slate cloud ramp
    cloud_ramp = nt.nodes.new("ShaderNodeValToRGB")
    elems = cloud_ramp.color_ramp.elements
    elems[0].position = 0.27
    elems[0].color = (0.010, 0.015, 0.032, 1.0)  # deep thunderhead underside
    elems[1].position = 0.77
    elems[1].color = (0.072, 0.104, 0.158, 1.0)  # silver-slate break
    e_mid = cloud_ramp.color_ramp.elements.new(0.51)
    e_mid.color = (0.026, 0.042, 0.078, 1.0)     # moody Swedish storm slate
    nt.links.new(cloud_mix.outputs["Value"], cloud_ramp.inputs["Fac"])

    # Horizon silver-blue break (Z around 0..0.24) so roofs & spires stay readable
    hor_ramp = nt.nodes.new("ShaderNodeValToRGB")
    hor_ramp.color_ramp.elements[0].position = 0.0
    hor_ramp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    hor_ramp.color_ramp.elements[1].position = 0.26
    hor_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["Z"], hor_ramp.inputs["Fac"])

    mix_horizon = nt.nodes.new("ShaderNodeMix")
    mix_horizon.data_type = "RGBA"
    mix_horizon.blend_type = "MIX"
    nt.links.new(hor_ramp.outputs["Color"], mix_horizon.inputs["Factor"])
    nt.links.new(cloud_ramp.outputs["Color"], mix_horizon.inputs["A"])
    mix_horizon.inputs["B"].default_value = (0.105, 0.148, 0.225, 1.0)

    # Below-horizon faint warm city bounce so lower hemisphere reflections look natural
    below_ramp = nt.nodes.new("ShaderNodeValToRGB")
    below_ramp.color_ramp.elements[0].position = -0.05
    below_ramp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    below_ramp.color_ramp.elements[1].position = 0.02
    below_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["Z"], below_ramp.inputs["Fac"])

    mix_ground = nt.nodes.new("ShaderNodeMix")
    mix_ground.data_type = "RGBA"
    mix_ground.blend_type = "MIX"
    nt.links.new(below_ramp.outputs["Color"], mix_ground.inputs["Factor"])
    nt.links.new(mix_horizon.outputs["Result"], mix_ground.inputs["A"])
    mix_ground.inputs["B"].default_value = (0.045, 0.033, 0.024, 1.0)

    # Lightning sheet-glow boost driven by keyframed FlashFactor node
    flash_val = nt.nodes.new("ShaderNodeValue")
    flash_val.name = "FlashFactor"
    flash_val.outputs[0].default_value = 0.0

    # Modulate flash glow by cloud breaks so anvil clouds light up internally
    flash_mod = nt.nodes.new("ShaderNodeMath")
    flash_mod.operation = "MULTIPLY"
    nt.links.new(flash_val.outputs[0], flash_mod.inputs[0])
    nt.links.new(noise_macro.outputs["Fac"], flash_mod.inputs[1])

    mix_flash = nt.nodes.new("ShaderNodeMix")
    mix_flash.data_type = "RGBA"
    mix_flash.blend_type = "ADD"
    nt.links.new(flash_mod.outputs["Value"], mix_flash.inputs["Factor"])
    nt.links.new(mix_ground.outputs["Result"], mix_flash.inputs["A"])
    mix_flash.inputs["B"].default_value = (0.56, 0.72, 1.0, 1.0)

    nt.links.new(mix_flash.outputs["Result"], bg.inputs["Color"])
    return world, bg, flash_val


# ---------------------------------------------------------------------------
# Practical 2700K streetlamp lights matching plaza_and_parks.py
# ---------------------------------------------------------------------------

def _get_lamp_uvs(align: dict[str, Any]) -> list[tuple[float, float]]:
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

    return [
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


def _build_streetlamp_lights(
    align: dict[str, Any],
    col: bpy.types.Collection,
    energy: float = 4200.0,
) -> list[bpy.types.Object]:
    created: list[bpy.types.Object] = []
    lamp_uvs = _get_lamp_uvs(align)
    for idx, (lu, lv) in enumerate(lamp_uvs):
        lx, ly = uv_to_xy(lu, lv, align)
        ldata = bpy.data.lights.new(f"Storm_LampLight_{idx:02d}", type="POINT")
        ldata.color = (1.0, 0.72, 0.36)  # ~2700K warm vintage sodium/incandescent glow
        ldata.energy = energy
        ldata.shadow_soft_size = 0.55
        lobj = bpy.data.objects.new(f"Storm_LampLight_{idx:02d}", ldata)
        lobj.location = (lx, ly, 5.25)
        link_obj(lobj, col)
        created.append(lobj)
    return created


# ---------------------------------------------------------------------------
# Multi-scale fractal branching 3D lightning arcs + dual plasma halo
# ---------------------------------------------------------------------------

def _fractal_subdivide(
    points: list[Vector],
    rng: random.Random,
    iterations: int,
    amplitude: float,
    decay: float = 0.54,
    pin_ends: bool = True,
) -> list[Vector]:
    """Midpoint-displacement fractal subdivision perpendicular to segment axis."""
    pts = [p.copy() for p in points]
    amp = amplitude
    for _ in range(iterations):
        nxt: list[Vector] = [pts[0]]
        n_seg = len(pts) - 1
        for i in range(n_seg):
            p0 = pts[i]
            p1 = pts[i + 1]
            mid = 0.5 * (p0 + p1)
            seg_vec = p1 - p0
            seg_len = seg_vec.length
            if seg_len > 1e-4:
                axis = seg_vec / seg_len
                ref = Vector((0.0, 0.0, 1.0)) if abs(axis.z) < 0.88 else Vector((1.0, 0.0, 0.0))
                u = ref.cross(axis).normalized()
                v = axis.cross(u).normalized()
                # Subtle endpoint envelope so cloud anchor & base stay disciplined
                if pin_ends:
                    t_mid = (i + 0.5) / max(1, n_seg)
                    env = 0.35 + 0.65 * math.sin(t_mid * math.pi)
                else:
                    env = 1.0
                jitter = (
                    u * rng.gauss(0.0, 0.55) + v * rng.gauss(0.0, 0.55)
                ) * (amp * env)
                mid += jitter
            nxt.append(mid)
            nxt.append(p1)
        pts = nxt
        amp *= decay
    return pts


def _add_polyline_tube(
    bm: bmesh.types.BMesh,
    uv_layer: Any,
    pts: list[Vector],
    radii: list[float],
    fades: list[float],
    segs: int = 6,
) -> None:
    """Extrude a tapered tubular polyline along pts with UV.x storing brightness fade."""
    if len(pts) < 2:
        return
    rings: list[list[bmesh.types.BMVert]] = []
    prev_x: Vector | None = None
    for idx, p in enumerate(pts):
        if idx == 0:
            tangent = pts[1] - pts[0]
        elif idx == len(pts) - 1:
            tangent = pts[-1] - pts[-2]
        else:
            tangent = pts[idx + 1] - pts[idx - 1]
        if tangent.length < 1e-5:
            tangent = Vector((0.0, 0.0, -1.0))
        else:
            tangent = tangent.normalized()

        # Parallel transport frame to avoid ribbon twisting
        if prev_x is None:
            ref = Vector((0.0, 0.0, 1.0)) if abs(tangent.z) < 0.88 else Vector((1.0, 0.0, 0.0))
            x_axis = ref.cross(tangent).normalized()
        else:
            proj = prev_x - tangent * prev_x.dot(tangent)
            if proj.length < 1e-5:
                ref = Vector((0.0, 0.0, 1.0)) if abs(tangent.z) < 0.88 else Vector((1.0, 0.0, 0.0))
                x_axis = ref.cross(tangent).normalized()
            else:
                x_axis = proj.normalized()
        y_axis = tangent.cross(x_axis).normalized()
        prev_x = x_axis

        r = max(0.005, float(radii[idx]))
        ring: list[bmesh.types.BMVert] = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            v_pos = p + (x_axis * math.cos(ang) + y_axis * math.sin(ang)) * r
            ring.append(bm.verts.new(v_pos))
        rings.append(ring)

    for idx in range(len(rings) - 1):
        r0 = rings[idx]
        r1 = rings[idx + 1]
        f0 = float(fades[idx])
        f1 = float(fades[idx + 1])
        for s in range(segs):
            sn = (s + 1) % segs
            face = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            uvs = ((f0, s / segs), (f0, (s + 1) / segs), (f1, (s + 1) / segs), (f1, s / segs))
            for loop, uv in zip(face.loops, uvs):
                loop[uv_layer].uv = uv


def _generate_bolt_branches(
    top_pos: tuple[float, float, float],
    bot_pos: tuple[float, float, float],
    seed: int,
    base_radius: float,
) -> list[tuple[list[Vector], list[float], list[float], int]]:
    """Build primary stepped leader + secondary & tertiary hair-thin forks.

    Returns list of (pts, radii, fades, segs).
    """
    rng = random.Random(seed)
    p_top = Vector(top_pos)
    p_bot = Vector(bot_pos)
    span = (p_top - p_bot).length

    # Coarse guide polyline with subtle doglegs
    guide: list[Vector] = [p_top]
    n_guide = 4
    for i in range(1, n_guide):
        t = i / n_guide
        pt = p_top.lerp(p_bot, t)
        env = math.sin(t * math.pi)
        pt += Vector((
            rng.uniform(-9.0, 9.0) * env,
            rng.uniform(-9.0, 9.0) * env,
            rng.uniform(-2.0, 2.0) * env,
        ))
        guide.append(pt)
    guide.append(p_bot)

    # 4 midpoint-displacement passes -> 64 crisp fractal segments along trunk
    trunk = _fractal_subdivide(
        guide, rng, iterations=4, amplitude=span * 0.065, decay=0.53, pin_ends=True
    )
    n_t = len(trunk)
    trunk_r = [base_radius * (1.0 - 0.58 * (i / (n_t - 1)) ** 0.85) for i in range(n_t)]
    # Top cloud entry fades softly in; bottom ridge tuck stays bright behind roofs
    trunk_fade = [
        min(1.0, (i / 5.0) * 0.85 + 0.15) if i < 5 else (1.0 - 0.12 * (i / (n_t - 1)))
        for i in range(n_t)
    ]

    branches: list[tuple[list[Vector], list[float], list[float], int]] = [
        (trunk, trunk_r, trunk_fade, 6)
    ]

    # Secondary forks (7-9) branching outward from upper/mid trunk
    n_secondary = rng.randint(7, 9)
    cand_indices = list(range(max(3, n_t // 10), int(n_t * 0.78)))
    fork_indices = sorted(rng.sample(cand_indices, k=min(n_secondary, len(cand_indices))))

    for fi in fork_indices:
        origin = trunk[fi].copy()
        t_pos = fi / (n_t - 1)
        parent_r = trunk_r[fi]
        # Branch mostly outward and downward with occasional dramatic horizontal anvil arc
        is_high_arc = t_pos < 0.35 and rng.random() < 0.35
        f_dir = Vector((
            rng.uniform(-1.0, 1.0),
            rng.uniform(-1.0, 1.0),
            rng.uniform(-0.35, -0.08) if is_high_arc else rng.uniform(-1.25, -0.45),
        )).normalized()
        f_len = rng.uniform(22.0, 44.0) * (1.0 - 0.42 * t_pos)
        f_end = origin + f_dir * f_len
        f_mid = origin.lerp(f_end, 0.5) + Vector((
            rng.uniform(-5.5, 5.5),
            rng.uniform(-5.5, 5.5),
            rng.uniform(-2.5, 1.5),
        ))
        sec_pts = _fractal_subdivide(
            [origin, f_mid, f_end],
            rng,
            iterations=3,
            amplitude=f_len * 0.12,
            decay=0.52,
            pin_ends=False,
        )
        ns = len(sec_pts)
        sec_r0 = parent_r * rng.uniform(0.38, 0.54)
        # Smoothly taper down to hair-thin tip
        sec_r = [sec_r0 * ((1.0 - i / (ns - 1)) ** 1.35) + 0.012 for i in range(ns)]
        sec_fade = [(1.0 - (i / (ns - 1)) ** 1.25) * 0.88 for i in range(ns)]
        branches.append((sec_pts, sec_r, sec_fade, 4))

        # Tertiary hair-thin sub-forks (1-2 per secondary fork)
        n_tert = rng.randint(1, 2)
        t_cands = list(range(2, max(3, ns - 4)))
        for ti in rng.sample(t_cands, k=min(n_tert, len(t_cands))):
            t_orig = sec_pts[ti].copy()
            t_dir = (f_dir + Vector((
                rng.uniform(-0.9, 0.9),
                rng.uniform(-0.9, 0.9),
                rng.uniform(-0.6, -0.1),
            ))).normalized()
            t_len = rng.uniform(8.0, 19.0)
            t_end = t_orig + t_dir * t_len
            tert_pts = _fractal_subdivide(
                [t_orig, t_end],
                rng,
                iterations=2,
                amplitude=t_len * 0.18,
                decay=0.52,
                pin_ends=False,
            )
            nt_pts = len(tert_pts)
            tr0 = max(0.016, sec_r[ti] * 0.52)
            tert_r = [tr0 * ((1.0 - i / (nt_pts - 1)) ** 1.4) + 0.007 for i in range(nt_pts)]
            tert_fade = [(1.0 - (i / (nt_pts - 1)) ** 1.15) * sec_fade[ti] * 0.78 for i in range(nt_pts)]
            branches.append((tert_pts, tert_r, tert_fade, 3))

    return branches


def _build_bolt_core_material(name: str) -> tuple[bpy.types.Material, bpy.types.Node]:
    """Hot white-blue inner plasma core shader modulated by UV.x tip fade."""
    mat = bpy.data.materials.new(f"Mat_{name}_Core")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    uv = nt.nodes.new("ShaderNodeUVMap")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])

    # Strength value node keyframed per flash
    strength_val = nt.nodes.new("ShaderNodeValue")
    strength_val.name = "BoltEmissionStrength"
    strength_val.outputs[0].default_value = 0.0

    # Multiply keyframed emission by tip fade (UV.x)
    em_mult = nt.nodes.new("ShaderNodeMath")
    em_mult.operation = "MULTIPLY"
    nt.links.new(strength_val.outputs[0], em_mult.inputs[0])
    nt.links.new(sep.outputs["X"], em_mult.inputs[1])

    em = nt.nodes.new("ShaderNodeEmission")
    em.name = "BoltEmission"
    em.inputs["Color"].default_value = (0.88, 0.94, 1.0, 1.0)
    nt.links.new(em_mult.outputs["Value"], em.inputs["Strength"])

    # Soft transparent dissolve at faint tips so hair-thin forks vanish organically
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    tip_ramp = nt.nodes.new("ShaderNodeMapRange")
    tip_ramp.inputs["From Min"].default_value = 0.02
    tip_ramp.inputs["From Max"].default_value = 0.35
    tip_ramp.inputs["To Min"].default_value = 0.0
    tip_ramp.inputs["To Max"].default_value = 1.0
    tip_ramp.clamp = True
    nt.links.new(sep.outputs["X"], tip_ramp.inputs["Value"])
    nt.links.new(tip_ramp.outputs["Result"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(em.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    return mat, strength_val


def _build_bolt_halo_material(name: str) -> tuple[bpy.types.Material, bpy.types.Node]:
    """Wider translucent cyan-violet ionized plasma sheath using Layer Weight falloff."""
    mat = bpy.data.materials.new(f"Mat_{name}_Halo")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    uv = nt.nodes.new("ShaderNodeUVMap")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])

    # Smooth edge fade so the halo shell has zero hard tube silhouettes
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.52

    inv_lw = nt.nodes.new("ShaderNodeMath")
    inv_lw.operation = "SUBTRACT"
    inv_lw.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], inv_lw.inputs[1])

    falloff = nt.nodes.new("ShaderNodeMath")
    falloff.operation = "POWER"
    falloff.inputs[1].default_value = 2.6
    nt.links.new(inv_lw.outputs["Value"], falloff.inputs[0])

    # Multiply radial falloff by tip fade (UV.x)
    alpha_mod = nt.nodes.new("ShaderNodeMath")
    alpha_mod.operation = "MULTIPLY"
    nt.links.new(falloff.outputs["Value"], alpha_mod.inputs[0])
    nt.links.new(sep.outputs["X"], alpha_mod.inputs[1])

    # Cyan inner halo shifting softly to electric violet near outer edges
    col_mix = nt.nodes.new("ShaderNodeMix")
    col_mix.data_type = "RGBA"
    col_mix.blend_type = "MIX"
    nt.links.new(lw.outputs["Facing"], col_mix.inputs["Factor"])
    col_mix.inputs["A"].default_value = (0.42, 0.72, 1.0, 1.0)
    col_mix.inputs["B"].default_value = (0.50, 0.34, 1.0, 1.0)

    strength_val = nt.nodes.new("ShaderNodeValue")
    strength_val.name = "HaloEmissionStrength"
    strength_val.outputs[0].default_value = 0.0

    em_mod = nt.nodes.new("ShaderNodeMath")
    em_mod.operation = "MULTIPLY"
    nt.links.new(strength_val.outputs[0], em_mod.inputs[0])
    nt.links.new(alpha_mod.outputs["Value"], em_mod.inputs[1])

    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(col_mix.outputs["Result"], em.inputs["Color"])
    nt.links.new(em_mod.outputs["Value"], em.inputs["Strength"])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(alpha_mod.outputs["Value"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(em.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    return mat, strength_val


def _build_lightning_bolt(
    name: str,
    top_pos: tuple[float, float, float],
    bot_pos: tuple[float, float, float],
    seed: int,
    col: bpy.types.Collection,
    base_radius: float = 0.32,
) -> tuple[bpy.types.Object, bpy.types.Node, bpy.types.Object, bpy.types.Node]:
    """Create dual-layer multi-scale fractal branching 3D sky lightning bolt.

    Returns (core_obj, core_strength_node, halo_obj, halo_strength_node).
    """
    branches = _generate_bolt_branches(top_pos, bot_pos, seed, base_radius)

    bm_core = bmesh.new()
    uv_core = bm_core.loops.layers.uv.new("UVMap")
    bm_halo = bmesh.new()
    uv_halo = bm_halo.loops.layers.uv.new("UVMap")

    for pts, radii, fades, segs in branches:
        _add_polyline_tube(bm_core, uv_core, pts, radii, fades, segs=segs)
        # Halo shell is ~3.8x wider than core, fading gracefully at outer edge
        halo_radii = [r * 3.8 for r in radii]
        halo_fades = [f * 0.72 for f in fades]
        _add_polyline_tube(bm_halo, uv_halo, pts, halo_radii, halo_fades, segs=max(4, segs))

    core_mat, core_strength = _build_bolt_core_material(name)
    halo_mat, halo_strength = _build_bolt_halo_material(name)

    core_obj = finalize_bmesh(bm_core, f"{name}_Core", core_mat, col, smooth=True)
    core_obj.visible_shadow = False

    halo_obj = finalize_bmesh(bm_halo, f"{name}_Halo", halo_mat, col, smooth=True)
    halo_obj.visible_shadow = False

    return core_obj, core_strength, halo_obj, halo_strength


def _build_cloud_glow_billboard(
    name: str,
    center: tuple[float, float, float],
    target_xy: tuple[float, float],
    radius: float,
    col: bpy.types.Collection,
) -> tuple[bpy.types.Object, bpy.types.Node]:
    """Soft procedural anvil-cloud glow billboard embedded where a bolt emerges."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    v0 = bm.verts.new((-radius, -radius, 0.0))
    v1 = bm.verts.new((radius, -radius, 0.0))
    v2 = bm.verts.new((radius, radius, 0.0))
    v3 = bm.verts.new((-radius, radius, 0.0))
    face = bm.faces.new((v0, v1, v2, v3))
    for loop, uv in zip(face.loops, ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))):
        loop[uv_layer].uv = uv

    mat = bpy.data.materials.new(f"Mat_{name}_CloudGlow")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tc = nt.nodes.new("ShaderNodeTexCoord")

    # Center UV at (0, 0) for QUADRATIC_SPHERE radial glow
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mapping.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    nt.links.new(tc.outputs["UV"], mapping.inputs["Vector"])

    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])

    # Soft cloud-wisp breakup so the glow feels trapped inside anvil clouds
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tc.outputs["UV"], noise.inputs["Vector"])

    mask = nt.nodes.new("ShaderNodeMath")
    mask.operation = "MULTIPLY"
    nt.links.new(grad.outputs["Fac"], mask.inputs[0])
    nt.links.new(noise.outputs["Fac"], mask.inputs[1])

    strength_val = nt.nodes.new("ShaderNodeValue")
    strength_val.name = "CloudGlowStrength"
    strength_val.outputs[0].default_value = 0.0

    em_mod = nt.nodes.new("ShaderNodeMath")
    em_mod.operation = "MULTIPLY"
    nt.links.new(strength_val.outputs[0], em_mod.inputs[0])
    nt.links.new(mask.outputs["Value"], em_mod.inputs[1])

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.58, 0.76, 1.0, 1.0)
    nt.links.new(em_mod.outputs["Value"], em.inputs["Strength"])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mask.outputs["Value"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(em.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    obj = finalize_bmesh(bm, f"{name}_CloudGlow", mat, col, smooth=False)
    obj.location = center
    look_dir = Vector((target_xy[0] - center[0], target_xy[1] - center[1], -28.0 - center[2]))
    if look_dir.length > 1e-4:
        obj.rotation_euler = look_dir.to_track_quat("Z", "Y").to_euler()
    obj.visible_shadow = False
    return obj, strength_val


# ---------------------------------------------------------------------------
# Animated falling rain streaks (4 staggered seamless looping volumes)
# ---------------------------------------------------------------------------

def _build_rain_material() -> bpy.types.Material:
    name = "Mat_StormRainStreak"
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.80, 0.88, 0.98, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.08
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.9
    bsdf.inputs["Coat Weight"].default_value = 0.85
    bsdf.inputs["Coat Roughness"].default_value = 0.05
    bsdf.inputs["Alpha"].default_value = 0.24
    # Subtle self-sheen so streaks stay legible in dark moody intervals
    bsdf.inputs["Emission Color"].default_value = (0.74, 0.84, 1.0, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.16
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


def _build_rain_streaks(
    center_xy: tuple[float, float],
    col: bpy.types.Collection,
    total_frames: int,
    fps: int,
    duration_s: float,
    radius: float = 56.0,
    volume_height: float = 38.0,
    streaks_per_layer: int = 440,
    n_layers: int = 4,
    slant_deg: float = 11.0,
) -> list[bpy.types.Object]:
    """Build 4 staggered looping rain volumes with slanted elongated streaks."""
    rain_mat = _build_rain_material()
    rng = random.Random(202607)
    cx, cy = center_xy
    slant_rad = math.radians(slant_deg)
    dx_slant = math.sin(slant_rad)
    dz_slant = math.cos(slant_rad)

    created: list[bpy.types.Object] = []
    fall_speed = 15.2  # m/s
    total_drop = fall_speed * duration_s
    cycles = max(1, round(total_drop / volume_height))
    frames_per_cycle = max(12, total_frames / cycles)

    for li in range(n_layers):
        bm = bmesh.new()
        for _ in range(streaks_per_layer):
            r = radius * math.sqrt(rng.random())
            th = rng.uniform(0.0, 2.0 * math.pi)
            sx = math.cos(th) * r
            sy = math.sin(th) * r
            sz = rng.uniform(0.0, volume_height)

            length = rng.uniform(1.15, 2.40)
            half_w = rng.uniform(0.011, 0.020)

            p0 = Vector((sx, sy, sz))
            p1 = Vector((sx + dx_slant * length, sy + dx_slant * 0.25 * length, sz + dz_slant * length))
            w1 = Vector((half_w, 0.0, 0.0))
            w2 = Vector((0.0, half_w, 0.0))
            for w in (w1, w2):
                v0 = bm.verts.new(p0 - w)
                v1 = bm.verts.new(p0 + w)
                v2 = bm.verts.new(p1 + w)
                v3 = bm.verts.new(p1 - w)
                bm.faces.new((v0, v1, v2, v3))

        obj = finalize_bmesh(bm, f"Storm_RainLayer_{li}", rain_mat, col, smooth=False)
        obj.visible_shadow = False

        phase = li / n_layers
        for cyc in range(cycles + 1):
            f_start = int(round(1 + (cyc - phase) * frames_per_cycle))
            f_end = int(round(f_start + frames_per_cycle))
            if f_end < 1 or f_start > total_frames + 1:
                continue
            x_drift = dx_slant * volume_height
            y_drift = dx_slant * 0.25 * volume_height
            if f_start >= 1:
                obj.location = (cx + x_drift * 0.5, cy + y_drift * 0.5, volume_height * 0.25)
                obj.keyframe_insert(data_path="location", frame=f_start)
            if f_end <= total_frames + int(frames_per_cycle):
                obj.location = (cx - x_drift * 0.5, cy - y_drift * 0.5, -volume_height * 0.75)
                obj.keyframe_insert(data_path="location", frame=f_end - 1)
        _set_interpolation(obj, "LINEAR")
        created.append(obj)

    return created


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def build_storm_atmosphere(
    scene: bpy.types.Scene,
    align: dict[str, Any],
    col: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    fps: int = 30,
    duration_s: float = 15.0,
    enable_compositor: bool = True,
) -> dict[str, Any]:
    """Configure moody storm world, animated fractal lightning arcs, plasma halos,
    anvil cloud glows, compositor Fog Glow glare, practical streetlamps, and rain.

    Returns metadata dict written to out/storm_metadata.json.
    """
    total_frames = max(1, int(round(duration_s * fps)))
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames

    # 1. Moody storm cloud world shader (deep indigo-slate so 2700K lamps & windows POP)
    base_bg_strength = 0.16
    world, bg_node, flash_val_node = setup_world_storm(scene, base_strength=base_bg_strength)

    # 2. Low cool overcast directional fill so building silhouettes stay readable
    overcast_data = bpy.data.lights.new("Storm_OvercastFill", type="SUN")
    overcast_data.color = (0.48, 0.64, 0.96)
    overcast_data.energy = 0.055
    overcast_data.angle = math.radians(48.0)
    overcast_obj = bpy.data.objects.new("Storm_OvercastFill", overcast_data)
    overcast_dir = Vector((-0.6, -0.4, 0.9)).normalized()
    overcast_obj.rotation_euler = (-overcast_dir).to_track_quat("-Z", "Y").to_euler()
    link_obj(overcast_obj, col)

    # 3. Practical 2700K warm streetlamp POINT lights at exact plaza_and_parks.py coords
    lamp_objs = _build_streetlamp_lights(align, col, energy=4400.0)

    # 4. Lightning directional SUN + overhead sky AREA light
    l_sun_data = bpy.data.lights.new("Storm_LightningSun", type="SUN")
    l_sun_data.color = (0.76, 0.88, 1.0)
    l_sun_data.energy = 0.0
    l_sun_data.angle = math.radians(2.8)
    l_sun_obj = bpy.data.objects.new("Storm_LightningSun", l_sun_data)
    flash_dir = Vector((-0.82, 0.34, 0.46)).normalized()
    l_sun_obj.rotation_euler = (-flash_dir).to_track_quat("-Z", "Y").to_euler()
    link_obj(l_sun_obj, col)

    statue_x, statue_y = float(align["statue_pos"][0]), float(align["statue_pos"][1])
    l_area_data = bpy.data.lights.new("Storm_LightningSkyArea", type="AREA")
    l_area_data.shape = "RECTANGLE"
    l_area_data.size = 150.0
    l_area_data.size_y = 150.0
    l_area_data.color = (0.70, 0.84, 1.0)
    l_area_data.energy = 0.0
    l_area_obj = bpy.data.objects.new("Storm_LightningSkyArea", l_area_data)
    l_area_obj.location = (statue_x - 16.0, statue_y - 8.0, 96.0)
    l_area_obj.rotation_euler = (0.0, 0.0, float(align.get("azimuth_rad", 0.0)))
    link_obj(l_area_obj, col)

    # 5. Optional Blender 5.3.1 compositor Fog Glow glare
    compositor_info = (
        setup_storm_compositor(scene) if enable_compositor else {"enabled": False}
    )

    # 6. Schedule 5 varied lightning events across 15.0 s (450 frames @ 30 fps)
    #    Every visible bolt's bottom (z = 6.0-7.5 m) sits strictly behind
    #    Stenstan roof ridges (14.5-20 m) so bottoms are never clipped mid-air.
    scale_t = duration_s / 15.0
    strikes: list[dict[str, Any]] = [
        {
            "name": "Storm_Bolt_01_Hirschska",
            "type": "mid_distance",
            "frame": max(2, int(round(52 * scale_t))),
            "strength": 0.76,
            "top": (-108.0, 28.0, 148.0),
            "bot": (-96.0, 19.0, 7.0),
            "seed": 101,
            "delay_s": 0.52,
            "pan": -0.52,
            "sun_dir": (-0.86, 0.24, 0.44),
            "has_bolt_mesh": True,
        },
        {
            "name": "Storm_Sheet_02_EastCloud",
            "type": "distant_sheet",
            "frame": max(4, int(round(142 * scale_t))),
            "strength": 0.52,
            "top": (88.0, 118.0, 152.0),
            "bot": (88.0, 118.0, 95.0),
            "seed": 202,
            "delay_s": 1.12,
            "pan": 0.58,
            "sun_dir": (0.56, 0.68, 0.46),
            "has_bolt_mesh": False,
        },
        {
            "name": "Storm_Bolt_03_Stadshuset_Hero",
            "type": "close_overhead",
            "frame": max(6, int(round(228 * scale_t))),
            "strength": 1.00,
            "top": (-52.0, -96.0, 142.0),
            "bot": (-36.0, -108.0, 6.0),
            "seed": 303,
            "delay_s": 0.14,
            "pan": -0.16,
            "sun_dir": (-0.44, -0.80, 0.42),
            "has_bolt_mesh": True,
        },
        {
            "name": "Storm_Bolt_04_Holmstromska",
            "type": "mid_distance",
            "frame": max(8, int(round(326 * scale_t))),
            "strength": 0.82,
            "top": (-12.0, 112.0, 150.0),
            "bot": (-6.0, 102.0, 7.5),
            "seed": 404,
            "delay_s": 0.64,
            "pan": 0.22,
            "sun_dir": (-0.22, 0.88, 0.42),
            "has_bolt_mesh": True,
        },
        {
            "name": "Storm_Sheet_05_SouthWest",
            "type": "distant_sheet",
            "frame": max(10, int(round(398 * scale_t))),
            "strength": 0.46,
            "top": (-125.0, -88.0, 156.0),
            "bot": (-125.0, -88.0, 102.0),
            "seed": 505,
            "delay_s": 0.92,
            "pan": -0.64,
            "sun_dir": (-0.74, -0.52, 0.42),
            "has_bolt_mesh": False,
        },
    ]

    for s in strikes:
        s["frame"] = max(2, min(total_frames - 10, int(s["frame"])))
        s["time_s"] = round((s["frame"] - 1) / float(fps), 4)

    # Multi-pulse envelopes tuned per strike type
    env_close = [
        (-1, 0.00),
        (0, 1.00),   # crisp primary return stroke
        (1, 0.68),
        (2, 0.14),   # brief drop before restrike
        (3, 0.92),   # fierce secondary restrike
        (4, 0.45),
        (6, 0.16),
        (9, 0.04),
        (12, 0.00),
    ]
    env_mid = [
        (-1, 0.00),
        (0, 1.00),
        (1, 0.58),
        (2, 0.16),
        (3, 0.78),
        (4, 0.34),
        (6, 0.10),
        (9, 0.00),
    ]
    env_sheet = [
        (-2, 0.00),
        (0, 0.52),
        (2, 0.92),
        (4, 1.00),
        (7, 0.48),
        (10, 0.18),
        (14, 0.00),
    ]

    # Anchor start and end frames at dark moody baseline
    for frame in (1, total_frames):
        l_sun_data.energy = 0.0
        l_sun_data.keyframe_insert(data_path="energy", frame=frame)
        l_area_data.energy = 0.0
        l_area_data.keyframe_insert(data_path="energy", frame=frame)
        bg_node.inputs["Strength"].default_value = base_bg_strength
        bg_node.inputs["Strength"].keyframe_insert(data_path="default_value", frame=frame)
        flash_val_node.outputs[0].default_value = 0.0
        flash_val_node.outputs[0].keyframe_insert(data_path="default_value", frame=frame)

    bolt_objs: list[bpy.types.Object] = []
    halo_objs: list[bpy.types.Object] = []
    cloud_glow_objs: list[bpy.types.Object] = []

    for s in strikes:
        f0 = s["frame"]
        st = float(s["strength"])
        s_type = s["type"]
        if s_type == "close_overhead":
            envelope = env_close
            win_end = 12
        elif s_type == "distant_sheet":
            envelope = env_sheet
            win_end = 14
        else:
            envelope = env_mid
            win_end = 9

        # Re-aim directional sun cleanly before strike
        sdir = Vector(s["sun_dir"]).normalized()
        l_sun_obj.rotation_euler = (-sdir).to_track_quat("-Z", "Y").to_euler()
        l_sun_obj.keyframe_insert(data_path="rotation_euler", frame=max(1, f0 - 2))
        l_sun_obj.keyframe_insert(data_path="rotation_euler", frame=min(total_frames, f0 + win_end))

        # Localized anvil-cloud point light at bolt origin
        top = s["top"]
        cg_ldata = bpy.data.lights.new(f"{s['name']}_AnvilLight", type="POINT")
        cg_ldata.color = (0.58, 0.76, 1.0)
        cg_ldata.energy = 0.0
        cg_ldata.shadow_soft_size = 18.0
        cg_lobj = bpy.data.objects.new(f"{s['name']}_AnvilLight", cg_ldata)
        cg_lobj.location = (top[0], top[1], top[2] - 8.0)
        link_obj(cg_lobj, col)

        # Procedural soft radial cloud-glow billboard embedded in the cloud deck
        glow_radius = 64.0 if s_type == "distant_sheet" else 42.0
        glow_obj, glow_strength = _build_cloud_glow_billboard(
            s["name"], (top[0], top[1], top[2] - 10.0), (statue_x, statue_y), glow_radius, col
        )
        cloud_glow_objs.append(glow_obj)
        _keyframe_hide_render(glow_obj, 1, True)
        _keyframe_hide_render(glow_obj, max(1, f0 - 3), True)
        _keyframe_hide_render(glow_obj, max(1, f0 - 1), False)
        _keyframe_hide_render(glow_obj, min(total_frames, f0 + win_end), False)
        _keyframe_hide_render(glow_obj, min(total_frames, f0 + win_end + 1), True)
        _keyframe_hide_render(glow_obj, total_frames, True)

        glow_strength.outputs[0].default_value = 0.0
        glow_strength.outputs[0].keyframe_insert(data_path="default_value", frame=1)
        glow_strength.outputs[0].keyframe_insert(data_path="default_value", frame=total_frames)
        cg_ldata.energy = 0.0
        cg_ldata.keyframe_insert(data_path="energy", frame=1)
        cg_ldata.keyframe_insert(data_path="energy", frame=total_frames)

        # Dual-layer fractal bolt geometry for visible strikes only
        core_obj = halo_obj = core_strength = halo_strength = None
        if s.get("has_bolt_mesh", True):
            base_r = 0.34 if s_type == "close_overhead" else 0.27
            core_obj, core_strength, halo_obj, halo_strength = _build_lightning_bolt(
                s["name"], s["top"], s["bot"], s["seed"], col, base_radius=base_r
            )
            bolt_objs.append(core_obj)
            halo_objs.append(halo_obj)
            for b_obj in (core_obj, halo_obj):
                _keyframe_hide_render(b_obj, 1, True)
                _keyframe_hide_render(b_obj, max(1, f0 - 1), True)
                _keyframe_hide_render(b_obj, f0, False)
                _keyframe_hide_render(b_obj, min(total_frames, f0 + 5), False)
                _keyframe_hide_render(b_obj, min(total_frames, f0 + 6), True)
                _keyframe_hide_render(b_obj, total_frames, True)
            for s_node in (core_strength, halo_strength):
                s_node.outputs[0].default_value = 0.0
                s_node.outputs[0].keyframe_insert(data_path="default_value", frame=1)
                s_node.outputs[0].keyframe_insert(data_path="default_value", frame=total_frames)

        # Keyframe light + world + bolt + cloud-glow envelope
        for off, rel in envelope:
            ff = f0 + off
            if ff < 1 or ff > total_frames:
                continue
            lvl = st * rel

            # Sun & sky illumination scaled organically by strike type
            if s_type == "distant_sheet":
                l_sun_data.energy = 1.15 * lvl
                l_area_data.energy = 26000.0 * lvl
                bg_boost = 0.56 * lvl
                flash_boost = 0.62 * lvl
                anvil_energy = 320000.0 * lvl
                glow_em = 8.5 * lvl
            elif s_type == "close_overhead":
                l_sun_data.energy = 3.8 * lvl
                l_area_data.energy = 52000.0 * lvl
                bg_boost = 0.78 * lvl
                flash_boost = 0.64 * lvl
                anvil_energy = 380000.0 * lvl
                glow_em = 14.0 * lvl
            else:
                l_sun_data.energy = 2.8 * lvl
                l_area_data.energy = 38000.0 * lvl
                bg_boost = 0.62 * lvl
                flash_boost = 0.52 * lvl
                anvil_energy = 240000.0 * lvl
                glow_em = 10.5 * lvl

            l_sun_data.keyframe_insert(data_path="energy", frame=ff)
            l_area_data.keyframe_insert(data_path="energy", frame=ff)
            bg_node.inputs["Strength"].default_value = base_bg_strength + bg_boost
            bg_node.inputs["Strength"].keyframe_insert(data_path="default_value", frame=ff)
            flash_val_node.outputs[0].default_value = flash_boost
            flash_val_node.outputs[0].keyframe_insert(data_path="default_value", frame=ff)

            cg_ldata.energy = anvil_energy
            cg_ldata.keyframe_insert(data_path="energy", frame=ff)
            glow_strength.outputs[0].default_value = glow_em
            glow_strength.outputs[0].keyframe_insert(data_path="default_value", frame=ff)

            if core_strength is not None and halo_strength is not None:
                active = off in (0, 1, 2, 3, 4, 5)
                core_strength.outputs[0].default_value = (118.0 * lvl) if active else 0.0
                halo_strength.outputs[0].default_value = (24.0 * lvl) if active else 0.0
                core_strength.outputs[0].keyframe_insert(data_path="default_value", frame=ff)
                halo_strength.outputs[0].keyframe_insert(data_path="default_value", frame=ff)

        _set_interpolation(cg_ldata, "LINEAR")
        _set_interpolation(glow_obj.data.materials[0].node_tree, "LINEAR")
        if core_obj is not None and halo_obj is not None:
            _set_interpolation(core_obj.data.materials[0].node_tree, "LINEAR")
            _set_interpolation(halo_obj.data.materials[0].node_tree, "LINEAR")

    _set_interpolation(l_sun_data, "LINEAR")
    _set_interpolation(l_sun_obj, "CONSTANT")
    _set_interpolation(l_area_data, "LINEAR")
    _set_interpolation(world.node_tree, "LINEAR")

    # 7. Animated falling rain streaks around statue / plaza
    rain_objs = _build_rain_streaks(
        center_xy=(statue_x, statue_y),
        col=col,
        total_frames=total_frames,
        fps=fps,
        duration_s=duration_s,
    )

    # 8. Animate RainTime puddle ripple Value nodes across plaza/asphalt materials
    rain_time_mats: list[str] = []
    for key, mat in mats.items():
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        node = mat.node_tree.nodes.get("RainTime")
        if node is not None and node.type == "VALUE":
            node.outputs[0].default_value = 0.0
            node.outputs[0].keyframe_insert(data_path="default_value", frame=1)
            node.outputs[0].default_value = float(duration_s)
            node.outputs[0].keyframe_insert(data_path="default_value", frame=total_frames)
            _set_interpolation(mat.node_tree, "LINEAR")
            rain_time_mats.append(key)

    flash_frames = [s["frame"] for s in strikes]
    flash_times_s = [s["time_s"] for s in strikes]
    peak_strike = max(strikes, key=lambda x: x["strength"])

    meta: dict[str, Any] = {
        "fps": fps,
        "duration_s": duration_s,
        "total_frames": total_frames,
        "flash_frames": flash_frames,
        "flash_times_s": flash_times_s,
        "peak_flash_frame": peak_strike["frame"],
        "peak_flash_time_s": peak_strike["time_s"],
        "strikes": strikes,
        "lamp_light_count": len(lamp_objs),
        "bolt_count": len(bolt_objs),
        "halo_count": len(halo_objs),
        "cloud_glow_count": len(cloud_glow_objs),
        "rain_layer_count": len(rain_objs),
        "rain_time_materials": rain_time_mats,
        "base_world_strength": base_bg_strength,
        "compositor": compositor_info,
    }

    out_dir = Path(__file__).resolve().parent.parent / "out"
    if out_dir.is_dir():
        (out_dir / "storm_metadata.json").write_text(
            json.dumps(meta, indent=2), encoding="utf-8"
        )

    return meta
