# Free & Open-Source Tools for Faithful Real-World 3D Architecture (Sundsvall)

Replacing "flat wallpaper on OSM boxes" with **faithful, high-detail cultural-heritage 3D architecture** locally on an **RTX 4070 (12 GB VRAM) + 62 GB RAM**.

---

## 1. Real-World Geometry & Elevation Data (Free / CC0)

| Source | What It Gives You | Cost | Fit for Sundsvall |
|---|---|---|---|
| **Lantmäteriet Open Data (CC0)** (`lantmateriet.se` / `geodataportalen.se`) | Airborne **LiDAR point clouds (*Laserdata nedladdning*)**, DTM terrain heights, national building footprints | **€0 (CC0)** | **Huge win** for true roof shapes (mansards, gables, spires), Norra Berget terrain, and Selångersån valley |
| **Sundsvalls kommun 3D City Model** (`karta.sundsvall.se` / `geodata@sundsvall.se`) | Municipal LoD2 3D buildings derived from laser scans (OBJ/FBX/DAE/SKP friendly) | **Ask / public portals** | Worth emailing `geodata@sundsvall.se` for existing heritage Stenstan base meshes |
| **OpenStreetMap Overpass** (already working!) | Footprints, levels, heights, trees, statues, streets | **€0** | Already extracted `103` Stora Torget buildings into `data/stora_torget_city.json` |
| **Blender Add-ons: `blosm` / `BlenderGIS`** | Direct OSM/DEM import into Blender | **€0** | Handy GUI alternative to our CLI script |

---

## 2. Photo / Street-View → 3D Reconstruction (Local Open Source)

| Tool | What It Does | RTX 4070 (12 GB)? | Best Use Case |
|---|---|---|---|
| **`VGGT` (Meta / Visual Geometry Grounded Transformer)** | Multi-view photos → camera poses + depth + dense point cloud in **one forward pass** (no slow COLMAP!) | **Yes** (tight, fp16/bf16; Colab for huge sets) | Reconstructing a building facade or square from **5–30 street photos** (e.g. Wikimedia Commons / phone walk around Stora Torget!) |
| **`MASt3R` (Naver Labs Europe)** | Pairwise dense 3D pointmaps + metric-scale matching | **Yes** (works well on 12 GB for pairs/small batches) | Very sharp local architectural reconstruction from overlapping photos (even glossy/stone walls where COLMAP struggles) |
| **`Brush` / `gsplat` / `nerfstudio` (3DGS)** | Trains photoreal **3D Gaussian Splats** from posed images; **Blender 5.3 natively imports `.spz`!** | **Yes** | Real-world captured street corners with zero manual modeling; style-grade or trace clean geometry over them |
| **`SuGaR` (Surface-aligned 3DGS)** | Extracts clean polygon `.obj`/`.glb` meshes from trained 3DGS | Better on Colab (16–24 GB) | Turning a multi-photo capture into an editable Blender mesh |
| **Wikimedia Commons / your own phone walk** | 30–80 overlapping daylight photos of Hirschska huset / Stadshuset / Gustav II Adolf statue | **€0** | Best way to get **100% real Sundsvall sculptural detail** (especially the **Gustav II Adolf** bronze statue!) |

---

## 3. Procedural Classical / Neo-Renaissance Architecture in Blender (Zero Wallpaper!)

| Tool | License / Cost | Why It Beats Flat Textures |
|---|---|---|
| **Modular Python Kit-of-Parts** *(prototyped in `hirschska_heritage_3d/`)* | **€0 (native Blender `bpy`)** | **Real 3D relief**: recessed arched windows, projecting stone architraves, horizontal cream rustication bands, dentil cornices, wrought-iron balconies, mansard dormers, ribbed copper domes, corner oriel turrets — **razor sharp at 4K60, zero boil, zero wallpaper stretching!** |
| **`Buildify` (Pavel Oliva)** | Free / pay-what-you-want (Geometry Nodes) | Maps a modular kit-of-parts directly onto **any OSM building footprint** — swap default blocks for **classical Stenstan bays** (ground storefront, piano nobile arch, upper window, cornice) |
| **`Building Tools` (`ranjian0`)** | **€0 (open source Blender add-on)** | Interactive panels for classical floors, arched windows, doors, balconies, and mansard roofs |

---

## 4. Recommended Hybrid Workflow for Sundsvall Cultural Heritage
1. **Hero landmarks (`Hirschska huset`, `Stadshuset`, `Gustav II Adolf`):**
   - **Real 3D modular kit-of-parts** in Blender matching the actual raw photos (`01_stenstan_hirschska.jpg`, `02b_stora_torget_statue.jpg`) **OR**
   - **Phone/street-photo capture → `VGGT`/`MASt3R` → `3DGS` (`.spz` natively in Blender 5.3!)** for unbeatable sculptural accuracy on the bronze statue and ornate stone gables.
2. **Surrounding 100+ city buildings:**
   - **OSM / Lantmäteriet footprints** + a **3D modular Stenstan facade bay** (`Buildify`-style Geometry Nodes) so *every* building has **real 3D window recesses, sills, cornices, and mansard dormers** — never flat pasted wallpaper!
3. **Materials (subtle, NOT busy wallpaper):**
   - Clean solid/procedural **red brick, buff sandstone, verdigris copper, dark zinc-slate** (plus subtle **`Mapsynth`** roughness/normal micro-detail) so the **actual 3D geometry catches real light, shadows, and wet rain reflections at native 4K60**.
