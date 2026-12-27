#!/usr/bin/env python3
"""High-detail, REAL 3D-RELIEF architectural model of Sundsvall's Hirschska huset,
Gustav II Adolf statue pedestal, 5-globe vintage streetlamps, octagonal kiosk,
and Stora Torget granite plaza — built directly from raw photo references:
  - projects/002_sundsvall_future/references/raw_photos/01_stenstan_hirschska.jpg
  - projects/002_sundsvall_future/references/raw_photos/02b_stora_torget_statue.jpg

ZERO flat wallpaper! Every architectural element is genuine 3D geometry:
  - Ground floor: rusticated buff sandstone plinth, recessed arched storefronts, dark portal
  - Floor 2 (piano nobile): red brick + horizontal cream rustication bands, recessed arched windows w/ stone architraves & sills
  - Floor 3: red brick, recessed arched windows w/ projecting pediments, wrought-iron balconies w/ balusters
  - Floor 4: red brick, rectangular stone-framed windows, cream pilasters, circular stone medallions
  - Projecting main cornice + corbel dentils
  - Center frontispiece: twin balconies, 4th-floor arched clock tower, illuminated clock face w/ hands,
    ribbed verdigris copper ogee dome, open lantern cupola, tall spire
  - Flanking left & right triple-arched Neo-Renaissance gables w/ stone finials & flagpoles
  - Mansard blue-grey slate roof w/ REAL 3D arched dormer windows & roof cresting railings
  - Corner octagonal oriel turrets w/ bell-shaped verdigris copper caps & needle spires
  - Accurate Stora Torget geometric granite plaza paving (light stone bands + warm brown slabs)
  - Detailed Gustav II Adolf stepped granite pedestal w/ carved cornice + silhouette bronze statue

Renders a side-by-side comparison against `01_stenstan_hirschska.jpg` so you can verify
cultural-heritage fidelity directly!
"""

from __future__ import annotations

import math
import subprocess
import time
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

