"""Physically-based architectural glass and selective warm-room window shaders.

Upgrades ``glass_dark`` and ``glass_warm`` in-place (preserving exact
``bpy.types.Material`` object references) and adds ``glass_shop_clear`` for
3D recessed storefront vitrines.

Designed for Blender 5.3.1 Cycles with AgX color management:
- Uses ``ShaderNodeMix`` (``data_type="RGBA"`` / ``"FLOAT"``), never legacy MixRGB.
- Uses exact Blender 5.x ``ShaderNodeBsdfPrincipled`` socket names.
"""

from __future__ import annotations

import bpy

# Sundsvall Stora Torget rotated street-grid azimuth (radians, from gis_alignment.json).
_PLAZA_AZIMUTH_RAD = -0.234961

# Typical Sundsvall Stenstan facade bay spacing (meters).
_WINDOW_BAY_WIDTH_M = 2.45
_WINDOW_FLOOR_HEIGHT_M = 3.55
_WINDOW_Z_OFFSET_M = 1.15


def _ensure_node_tree(mat: bpy.types.Material) -> bpy.types.NodeTree:
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return nt


def _make_historic_glass_normal(
    nt: bpy.types.NodeTree,
    pos_socket: bpy.types.NodeSocket,
    strength: float = 0.026,
    scale: float = 1.8,
) -> bpy.types.NodeSocket:
    """Create subtle drawn-glass optical waviness normal output."""
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.35, 1.35, 1.05)
    nt.links.new(pos_socket, mapping.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 2.5
    noise.inputs["Roughness"].default_value = 0.45
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.035
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    return bump.outputs["Normal"]


def _make_plaza_coords(
    nt: bpy.types.NodeTree,
    pos_socket: bpy.types.NodeSocket,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Rotate world Position into the plaza grid and return ``(horiz, z, rotated_vec)``.

    ``horiz = u + v`` steps uniformly by 1.0 m/m along both East/West and
    North/South orthogonal facades in the ``-13.4623 deg`` plaza frame.
    """
    rot = nt.nodes.new("ShaderNodeVectorRotate")
    rot.rotation_type = "Z_AXIS"
    rot.inputs["Angle"].default_value = -_PLAZA_AZIMUTH_RAD
    nt.links.new(pos_socket, rot.inputs["Vector"])

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(rot.outputs["Vector"], sep.inputs["Vector"])

    add_uv = nt.nodes.new("ShaderNodeMath")
    add_uv.operation = "ADD"
    nt.links.new(sep.outputs["X"], add_uv.inputs[0])
    nt.links.new(sep.outputs["Y"], add_uv.inputs[1])
    return add_uv.outputs["Value"], sep.outputs["Z"], rot.outputs["Vector"]


def _build_dark_glass_tree(
    mat: bpy.types.Material,
    storm_mode: bool = False,
) -> None:
    """Physically-based reflective dark architectural glass over recessed interiors."""
    nt = _ensure_node_tree(mat)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    pos = geom.outputs["Position"]
    horiz, z_coord, rot_vec = _make_plaza_coords(nt, pos)

    # Subtle interior depth / sheer curtain luminance variation (kept very dark).
    curtain_map = nt.nodes.new("ShaderNodeMapping")
    curtain_map.inputs["Scale"].default_value = (1.6, 1.6, 0.55)
    nt.links.new(rot_vec, curtain_map.inputs["Vector"])

    curtain_noise = nt.nodes.new("ShaderNodeTexNoise")
    curtain_noise.inputs["Scale"].default_value = 1.9
    curtain_noise.inputs["Detail"].default_value = 3.0
    curtain_noise.inputs["Roughness"].default_value = 0.55
    nt.links.new(curtain_map.outputs["Vector"], curtain_noise.inputs["Vector"])

    # Gentle vertical pleat bands to suggest faint drapes behind dark panes.
    pleat_wave = nt.nodes.new("ShaderNodeTexWave")
    pleat_wave.wave_type = "BANDS"
    pleat_wave.bands_direction = "X"
    pleat_wave.inputs["Scale"].default_value = 4.2
    pleat_wave.inputs["Distortion"].default_value = 1.4
    pleat_wave.inputs["Detail"].default_value = 1.5
    comb_pleat = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(horiz, comb_pleat.inputs["X"])
    nt.links.new(z_coord, comb_pleat.inputs["Y"])
    nt.links.new(comb_pleat.outputs["Vector"], pleat_wave.inputs["Vector"])

    curtain_mix = nt.nodes.new("ShaderNodeMix")
    curtain_mix.data_type = "FLOAT"
    curtain_mix.inputs["Factor"].default_value = 0.28
    nt.links.new(curtain_noise.outputs["Fac"], curtain_mix.inputs["A"])
    nt.links.new(pleat_wave.outputs["Fac"], curtain_mix.inputs["B"])

    # Dark slate-blue / charcoal cavity (0.015 - 0.035 range).
    base_mix = nt.nodes.new("ShaderNodeMix")
    base_mix.data_type = "RGBA"
    base_mix.inputs["A"].default_value = (0.013, 0.019, 0.029, 1.0)
    base_mix.inputs["B"].default_value = (0.026, 0.031, 0.042, 1.0)
    nt.links.new(curtain_mix.outputs["Result"], base_mix.inputs["Factor"])
    nt.links.new(base_mix.outputs["Result"], bsdf.inputs["Base Color"])

    # Low roughness with subtle variation so sky, lamps & lightning reflect crisply.
    rough_noise = nt.nodes.new("ShaderNodeTexNoise")
    rough_noise.inputs["Scale"].default_value = 3.2
    rough_noise.inputs["Detail"].default_value = 2.0
    nt.links.new(pos, rough_noise.inputs["Vector"])

    rough_range = nt.nodes.new("ShaderNodeMapRange")
    rough_range.clamp = True
    rough_range.inputs["From Min"].default_value = 0.25
    rough_range.inputs["From Max"].default_value = 0.75
    rough_range.inputs["To Min"].default_value = 0.028 if storm_mode else 0.035
    rough_range.inputs["To Max"].default_value = 0.058 if storm_mode else 0.070
    nt.links.new(rough_noise.outputs["Fac"], rough_range.inputs["Value"])
    nt.links.new(rough_range.outputs["Result"], bsdf.inputs["Roughness"])

    # Crisp architectural dielectric Fresnel glass + clearcoat top layer.
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.52
    bsdf.inputs["Specular IOR Level"].default_value = 0.72
    bsdf.inputs["Coat Weight"].default_value = 0.94 if storm_mode else 0.90
    bsdf.inputs["Coat Roughness"].default_value = 0.022 if storm_mode else 0.035
    bsdf.inputs["Emission Strength"].default_value = 0.0

    normal_out = _make_historic_glass_normal(nt, pos, strength=0.026, scale=1.8)
    nt.links.new(normal_out, bsdf.inputs["Normal"])

    mat.diffuse_color = (0.025, 0.032, 0.046, 1.0)
    mat.roughness = 0.04


def _build_warm_glass_tree(
    mat: bpy.types.Material,
    storm_mode: bool = False,
) -> None:
    """Selective per-window-cell warm interior shader with reflective glass coat.

    Only ~35% of window cells are warmly lit in ``storm_mode=True`` (~13% in
    daylight mode). Unlit cells match ``glass_dark``. Lit cells show 2700K-3200K
    color temperature variation, vertical falloff, and subtle curtain edge framing.
    """
    nt = _ensure_node_tree(mat)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    pos = geom.outputs["Position"]
    horiz, z_coord, rot_vec = _make_plaza_coords(nt, pos)

    # Shift Z so cell boundaries align cleanly with typical Sundsvall floor bands.
    z_shift = nt.nodes.new("ShaderNodeMath")
    z_shift.operation = "SUBTRACT"
    z_shift.inputs[1].default_value = _WINDOW_Z_OFFSET_M
    nt.links.new(z_coord, z_shift.inputs[0])

    # Normalized bay coordinates (u_cell, v_cell).
    u_scaled = nt.nodes.new("ShaderNodeMath")
    u_scaled.operation = "DIVIDE"
    u_scaled.inputs[1].default_value = _WINDOW_BAY_WIDTH_M
    nt.links.new(horiz, u_scaled.inputs[0])

    v_scaled = nt.nodes.new("ShaderNodeMath")
    v_scaled.operation = "DIVIDE"
    v_scaled.inputs[1].default_value = _WINDOW_FLOOR_HEIGHT_M
    nt.links.new(z_shift.outputs["Value"], v_scaled.inputs[0])

    # Integer cell IDs for deterministic per-window randomness.
    cell_x = nt.nodes.new("ShaderNodeMath")
    cell_x.operation = "FLOOR"
    nt.links.new(u_scaled.outputs["Value"], cell_x.inputs[0])

    cell_y = nt.nodes.new("ShaderNodeMath")
    cell_y.operation = "FLOOR"
    nt.links.new(v_scaled.outputs["Value"], cell_y.inputs[0])

    cell_vec = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(cell_x.outputs["Value"], cell_vec.inputs["X"])
    nt.links.new(cell_y.outputs["Value"], cell_vec.inputs["Y"])

    wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "2D"
    nt.links.new(cell_vec.outputs["Vector"], wn.inputs["Vector"])

    # Separate RGB channels from WhiteNoise Color for independent room attributes.
    wn_rgb = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(wn.outputs["Color"], wn_rgb.inputs["Color"])

    # Occupancy mask: ~40% lit in storm_mode, ~13% lit in daylight mode.
    lit_threshold = 0.60 if storm_mode else 0.87
    is_lit = nt.nodes.new("ShaderNodeMath")
    is_lit.operation = "GREATER_THAN"
    is_lit.inputs[1].default_value = lit_threshold
    nt.links.new(wn.outputs["Value"], is_lit.inputs[0])

    # Intra-cell fractional coordinates [0, 1].
    frac_x = nt.nodes.new("ShaderNodeMath")
    frac_x.operation = "FRACT"
    nt.links.new(u_scaled.outputs["Value"], frac_x.inputs[0])

    frac_z = nt.nodes.new("ShaderNodeMath")
    frac_z.operation = "FRACT"
    nt.links.new(v_scaled.outputs["Value"], frac_z.inputs[0])

    # Vertical falloff: brighter lower/middle room, darker upper ceiling / blind.
    blind_drop = nt.nodes.new("ShaderNodeMapRange")
    blind_drop.clamp = True
    blind_drop.inputs["From Min"].default_value = 0.0
    blind_drop.inputs["From Max"].default_value = 1.0
    blind_drop.inputs["To Min"].default_value = 0.62
    blind_drop.inputs["To Max"].default_value = 0.90
    nt.links.new(wn_rgb.outputs["Blue"], blind_drop.inputs["Value"])

    vert_falloff = nt.nodes.new("ShaderNodeMapRange")
    vert_falloff.clamp = True
    vert_falloff.inputs["From Min"].default_value = 0.10
    vert_falloff.inputs["From Max"].default_value = 0.95
    vert_falloff.inputs["To Min"].default_value = 1.0
    vert_falloff.inputs["To Max"].default_value = 0.30
    nt.links.new(frac_z.outputs["Value"], vert_falloff.inputs["Value"])

    # Upper roller-blind shadow band.
    blind_sub = nt.nodes.new("ShaderNodeMath")
    blind_sub.operation = "SUBTRACT"
    nt.links.new(blind_drop.outputs["Result"], blind_sub.inputs[0])
    nt.links.new(frac_z.outputs["Value"], blind_sub.inputs[1])

    blind_mask = nt.nodes.new("ShaderNodeMapRange")
    blind_mask.clamp = True
    blind_mask.inputs["From Min"].default_value = -0.06
    blind_mask.inputs["From Max"].default_value = 0.06
    blind_mask.inputs["To Min"].default_value = 0.28
    blind_mask.inputs["To Max"].default_value = 1.0
    nt.links.new(blind_sub.outputs["Value"], blind_mask.inputs["Value"])

    vert_total = nt.nodes.new("ShaderNodeMath")
    vert_total.operation = "MULTIPLY"
    nt.links.new(vert_falloff.outputs["Result"], vert_total.inputs[0])
    nt.links.new(blind_mask.outputs["Result"], vert_total.inputs[1])

    # Horizontal curtain / reveal edge framing (so lit rooms don't glow flush to mullions).
    cx_off = nt.nodes.new("ShaderNodeMath")
    cx_off.operation = "SUBTRACT"
    cx_off.inputs[1].default_value = 0.5
    nt.links.new(frac_x.outputs["Value"], cx_off.inputs[0])

    cx_abs = nt.nodes.new("ShaderNodeMath")
    cx_abs.operation = "ABSOLUTE"
    nt.links.new(cx_off.outputs["Value"], cx_abs.inputs[0])

    curtain_edge = nt.nodes.new("ShaderNodeMapRange")
    curtain_edge.clamp = True
    curtain_edge.inputs["From Min"].default_value = 0.28
    curtain_edge.inputs["From Max"].default_value = 0.49
    curtain_edge.inputs["To Min"].default_value = 1.0
    curtain_edge.inputs["To Max"].default_value = 0.42
    nt.links.new(cx_abs.outputs["Value"], curtain_edge.inputs["Value"])

    # Subtle interior texture (furniture / sheer drape breakup).
    int_map = nt.nodes.new("ShaderNodeMapping")
    int_map.inputs["Scale"].default_value = (1.9, 1.9, 1.1)
    nt.links.new(rot_vec, int_map.inputs["Vector"])

    int_noise = nt.nodes.new("ShaderNodeTexNoise")
    int_noise.inputs["Scale"].default_value = 2.6
    int_noise.inputs["Detail"].default_value = 3.0
    int_noise.inputs["Roughness"].default_value = 0.55
    nt.links.new(int_map.outputs["Vector"], int_noise.inputs["Vector"])

    int_var = nt.nodes.new("ShaderNodeMapRange")
    int_var.clamp = True
    int_var.inputs["From Min"].default_value = 0.2
    int_var.inputs["From Max"].default_value = 0.8
    int_var.inputs["To Min"].default_value = 0.72
    int_var.inputs["To Max"].default_value = 1.12
    nt.links.new(int_noise.outputs["Fac"], int_var.inputs["Value"])

    # Combine spatial interior modulation.
    mod_hv = nt.nodes.new("ShaderNodeMath")
    mod_hv.operation = "MULTIPLY"
    nt.links.new(vert_total.outputs["Value"], mod_hv.inputs[0])
    nt.links.new(curtain_edge.outputs["Result"], mod_hv.inputs[1])

    mod_all = nt.nodes.new("ShaderNodeMath")
    mod_all.operation = "MULTIPLY"
    nt.links.new(mod_hv.outputs["Value"], mod_all.inputs[0])
    nt.links.new(int_var.outputs["Result"], mod_all.inputs[1])

    # Per-room brightness variation (2700K cozy dim lamp vs warm lit salon).
    room_gain = nt.nodes.new("ShaderNodeMapRange")
    room_gain.clamp = True
    room_gain.inputs["From Min"].default_value = 0.0
    room_gain.inputs["From Max"].default_value = 1.0
    room_gain.inputs["To Min"].default_value = 3.8 if storm_mode else 0.60
    room_gain.inputs["To Max"].default_value = 6.8 if storm_mode else 1.25
    nt.links.new(wn_rgb.outputs["Green"], room_gain.inputs["Value"])

    em_lit = nt.nodes.new("ShaderNodeMath")
    em_lit.operation = "MULTIPLY"
    nt.links.new(mod_all.outputs["Value"], em_lit.inputs[0])
    nt.links.new(room_gain.outputs["Result"], em_lit.inputs[1])

    em_final = nt.nodes.new("ShaderNodeMath")
    em_final.operation = "MULTIPLY"
    nt.links.new(em_lit.outputs["Value"], em_final.inputs[0])
    nt.links.new(is_lit.outputs["Value"], em_final.inputs[1])

    # 2700K (deep warm amber-gold) to 3200K (soft warm halogen) per cell.
    temp_mix = nt.nodes.new("ShaderNodeMix")
    temp_mix.data_type = "RGBA"
    temp_mix.inputs["A"].default_value = (1.00, 0.56, 0.22, 1.0)  # ~2700K
    temp_mix.inputs["B"].default_value = (1.00, 0.75, 0.44, 1.0)  # ~3200K
    nt.links.new(wn_rgb.outputs["Red"], temp_mix.inputs["Factor"])

    # Slightly darker recessed tint on the Base Color for lit vs unlit cells.
    base_dark_mix = nt.nodes.new("ShaderNodeMix")
    base_dark_mix.data_type = "RGBA"
    base_dark_mix.inputs["A"].default_value = (0.014, 0.020, 0.030, 1.0)
    base_dark_mix.inputs["B"].default_value = (0.024, 0.030, 0.041, 1.0)
    nt.links.new(int_noise.outputs["Fac"], base_dark_mix.inputs["Factor"])

    base_final = nt.nodes.new("ShaderNodeMix")
    base_final.data_type = "RGBA"
    base_final.inputs["B"].default_value = (0.11, 0.075, 0.042, 1.0)
    nt.links.new(is_lit.outputs["Value"], base_final.inputs["Factor"])
    nt.links.new(base_dark_mix.outputs["Result"], base_final.inputs["A"])
    nt.links.new(base_final.outputs["Result"], bsdf.inputs["Base Color"])

    nt.links.new(temp_mix.outputs["Result"], bsdf.inputs["Emission Color"])
    nt.links.new(em_final.outputs["Value"], bsdf.inputs["Emission Strength"])

    # Crisp glass reflection layer over BOTH dark and warmly lit interior cells.
    rough_noise = nt.nodes.new("ShaderNodeTexNoise")
    rough_noise.inputs["Scale"].default_value = 3.0
    rough_noise.inputs["Detail"].default_value = 2.0
    nt.links.new(pos, rough_noise.inputs["Vector"])

    rough_range = nt.nodes.new("ShaderNodeMapRange")
    rough_range.clamp = True
    rough_range.inputs["From Min"].default_value = 0.25
    rough_range.inputs["From Max"].default_value = 0.75
    rough_range.inputs["To Min"].default_value = 0.028 if storm_mode else 0.036
    rough_range.inputs["To Max"].default_value = 0.056 if storm_mode else 0.068
    nt.links.new(rough_noise.outputs["Fac"], rough_range.inputs["Value"])
    nt.links.new(rough_range.outputs["Result"], bsdf.inputs["Roughness"])

    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.52
    bsdf.inputs["Specular IOR Level"].default_value = 0.72
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.025 if storm_mode else 0.032

    normal_out = _make_historic_glass_normal(nt, pos, strength=0.024, scale=1.7)
    nt.links.new(normal_out, bsdf.inputs["Normal"])

    mat.diffuse_color = (0.28, 0.20, 0.12, 1.0)
    mat.roughness = 0.04


def _build_shop_clear_glass_tree(
    mat: bpy.types.Material,
    storm_mode: bool = False,
) -> None:
    """Clear low-iron reflective storefront glass with zero shadow blocking.

    Mixes ``Transparent BSDF`` and ``Glossy BSDF`` via Fresnel so 3D shop
    interiors remain crystal clear while catching storm/lamp/lightning reflections.
    Shadow rays pass straight through so interior warm lights illuminate wet granite.
    """
    nt = _ensure_node_tree(mat)
    out = nt.nodes.new("ShaderNodeOutputMaterial")

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    normal_out = _make_historic_glass_normal(nt, geom.outputs["Position"], strength=0.015, scale=1.4)

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    glossy = nt.nodes.new("ShaderNodeBsdfGlossy")
    glossy.inputs["Color"].default_value = (0.94, 0.97, 1.0, 1.0)
    glossy.inputs["Roughness"].default_value = 0.024 if storm_mode else 0.032
    nt.links.new(normal_out, glossy.inputs["Normal"])

    # Gentle Fresnel reflectivity: clear straight-on, crisp reflections at grazing angles.
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.15 if storm_mode else 0.12
    nt.links.new(normal_out, lw.inputs["Normal"])

    fresnel_clamp = nt.nodes.new("ShaderNodeMapRange")
    fresnel_clamp.clamp = True
    fresnel_clamp.inputs["From Min"].default_value = 0.0
    fresnel_clamp.inputs["From Max"].default_value = 1.0
    fresnel_clamp.inputs["To Min"].default_value = 0.08 if storm_mode else 0.06
    fresnel_clamp.inputs["To Max"].default_value = 0.88
    nt.links.new(lw.outputs["Fresnel"], fresnel_clamp.inputs["Value"])

    glass_mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(fresnel_clamp.outputs["Result"], glass_mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], glass_mix.inputs[1])
    nt.links.new(glossy.outputs["BSDF"], glass_mix.inputs[2])

    # Transparent to shadow rays so interior 2700K lights spill freely onto pavement.
    lp = nt.nodes.new("ShaderNodeLightPath")
    shadow_mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], shadow_mix.inputs["Fac"])
    nt.links.new(glass_mix.outputs["Shader"], shadow_mix.inputs[1])
    nt.links.new(transp.outputs["BSDF"], shadow_mix.inputs[2])

    nt.links.new(shadow_mix.outputs["Shader"], out.inputs["Surface"])

    mat.diffuse_color = (0.76, 0.84, 0.90, 0.22)
    mat.roughness = 0.03


def upgrade_window_materials(
    mats: dict[str, bpy.types.Material],
    storm_mode: bool = False,
) -> dict[str, bpy.types.Material]:
    """Upgrade ``glass_dark`` and ``glass_warm`` in-place and add ``glass_shop_clear``.

    Preserves the exact ``bpy.types.Material`` object identity for existing keys
    so objects already referencing them immediately inherit the upgraded node trees.
    """
    glass_dark = mats.get("glass_dark")
    if glass_dark is None:
        glass_dark = bpy.data.materials.get("Mat_GlassDark") or bpy.data.materials.new("Mat_GlassDark")
        mats["glass_dark"] = glass_dark
    _build_dark_glass_tree(glass_dark, storm_mode=storm_mode)

    glass_warm = mats.get("glass_warm")
    if glass_warm is None:
        glass_warm = bpy.data.materials.get("Mat_GlassWarm") or bpy.data.materials.new("Mat_GlassWarm")
        mats["glass_warm"] = glass_warm
    _build_warm_glass_tree(glass_warm, storm_mode=storm_mode)

    glass_shop_clear = mats.get("glass_shop_clear")
    if glass_shop_clear is None:
        glass_shop_clear = bpy.data.materials.get("Mat_GlassShopClear") or bpy.data.materials.new("Mat_GlassShopClear")
        mats["glass_shop_clear"] = glass_shop_clear
    _build_shop_clear_glass_tree(glass_shop_clear, storm_mode=storm_mode)

    return mats
