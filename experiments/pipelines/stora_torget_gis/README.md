# Reusable GIS → Blender 5.3.1 → PixRenderer Pipeline (Sundsvall)

A **zero-LLM-token geometry pipeline** for generating scale-accurate 3D city blocks from OpenStreetMap, rendering ray-traced/wet-reflective EEVEE structure passes in **Blender 5.3.1**, and painting them into 1990s hand-inked cel-anime video with **`PixRenderer`** locally on an RTX 4070 (12 GB VRAM).

## Files
- `data/stora_torget_osm.json` — Raw OpenStreetMap Overpass export (200 m radius around `62.3908, 17.3069`).
- `osm_to_city_json.py` — Deterministic converter (WGS84 → local meters, extrudable footprints, heights/levels, heritage palettes, streets, trees, landmarks).
- `data/stora_torget_city.json` — Converted Stora Torget scene (`103` buildings, `252` street segments, `136` trees, `Gustav II Adolf` statue).
- `build_stora_torget_blender.py` — Reusable Blender 5.3.1 EEVEE builder with procedural world-space facades, wet cobblestone puddle reflections, monorail viaduct + animated train, skyline megatowers, rain, 5-globe streetlamps, and slow panoramic pan camera.
- `prompt_stora_torget_90s.txt` — Locked 1990s cel-anime prompt for Stora Torget.
- `out/stora_torget.blend` — Saved master `.blend` scene (open directly in Blender 5.3.1 or control via `blender-mcp`).
- `out/stora_torget_blender.mp4` — 120-frame (5.0 s) Blender EEVEE slow pan (`1280×720`, 24 fps, **19.3 s** total / `0.161 s/frame`).
- `out/stora_torget_pixrenderer_ref.mp4` — 72-frame (3.0 s) `PixRenderer` painted pan using `02_sundsvall_stora_torget_LOCKED.jpg` as `--reference-image`.
- `out/stora_torget_comparison.mp4` & `stora_torget_comparison.png` — Side-by-side comparison (`Blender 3D` | `PixRenderer Painted` | `Locked Bible Target`).

## Reuse for Any Other Sundsvall Area (0 LLM Tokens for Geometry)
1. **Fetch OSM JSON** (swap `lat,lon` and radius):
   ```bash
   curl -sS -G "https://overpass.kumi.systems/api/interpreter" \
     --data-urlencode 'data=[out:json][timeout:25];(way["building"](around:250,LAT,LON);relation["building"](around:250,LAT,LON);way["highway"](around:250,LAT,LON);node["natural"="tree"](around:200,LAT,LON);node["historic"](around:200,LAT,LON);way["place"="square"](around:200,LAT,LON););out body;>;out skel qt;' \
     -o data/area_osm.json
   ```
2. **Convert to local meters:**
   ```bash
   python3 osm_to_city_json.py --osm data/area_osm.json --out data/area_city.json \
     --origin-lat LAT --origin-lon LON --name sundsvall_area
   ```
3. **Build & render in Blender 5.3.1:**
   ```bash
   blender --background --python build_stora_torget_blender.py -- \
     --city data/area_city.json --out-dir out_area/ --save-blend out_area/area.blend \
     --frames 120 --fps 24 --res-x 1280 --res-y 720 --samples 16
   ```
4. **Paint with `PixRenderer` locally (~1.86 GB peak VRAM):**
   ```bash
   /run/media/simon/Dunderdisken/Programmering/Anime/experiments/PixRenderer/.venv/bin/python \
     /run/media/simon/Dunderdisken/Programmering/Anime/experiments/sundsvall_scene/render_pixrenderer_lowvram.py \
     --structure out_area/stora_torget_blender.mp4 \
     --prompt prompt_stora_torget_90s.txt \
     --reference-image /path/to/locked_plate.jpg \
     --out out_area/painted.mp4 \
     --cache-dir cache --strength 0.85 --seed 7 --max-frames 72
   ```

## Notes
- **`xirtus/Mapsynth`** is cloned at `experiments/tools/Mapsynth` (Rust PBR math generator with `wet`/`wear` presets). Use it when you want tileable brick, stone, bark, or rock texture maps in Blender for close-ups or Selångersån nature scenes.
- **Blender 5.3.1 EEVEE gotcha:** Do *not* attach `ShaderNodeVolumeScatter` to the infinite World Volume output — it attenuates distant sky and megatowers to solid black. Keep `use_shadow = False` on secondary point lights to prevent shadow-buffer overflow.