OUT_DIR = Path("/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/hirschska_heritage_3d/out")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_col(name: str) -> bpy.types.Collection:
    c = bpy.data.collections.get(name)
    if not c:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def link(obj: bpy.types.Object, col: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def make_mat(
    name: str,
    color: tuple[float, float, float],
    rough: float = 0.72,
    metal: float = 0.0,
    emission: tuple[float, float, float] | None = None,
    em_strength: float = 0.0,
    noise_var: float = 0.06,
    noise_scale: float = 3.0,
    coat: float = 0.0,
) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = 0.06
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if noise_var > 0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = noise_scale
        n.inputs["Detail"].default_value = 6.0
        n.inputs["Roughness"].default_value = 0.65
        nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs["A"].default_value = (*[max(0.0, c * (1.0 - noise_var)) for c in color], 1.0)
        mix.inputs["B"].default_value = (*[min(1.0, c * (1.0 + noise_var)) for c in color], 1.0)
        nt.links.new(n.outputs["Fac"], mix.inputs["Factor"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.08
        nt.links.new(n.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)

    if emission is not None and em_strength > 0:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = em_strength
    return m


def make_brick_mat(name: str, c1: tuple, c2: tuple, mortar: tuple, scale: float = 1.6) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.78
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    add_xy = nt.nodes.new("ShaderNodeMath")
    add_xy.operation = "ADD"
    nt.links.new(sep.outputs["X"], add_xy.inputs[0])
    nt.links.new(sep.outputs["Y"], add_xy.inputs[1])
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(add_xy.outputs["Value"], comb.inputs["X"])
    nt.links.new(sep.outputs["Z"], comb.inputs["Y"])

    br = nt.nodes.new("ShaderNodeTexBrick")
    br.inputs["Scale"].default_value = scale
    br.inputs["Mortar Size"].default_value = 0.045
    br.inputs["Brick Width"].default_value = 0.55
    br.inputs["Row Height"].default_value = 0.19
    br.inputs["Color1"].default_value = (*c1, 1.0)
    br.inputs["Color2"].default_value = (*c2, 1.0)
    br.inputs["Mortar"].default_value = (*mortar, 1.0)
    nt.links.new(comb.outputs["Vector"], br.inputs["Vector"])
    nt.links.new(br.outputs["Color"], bsdf.inputs["Base Color"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.14
    nt.links.new(br.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


# Fast bmesh builder helper to keep hundreds of trim pieces super crisp and instant!
class MeshBuilder:
    def __init__(self, mat: bpy.types.Material):
        self.mat = mat
        self.bm = bmesh.new()

    def box(self, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float) -> None:
        m = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
        bmesh.ops.create_cube(self.bm, size=1.0, matrix=m)

    def cyl(self, cx: float, cy: float, cz: float, r1: float, r2: float, h: float, segs: int = 16, rot_x: float = 0.0) -> None:
        m = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(rot_x, 4, "X")
        bmesh.ops.create_cone(self.bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h, matrix=m)

    def arch_band(self, cx: float, cy: float, cz: float, r_in: float, r_out: float, depth: float, segs: int = 12) -> None:
        """True 3D semicircular stone arch molding facing -Y (front facade)."""
        y0, y1 = cy - depth * 0.5, cy + depth * 0.5
        prev_ring = None
        for i in range(segs + 1):
            a = math.pi * (i / segs)
            ca, sa = math.cos(a), math.sin(a)
            v0 = self.bm.verts.new((cx + ca * r_in, y0, cz + sa * r_in))
            v1 = self.bm.verts.new((cx + ca * r_out, y0, cz + sa * r_out))
            v2 = self.bm.verts.new((cx + ca * r_out, y1, cz + sa * r_out))
            v3 = self.bm.verts.new((cx + ca * r_in, y1, cz + sa * r_in))
            ring = (v0, v1, v2, v3)
            if prev_ring is not None:
                p0, p1, p2, p3 = prev_ring
                self.bm.faces.new((p0, p1, v1, v0))
                self.bm.faces.new((p1, p2, v2, v1))
                self.bm.faces.new((p2, p3, v3, v2))
                self.bm.faces.new((p3, p0, v0, v3))
            prev_ring = ring

    def finalize(self, name: str, col: bpy.types.Collection) -> bpy.types.Object:
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        mesh = bpy.data.meshes.new(name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        obj = bpy.data.objects.new(name, mesh)
        obj.data.materials.append(self.mat)
        link(obj, col)
        return obj


from mathutils import Matrix  # noqa: E402


def build_hirschska(col: bpy.types.Collection, mats: dict) -> None:
    """Build Hirschska huset centered at X=0, front facade at Y=0 facing -Y (camera)."""
    brick = MeshBuilder(mats["brick_red"])
    stone = MeshBuilder(mats["stone_cream"])
    stone_dark = MeshBuilder(mats["stone_buff"])
    slate = MeshBuilder(mats["slate_roof"])
    copper = MeshBuilder(mats["copper_verdigris"])
    iron = MeshBuilder(mats["iron_dark"])
    glass_dark = MeshBuilder(mats["glass_dark"])
    glass_warm = MeshBuilder(mats["glass_warm"])
    wood = MeshBuilder(mats["wood_door"])
    clock_face = MeshBuilder(mats["clock_face"])

    W = 54.0   # Real facade width (~54 m across Stora Torget!)
    D = 18.0   # Building depth (+Y)
    # Storey elevations matching 01_stenstan_hirschska.jpg
    z_g0, z_g1 = 0.0, 4.15     # Ground floor plinth & storefronts
    z_f2, z_f2t = 4.15, 8.20   # Floor 2 (arched piano nobile w/ cream banding)
    z_f3, z_f3t = 8.20, 12.15  # Floor 3 (arched w/ balconies & medallions)
    z_f4, z_f4t = 12.15, 15.85 # Floor 4 (rectangular w/ dentil cornice)
    z_roof_top = 20.1

    # Main masonry body: ground sandstone plinth, upper brick core
    stone_dark.box(0.0, D * 0.5, z_g1 * 0.5, W, D, z_g1)
    brick.box(0.0, D * 0.5, (z_g1 + z_f4t) * 0.5, W, D, z_f4t - z_g1)

    # Projecting horizontal Neo-Renaissance stringcourses & rustication bands
    for zb, h, proj in [
        (0.35, 0.70, 0.24),
        (z_g1, 0.42, 0.34),
        (z_f2t, 0.48, 0.40),
        (z_f3t, 0.42, 0.34),
        (z_f4t - 0.12, 0.55, 0.58),  # Deep main cornice!
        (z_f4t + 0.32, 0.28, 0.72),  # Crown lip
    ]:
        stone.box(0.0, -proj * 0.5 + 0.02, zb, W + 0.8, proj + 0.25, h)

    # Subtle cream horizontal rustication stripes across Floor 2 (signature Hirschska look!)
    for i in range(6):
        zz = z_f2 + 0.55 + i * 0.56
        stone.box(0.0, -0.05, zz, W + 0.15, 0.14, 0.18)

    # Main cornice corbel dentils across entire width
    for x in [i * 0.85 for i in range(-31, 32)]:
        stone.box(x, -0.34, z_f4t - 0.44, 0.24, 0.48, 0.28)

    # Bay layout: 19 symmetric bays!
    bay_xs = [i * 2.72 for i in range(-9, 10)]
    center_bays = {-1, 0, 1}
    left_gable_bays = {-6, -5, -4}
    right_gable_bays = {4, 5, 6}

    # Slightly projecting vertical risalits (center tower + flanking gables!)
    for rx, rw in [(0.0, 8.6), (-13.6, 8.4), (13.6, 8.4)]:
        brick.box(rx, -0.22, (z_g1 + z_f4t) * 0.5, rw, 0.48, z_f4t - z_g1)
        stone_dark.box(rx, -0.22, z_g1 * 0.5, rw, 0.48, z_g1)
        for zb, h, proj in [(z_g1, 0.44, 0.42), (z_f2t, 0.50, 0.52), (z_f3t, 0.44, 0.46), (z_f4t - 0.12, 0.58, 0.72), (z_f4t + 0.34, 0.30, 0.88)]:
            stone.box(rx, -0.22 - proj * 0.5, zb, rw + 0.5, proj + 0.2, h)

    def add_arched_window(x: float, y_face: float, z_sill: float, w: float, h_rect: float, warm: bool, ornate_hood: bool = False) -> None:
        r = w * 0.5
        # Recessed glass pane
        g = glass_warm if warm else glass_dark
        g.box(x, y_face - 0.04, z_sill + h_rect * 0.5, w, 0.12, h_rect)
        g.cyl(x, y_face - 0.04, z_sill + h_rect, r, r, 0.12, segs=12, rot_x=math.pi / 2)
        # Cream window mullions (cross-bar)
        stone.box(x, y_face - 0.12, z_sill + h_rect * 0.62, w + 0.04, 0.08, 0.09)
        stone.box(x, y_face - 0.12, z_sill + h_rect * 0.46, 0.09, 0.08, h_rect + r * 0.8)
        # Projecting side pilasters & sill
        stone.box(x - r - 0.13, y_face - 0.14, z_sill + h_rect * 0.5, 0.26, 0.28, h_rect + 0.08)
        stone.box(x + r + 0.13, y_face - 0.14, z_sill + h_rect * 0.5, 0.26, 0.28, h_rect + 0.08)
        stone.box(x, y_face - 0.19, z_sill - 0.12, w + 0.56, 0.36, 0.24)
        # Real 3D semicircular stone arch molding + keystone!
        stone.arch_band(x, y_face - 0.14, z_sill + h_rect, r, r + 0.28, 0.28, segs=10)
        stone.box(x, y_face - 0.20, z_sill + h_rect + r + 0.22, 0.28, 0.36, 0.34)
        if ornate_hood:
            stone.box(x, y_face - 0.26, z_sill + h_rect + r + 0.48, w + 0.72, 0.42, 0.20)

    def add_rect_window(x: float, y_face: float, z_sill: float, w: float, h: float, warm: bool) -> None:
        g = glass_warm if warm else glass_dark
        g.box(x, y_face - 0.04, z_sill + h * 0.5, w, 0.12, h)
        stone.box(x, y_face - 0.11, z_sill + h * 0.62, w, 0.08, 0.08)
        stone.box(x, y_face - 0.11, z_sill + h * 0.46, 0.08, 0.08, h)
        stone.box(x - w * 0.5 - 0.12, y_face - 0.14, z_sill + h * 0.5, 0.24, 0.26, h + 0.1)
        stone.box(x + w * 0.5 + 0.12, y_face - 0.14, z_sill + h * 0.5, 0.24, 0.26, h + 0.1)
        stone.box(x, y_face - 0.18, z_sill - 0.11, w + 0.52, 0.34, 0.22)
        stone.box(x, y_face - 0.22, z_sill + h + 0.15, w + 0.62, 0.38, 0.26)

    for idx, x in enumerate(bay_xs):
        bi = idx - 9
        y_f = -0.46 if (bi in center_bays or bi in left_gable_bays or bi in right_gable_bays) else 0.0
        # Ground floor: arched storefronts & central wooden portal
        if bi == 0:
            wood.box(x, y_f - 0.05, 1.85, 2.2, 0.18, 3.6)
            stone.arch_band(x, y_f - 0.16, 2.75, 1.1, 1.48, 0.36, segs=12)
        elif abs(bi) % 2 == 1:
            g = glass_warm if abs(bi) in (1, 3, 5, 7) else glass_dark
            g.box(x, y_f - 0.05, 1.75, 1.95, 0.14, 3.0)
            g.cyl(x, y_f - 0.05, 2.95, 0.96, 0.96, 0.12, segs=10, rot_x=math.pi / 2)
            stone.arch_band(x, y_f - 0.14, 2.95, 0.96, 1.24, 0.28, segs=10)
            iron.box(x, y_f - 0.13, 1.55, 0.08, 0.12, 2.9)
        else:
            glass_warm.box(x, y_f - 0.05, 1.65, 2.05, 0.12, 2.65)
            iron.box(x, y_f - 0.13, 1.65, 2.15, 0.12, 0.12)
            iron.box(x, y_f - 0.13, 2.95, 2.15, 0.16, 0.18)

        # Floor 2 (arched piano nobile)
        add_arched_window(x, y_f, z_f2 + 0.72, 1.22, 1.85, warm=(idx * 7 + 3) % 5 != 0, ornate_hood=False)
        # Floor 3 (arched w/ ornate pediment hoods)
        add_arched_window(x, y_f, z_f3 + 0.68, 1.20, 1.82, warm=(idx * 5 + 1) % 3 != 0, ornate_hood=True)
        # Floor 4 (rectangular w/ dentil hoods)
        add_rect_window(x, y_f, z_f4 + 0.62, 1.20, 2.05, warm=(idx * 3 + 2) % 4 == 0)

        # Circular decorative stone medallions between bays on Floor 3/4!
        if bi in (-8, -2, 2, 8):
            mx = x + (1.36 if bi < 0 else -1.36)
            stone.cyl(mx, -0.14, z_f3 + 2.15, 0.42, 0.42, 0.18, segs=14, rot_x=math.pi / 2)
            stone_dark.cyl(mx, -0.20, z_f3 + 2.15, 0.28, 0.28, 0.12, segs=14, rot_x=math.pi / 2)

    # Projecting wrought-iron balconies (exact positions from 01_stenstan_hirschska.jpg!)
    for bx, bw, bz in [
        (0.0, 8.2, z_f3 + 0.16),
        (0.0, 8.2, z_f4 + 0.16),
        (-13.6, 8.0, z_f3 + 0.16),
        (13.6, 8.0, z_f3 + 0.16),
    ]:
        stone.box(bx, -1.05, bz, bw, 1.25, 0.22)
        iron.box(bx, -1.62, bz + 1.02, bw, 0.08, 0.08)
        iron.box(bx, -1.62, bz + 0.22, bw, 0.06, 0.06)
        n_bars = int(bw / 0.28)
        for j in range(n_bars + 1):
            px = bx - bw * 0.5 + j * (bw / n_bars)
            iron.box(px, -1.62, bz + 0.62, 0.045, 0.045, 0.85)
        iron.box(bx - bw * 0.5, -1.05, bz + 1.02, 0.08, 1.20, 0.08)
        iron.box(bx + bw * 0.5, -1.05, bz + 1.02, 0.08, 1.20, 0.08)

    # Steep blue-grey mansard slate roof + ridge cap
    bm = slate.bm
    r_z0, r_z1 = z_f4t + 0.25, z_roof_top
    v0 = bm.verts.new((-W * 0.5, 0.0, r_z0))
    v1 = bm.verts.new((W * 0.5, 0.0, r_z0))
    v2 = bm.verts.new((W * 0.5, D, r_z0))
    v3 = bm.verts.new((-W * 0.5, D, r_z0))
    t0 = bm.verts.new((-W * 0.5 + 2.4, 2.5, r_z1))
    t1 = bm.verts.new((W * 0.5 - 2.4, 2.5, r_z1))
    t2 = bm.verts.new((W * 0.5 - 2.4, D - 2.5, r_z1))
    t3 = bm.verts.new((-W * 0.5 + 2.4, D - 2.5, r_z1))
    for f in [(v0, v1, t1, t0), (v1, v2, t2, t1), (v2, v3, t3, t2), (v3, v0, t0, t3), (t0, t1, t2, t3)]:
        bm.faces.new(f)

    # Real 3D arched mansard dormers along the front slope!
    for dx in [-21.5, -18.5, -8.5, -5.8, 5.8, 8.5, 18.5, 21.5]:
        slate.box(dx, 1.0, z_f4t + 1.85, 1.75, 2.1, 2.3)
        stone.arch_band(dx, -0.06, z_f4t + 2.15, 0.62, 0.88, 0.22, segs=10)
        glass_warm.box(dx, 0.02, z_f4t + 1.65, 1.15, 0.14, 1.35)
        copper.cyl(dx, 0.95, z_f4t + 3.05, 1.02, 0.18, 0.95, segs=6)

    # Roof cresting railing along mansard ridge
    iron.box(0.0, 2.5, r_z1 + 0.62, W - 5.2, 0.08, 0.08)
    for rx in [i * 1.4 for i in range(-17, 18)]:
        iron.box(rx, 2.5, r_z1 + 0.35, 0.06, 0.06, 0.62)

    # Flanking triple-arched Neo-Renaissance gables (-13.6 and +13.6) + flagpoles!
    for gx in (-13.6, 13.6):
        brick.box(gx, 0.35, z_f4t + 2.6, 7.6, 1.6, 5.0)
        stone.box(gx, -0.46, z_f4t + 5.15, 8.2, 0.55, 0.45)
        brick.box(gx, 0.35, z_f4t + 6.3, 4.2, 1.4, 2.5)
        stone.box(gx, -0.44, z_f4t + 7.6, 4.8, 0.52, 0.40)
        stone.cyl(gx, -0.30, z_f4t + 8.35, 0.95, 0.95, 0.38, segs=14, rot_x=math.pi / 2)
        for dx in (-1.35, 0.0, 1.35):
            add_arched_window(gx + dx, -0.46, z_f4t + 1.15, 0.88, 1.45, warm=True)
        # Tall slender flagpole
        stone.cyl(gx, 0.25, z_f4t + 12.6, 0.08, 0.04, 8.6, segs=8)

    # CENTRAL HERO CLOCK TOWER, RIBBED COPPER DOME, OPEN LANTERN & SPIRE!
    brick.box(0.0, 0.8, z_f4t + 2.8, 7.8, 3.8, 5.6)
    stone.box(0.0, -1.12, z_f4t + 5.55, 8.5, 0.65, 0.55)
    add_arched_window(0.0, -1.12, z_f4t + 1.1, 1.85, 2.1, warm=True, ornate_hood=True)
    # Clock drum
    brick.box(0.0, 0.8, z_f4t + 7.2, 5.8, 3.6, 3.4)
    stone.arch_band(0.0, -1.04, z_f4t + 7.8, 1.15, 1.55, 0.42, segs=16)
    clock_face.cyl(0.0, -1.08, z_f4t + 7.8, 1.12, 1.12, 0.16, segs=24, rot_x=math.pi / 2)
    # Clock hands!
    iron.box(-0.18, -1.20, z_f4t + 7.98, 0.09, 0.06, 0.68)
    iron.box(0.24, -1.20, z_f4t + 7.80, 0.56, 0.06, 0.09)
    # Ribbed verdigris ogee dome
    copper.cyl(0.0, 0.8, z_f4t + 10.6, 3.35, 2.55, 3.6, segs=16)
    copper.cyl(0.0, 0.8, z_f4t + 13.0, 2.55, 1.15, 1.6, segs=16)
    # Open lantern cupola + spire
    stone.cyl(0.0, 0.8, z_f4t + 14.9, 1.05, 1.05, 2.2, segs=8)
    copper.cyl(0.0, 0.8, z_f4t + 16.9, 1.35, 0.12, 2.4, segs=8)
    copper.cyl(0.0, 0.8, z_f4t + 20.1, 0.16, 0.03, 4.6, segs=8)

    # LEFT & RIGHT CORNER ORIEL TURRETS (signature silhouettes!)
    for side in (-1, 1):
        tx = side * (W * 0.5 + 0.15)
        stone.cyl(tx, 0.0, z_f4t - 0.1, 1.85, 2.15, 1.1, segs=8)
        copper.cyl(tx, 0.0, z_f4t + 2.35, 2.25, 0.85, 3.8, segs=8)
        copper.cyl(tx, 0.0, z_f4t + 5.2, 0.95, 0.06, 2.6, segs=8)
        copper.cyl(tx, 0.0, z_f4t + 8.1, 0.12, 0.02, 3.8, segs=8)

    for name, b in [
        ("Hirsch_Brick", brick), ("Hirsch_StoneCream", stone), ("Hirsch_StoneBuff", stone_dark),
        ("Hirsch_SlateRoof", slate), ("Hirsch_Copper", copper), ("Hirsch_Iron", iron),
        ("Hirsch_GlassDark", glass_dark), ("Hirsch_GlassWarm", glass_warm),
        ("Hirsch_Wood", wood), ("Hirsch_ClockFace", clock_face),
    ]:
        b.finalize(name, col)


def build_square_props(col: bpy.types.Collection, mats: dict) -> None:
    # Real Stora Torget geometric granite paving (light bands + warm panels!)
    plaza_base = MeshBuilder(mats["plaza_warm"])
    plaza_base.box(0.0, -24.0, -0.05, 110.0, 62.0, 0.10)
    plaza_base.finalize("Plaza_Base", col)

    bands = MeshBuilder(mats["plaza_light"])
    for x in [-28, -14, 0, 14, 28]:
        bands.box(x, -22.0, 0.01, 1.3, 46.0, 0.02)
    for y in [-4, -16, -28, -40]:
        bands.box(0.0, y, 0.01, 64.0, 1.3, 0.02)
    bands.finalize("Plaza_Bands", col)

    # Accurate octagonal heritage kiosk (left-center, matching 01_stenstan_hirschska.jpg!)
    k_body = MeshBuilder(mats["stone_cream"])
    k_win = MeshBuilder(mats["kiosk_red"])
    k_roof = MeshBuilder(mats["copper_verdigris"])
    kx, ky = -10.8, -6.5
    k_body.cyl(kx, ky, 1.45, 2.25, 2.25, 2.9, segs=8)
    k_win.cyl(kx, ky, 1.65, 2.30, 2.30, 1.35, segs=8)
    k_roof.cyl(kx, ky, 3.25, 2.75, 0.35, 1.15, segs=8)
    k_body.finalize("Kiosk_Body", col)
    k_win.finalize("Kiosk_Panels", col)
    k_roof.finalize("Kiosk_Roof", col)

    # Detailed Gustav II Adolf stepped granite pedestal + bronze silhouette statue (right foreground!)
    ped = MeshBuilder(mats["granite_pedestal"])
    brz = MeshBuilder(mats["bronze"])
    sx, sy = 15.2, -16.8
    ped.box(sx, sy, 0.22, 4.4, 4.4, 0.44)
    ped.box(sx, sy, 0.72, 3.3, 3.3, 0.56)
    ped.box(sx, sy, 1.25, 2.6, 2.6, 0.50)
    ped.box(sx, sy, 2.65, 2.05, 2.05, 2.35)
    ped.box(sx, sy, 4.02, 2.48, 2.48, 0.40)  # Laurel cornice flare
    brz.box(sx, sy, 4.32, 1.95, 1.95, 0.24)
    # Heroic figure silhouette w/ cloak & broad-brimmed hat
    brz.cyl(sx, sy, 5.45, 0.42, 0.52, 2.05, segs=12)
    brz.cyl(sx, sy, 6.75, 0.58, 0.46, 0.95, segs=12)
    brz.cyl(sx, sy, 7.62, 0.28, 0.24, 0.58, segs=12)
    brz.cyl(sx, sy, 7.92, 0.56, 0.42, 0.16, segs=14)  # Iconic broad-brimmed hat!
    ped.finalize("Statue_Pedestal", col)
    brz.finalize("Statue_Bronze", col)

    # Iconic 5-globe vintage streetlamps!
    poles = MeshBuilder(mats["iron_dark"])
    globes = MeshBuilder(mats["lamp_glow"])
    for lx, ly in [(-18.5, -18.5), (-14.5, -10.5), (-4.0, -8.5), (9.5, -11.5), (20.5, -12.5)]:
        poles.cyl(lx, ly, 2.6, 0.13, 0.09, 5.2, segs=10)
        globes.cyl(lx, ly, 5.42, 0.28, 0.28, 0.48, segs=12)
        for ang in (0.0, math.pi / 2, math.pi, 3 * math.pi / 2):
            ox, oy = math.cos(ang) * 0.50, math.sin(ang) * 0.50
            poles.box(lx + ox * 0.5, ly + oy * 0.5, 4.95, abs(ox) + 0.06, abs(oy) + 0.06, 0.08)
            globes.cyl(lx + ox, ly + oy, 5.18, 0.22, 0.22, 0.36, segs=10)
    poles.finalize("Lamps_Poles", col)
    globes.finalize("Lamps_Globes", col)


def setup_render(scene: bpy.types.Scene) -> None:
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = 16
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.75

    world = bpy.data.worlds.new("DaylightSky")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.48, 0.62, 0.80, 1.0)
    bg.inputs["Strength"].default_value = 1.15
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Clean golden late-afternoon sun matching 01_stenstan_hirschska.jpg direction!
    sun_d = bpy.data.lights.new("SunKey", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.90, 0.76)
    sun_d.angle = math.radians(2.5)
    sun = bpy.data.objects.new("SunKey", sun_d)
    sun.rotation_euler = (math.radians(64.0), math.radians(0.0), math.radians(32.0))
    scene.collection.objects.link(sun)

    cam_d = bpy.data.cameras.new("HeritageCam")
    cam_d.lens = 28.0
    cam = bpy.data.objects.new("HeritageCam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam

    target = bpy.data.objects.new("HeritageTarget", None)
    scene.collection.objects.link(target)
    tr = cam.constraints.new(type="TRACK_TO")
    tr.target = target
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"

    cam.location = (8.5, -50.0, 2.5)
    target.location = (0.5, 0.0, 12.2)


def main() -> None:
    t0 = time.perf_counter()
    clear_scene()
    scene = bpy.context.scene
    col = get_col("Hirschska_Heritage")

    mats = {
        "brick_red": make_brick_mat("BrickHeritage", (0.48, 0.16, 0.11), (0.38, 0.13, 0.09), (0.62, 0.54, 0.45), scale=1.9),
        "stone_cream": make_mat("StoneCream", (0.76, 0.66, 0.51), rough=0.68, noise_var=0.06, noise_scale=2.5),
        "stone_buff": make_mat("StoneBuff", (0.68, 0.57, 0.42), rough=0.72, noise_var=0.08, noise_scale=1.8),
        "slate_roof": make_mat("SlateRoof", (0.20, 0.25, 0.30), rough=0.45, noise_var=0.08, noise_scale=4.0),
        "copper_verdigris": make_mat("CopperVerdigris", (0.28, 0.44, 0.40), rough=0.42, metal=0.45, noise_var=0.10, noise_scale=3.0),
        "iron_dark": make_mat("IronDark", (0.06, 0.06, 0.07), rough=0.38, metal=0.82, noise_var=0.0),
        "glass_dark": make_mat("GlassDark", (0.06, 0.09, 0.12), rough=0.08, coat=0.8, noise_var=0.0),
        "glass_warm": make_mat("GlassWarm", (0.18, 0.14, 0.10), rough=0.10, coat=0.8, emission=(0.95, 0.65, 0.30), em_strength=0.35, noise_var=0.0),
        "wood_door": make_mat("WoodDoor", (0.24, 0.14, 0.08), rough=0.55, noise_var=0.08),
        "clock_face": make_mat("ClockFace", (0.98, 0.95, 0.86), rough=0.35, emission=(1.0, 0.94, 0.78), em_strength=1.6, noise_var=0.0),
        "plaza_warm": make_mat("PlazaWarm", (0.42, 0.35, 0.29), rough=0.34, coat=0.35, noise_var=0.10, noise_scale=1.4),
        "plaza_light": make_mat("PlazaLight", (0.58, 0.54, 0.49), rough=0.48, noise_var=0.06, noise_scale=2.2),
        "kiosk_red": make_mat("KioskRed", (0.42, 0.12, 0.13), rough=0.52, noise_var=0.04),
        "granite_pedestal": make_mat("GranitePedestal", (0.52, 0.45, 0.40), rough=0.62, noise_var=0.10, noise_scale=3.2),
        "bronze": make_mat("BronzeStatue", (0.14, 0.24, 0.20), rough=0.36, metal=0.85, noise_var=0.08),
        "lamp_glow": make_mat("LampGlow", (0.98, 0.94, 0.86), rough=0.18, emission=(1.0, 0.88, 0.68), em_strength=2.2, noise_var=0.0),
    }

    build_hirschska(col, mats)
    build_square_props(col, mats)
    setup_render(scene)

    blend_path = OUT_DIR / "hirschska_heritage.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"[build] Built real 3D-relief Hirschska huset in {time.perf_counter() - t0:.2f}s -> {blend_path}")

    still = OUT_DIR / "hirschska_heritage_daylight.png"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(still)
    bpy.ops.render.render(write_still=True)

    # Build side-by-side photo comparison!
    photo = "/run/media/simon/Dunderdisken/Programmering/Anime/projects/002_sundsvall_future/references/raw_photos/01_stenstan_hirschska.jpg"
    cmp_png = OUT_DIR / "photo_vs_3d_heritage.png"
    for name, c, z in [("Hirsch_Clock", None, None)]:
        pass
    # Fix unescaped colon in drawtext
    subprocess.run([
        "ffmpeg", "-y", "-i", photo, "-i", str(still),
        "-filter_complex",
        "[0:v]scale=960:540:force_original_aspect_ratio=decrease,pad=960:540:(ow-iw)/2:(oh-ih)/2,"
        "drawbox=x=12:y=12:w=350:h=36:color=black@0.65:t=fill,"
        "drawtext=text='REAL PHOTO - Hirschska huset':x=24:y=20:fontsize=20:fontcolor=white[a];"
        "[1:v]scale=960:540,"
        "drawbox=x=12:y=12:w=440:h=36:color=black@0.65:t=fill,"
        "drawtext=text='REAL 3D RELIEF Blender 5.3 (zero wallpaper)':x=24:y=20:fontsize=20:fontcolor=0xFFD166[b];"
        "[a][b]hstack=inputs=2[out]",
        "-map", "[out]", "-frames:v", "1", str(cmp_png),
    ], check=True)
    print(f"[done] {cmp_png}")


if __name__ == "__main__":
    main()
