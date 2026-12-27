bl_info = {
    "name": "Sundsvall Studio — PixRenderer Bridge",
    "author": "Sundsvall Future Pipeline",
    "version": (1, 0, 0),
    "blender": (5, 3, 0),
    "location": "View3D > Sidebar (N) > Sundsvall",
    "description": (
        "Load Sundsvall GIS scenes, export EEVEE structure passes and Frame 0 "
        "style-lock PNGs, push scenes to the local PixRenderer WebUI, and "
        "compare outputs via Camera Background Movie or VSE."
    ),
    "category": "Render",
}

import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, Panel, PropertyGroup

# ---------------------------------------------------------------------------
# Default project paths (resolved relative to the repository root)
# ---------------------------------------------------------------------------

REPO_ROOT = Path("/run/media/simon/Dunderdisken/Programmering/Anime")
DEFAULT_WEBUI_URL = "http://localhost:8765"
DEFAULT_MASTER_BLEND = REPO_ROOT / "experiments/pipelines/stora_torget_gis/out/stora_torget.blend"
DEFAULT_CITY_JSON = REPO_ROOT / "experiments/pipelines/stora_torget_gis/data/stora_torget_city.json"
DEFAULT_STRUCTURE_MP4 = REPO_ROOT / "experiments/pipelines/stora_torget_gis/out/stora_torget_blender.mp4"
DEFAULT_PIXRENDERER_MP4 = REPO_ROOT / "experiments/pipelines/stora_torget_gis/out/stora_torget_pixrenderer_ref.mp4"
DEFAULT_STYLE_REF_IMAGE = REPO_ROOT / "projects/002_sundsvall_future/references/final_bible/02_sundsvall_stora_torget_LOCKED.jpg"
DEFAULT_FRAME0_IMAGE = REPO_ROOT / "experiments/pipelines/stora_torget_gis/out/frame0_nanobanana.png"
DEFAULT_PROMPT_PATH = REPO_ROOT / "experiments/pipelines/stora_torget_gis/prompt_stora_torget_90s.txt"

OVERLAY_CLIP_TAG = "sundsvall_pixrenderer_overlay"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _abs_path(raw: str) -> str:
    if not raw:
        return ""
    return os.path.abspath(bpy.path.abspath(raw))


def _set_status(scene, message: str) -> None:
    if scene and hasattr(scene, "sundsvall_bridge"):
        scene.sundsvall_bridge.status_message = message


def _update_overlay_opacity(self, context) -> None:
    scene = getattr(context, "scene", None)
    if not scene or not scene.camera or not scene.camera.data:
        return
    cam = scene.camera.data
    for bg in cam.background_images:
        if bg.clip and bg.clip.get(OVERLAY_CLIP_TAG):
            bg.alpha = self.overlay_opacity
            bg.display_depth = self.overlay_display_depth


def _get_vse_strips(sequence_editor):
    """Return the VSE strips collection (Blender 5.x uses .strips, older uses .sequences)."""
    if hasattr(sequence_editor, "strips"):
        return sequence_editor.strips
    return sequence_editor.sequences


def _add_movie_strip(strips, name: str, filepath: str, channel: int, frame_start: int):
    if hasattr(strips, "new_movie"):
        return strips.new_movie(name=name, filepath=filepath, channel=channel, frame_start=frame_start)
    raise RuntimeError("VSE strips collection does not expose new_movie().")


def _encode_pngs_to_mp4(frame_pattern: str, output_mp4: str, fps: float) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg binary not found on PATH. Install ffmpeg or export via Blender Output."
        )
    Path(output_mp4).parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-framerate",
        f"{fps:.4f}",
        "-start_number",
        "1",
        "-i",
        frame_pattern,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        output_mp4,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-8:]
        raise RuntimeError("ffmpeg failed:\n" + "\n".join(tail))


# ---------------------------------------------------------------------------
# Scene settings
# ---------------------------------------------------------------------------

class SundsvallBridgeSettings(PropertyGroup):
    webui_url: StringProperty(
        name="WebUI URL",
        description="Local URL of the Sundsvall PixRenderer Studio WebUI",
        default=DEFAULT_WEBUI_URL,
    )
    city_json: StringProperty(
        name="City JSON",
        description="Path to the OSM/GIS city layout JSON",
        subtype="FILE_PATH",
        default=str(DEFAULT_CITY_JSON),
    )
    structure_mp4: StringProperty(
        name="Structure MP4",
        description="Path to the 3D Blender EEVEE structure pass video",
        subtype="FILE_PATH",
        default=str(DEFAULT_STRUCTURE_MP4),
    )
    pixrenderer_mp4: StringProperty(
        name="PixRenderer MP4",
        description="Path to the PixRenderer stylized output video",
        subtype="FILE_PATH",
        default=str(DEFAULT_PIXRENDERER_MP4),
    )
    style_ref_image: StringProperty(
        name="Style Ref Image",
        description="Path to the locked reference plate / style image",
        subtype="FILE_PATH",
        default=str(DEFAULT_STYLE_REF_IMAGE),
    )
    frame0_image: StringProperty(
        name="Frame 0 PNG",
        description="Output path for the exported Frame 0 PNG (for Nano Banana 3 style locking)",
        subtype="FILE_PATH",
        default=str(DEFAULT_FRAME0_IMAGE),
    )
    prompt_path: StringProperty(
        name="Prompt TXT",
        description="Optional path to the scene prompt text file",
        subtype="FILE_PATH",
        default=str(DEFAULT_PROMPT_PATH),
    )
    export_resolution_scale: IntProperty(
        name="Scale %",
        description="Resolution percentage used when exporting structure pass or Frame 0",
        default=100,
        min=25,
        max=200,
        subtype="PERCENTAGE",
    )
    overlay_opacity: FloatProperty(
        name="Overlay Opacity",
        description="Opacity of the PixRenderer Camera Background Movie overlay",
        default=0.5,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_update_overlay_opacity,
    )
    overlay_display_depth: EnumProperty(
        name="Depth",
        description="Display PixRenderer overlay in front of or behind 3D geometry",
        items=[
            ("FRONT", "Front", "Draw overlay over the 3D scene"),
            ("BACK", "Back", "Draw overlay behind the 3D scene"),
        ],
        default="FRONT",
        update=_update_overlay_opacity,
    )
    open_in_vse: BoolProperty(
        name="Also Add to VSE (Side-by-Side)",
        description="Add Structure MP4 and PixRenderer MP4 as side-by-side strips in Blender's Video Sequencer",
        default=False,
    )
    status_message: StringProperty(
        name="Status",
        description="Latest bridge status message",
        default="Ready",
    )


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

class SUNDSVALL_OT_open_master_blend(Operator):
    bl_idname = "sundsvall.open_master_blend"
    bl_label = "Open Stora Torget Master Blend"
    bl_description = "Load experiments/pipelines/stora_torget_gis/out/stora_torget.blend"
    bl_options = {"REGISTER"}

    def execute(self, context):
        blend_path = DEFAULT_MASTER_BLEND
        if not blend_path.exists():
            msg = f"Master blend not found: {blend_path}"
            _set_status(context.scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}
        bpy.ops.wm.open_mainfile(filepath=str(blend_path))
        self.report({"INFO"}, f"Loaded {blend_path.name}")
        return {"FINISHED"}


class SUNDSVALL_OT_export_frame0(Operator):
    bl_idname = "sundsvall.export_frame0"
    bl_label = "Export Frame 0 (Nano Banana 3)"
    bl_description = "Render the scene's start frame to a PNG for Nano Banana 3 style locking"
    bl_options = {"REGISTER"}

    def execute(self, context):
        scene = context.scene
        props = scene.sundsvall_bridge
        if not scene.camera:
            msg = "No active camera in scene."
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        out_path = _abs_path(props.frame0_image)
        if not out_path:
            msg = "Frame 0 PNG path is empty."
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)

        # Save previous render state
        prev_engine = scene.render.engine
        prev_frame = scene.frame_current
        prev_filepath = scene.render.filepath
        prev_format = scene.render.image_settings.file_format
        prev_pct = scene.render.resolution_percentage

        try:
            scene.render.engine = "BLENDER_EEVEE"
            scene.frame_set(scene.frame_start)
            scene.render.resolution_percentage = props.export_resolution_scale
            scene.render.image_settings.file_format = "PNG"
            scene.render.filepath = out_path
            bpy.ops.render.render(write_still=True)
        except Exception as exc:
            msg = f"Frame 0 render failed: {exc}"
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}
        finally:
            scene.render.engine = prev_engine
            scene.frame_set(prev_frame)
            scene.render.filepath = prev_filepath
            scene.render.image_settings.file_format = prev_format
            scene.render.resolution_percentage = prev_pct

        msg = f"Saved Frame 0: {Path(out_path).name}"
        _set_status(scene, msg)
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class SUNDSVALL_OT_export_structure_pass(Operator):
    bl_idname = "sundsvall.export_structure_pass"
    bl_label = "Export Structure Pass (EEVEE)"
    bl_description = "Render the current camera frame range with EEVEE and encode to Structure MP4 via FFmpeg"
    bl_options = {"REGISTER"}

    def execute(self, context):
        scene = context.scene
        props = scene.sundsvall_bridge
        if not scene.camera:
            msg = "No active camera in scene."
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        out_mp4 = _abs_path(props.structure_mp4)
        if not out_mp4:
            msg = "Structure MP4 path is empty."
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        if not shutil.which("ffmpeg"):
            msg = "ffmpeg not found on PATH."
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        prev_engine = scene.render.engine
        prev_frame = scene.frame_current
        prev_filepath = scene.render.filepath
        prev_format = scene.render.image_settings.file_format
        prev_pct = scene.render.resolution_percentage

        fps = float(scene.render.fps) / float(max(1.0, scene.render.fps_base))

        try:
            with tempfile.TemporaryDirectory(prefix="sundsvall_struct_") as tmp_dir:
                tmp_path = Path(tmp_dir)
                scene.render.engine = "BLENDER_EEVEE"
                scene.render.resolution_percentage = props.export_resolution_scale
                scene.render.image_settings.file_format = "PNG"

                seq_idx = 1
                for frame in range(scene.frame_start, scene.frame_end + 1):
                    scene.frame_set(frame)
                    scene.render.filepath = str(tmp_path / f"frame_{seq_idx:04d}.png")
                    bpy.ops.render.render(write_still=True)
                    seq_idx += 1

                frame_pattern = str(tmp_path / "frame_%04d.png")
                _encode_pngs_to_mp4(frame_pattern, out_mp4, fps)
        except Exception as exc:
            msg = f"Structure export failed: {exc}"
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}
        finally:
            scene.render.engine = prev_engine
            scene.frame_set(prev_frame)
            scene.render.filepath = prev_filepath
            scene.render.image_settings.file_format = prev_format
            scene.render.resolution_percentage = prev_pct

        count = max(0, scene.frame_end - scene.frame_start + 1)
        msg = f"Exported {count} frames -> {Path(out_mp4).name}"
        _set_status(scene, msg)
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class SUNDSVALL_OT_send_to_webui(Operator):
    bl_idname = "sundsvall.send_to_webui"
    bl_label = "Send Scene to WebUI"
    bl_description = "POST current scene paths to {WebUI URL}/api/load_scene"
    bl_options = {"REGISTER"}

    def execute(self, context):
        scene = context.scene
        props = scene.sundsvall_bridge
        base_url = props.webui_url.strip().rstrip("/")
        if not base_url:
            msg = "WebUI URL is empty."
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        endpoint = f"{base_url}/api/load_scene"
        payload = {
            "structure_video": _abs_path(props.structure_mp4),
            "rendered_video": _abs_path(props.pixrenderer_mp4),
            "reference_image": _abs_path(props.style_ref_image),
            "frame0_image": _abs_path(props.frame0_image),
            "blend_path": os.path.abspath(bpy.data.filepath) if bpy.data.filepath else "",
            "prompt_path": _abs_path(props.prompt_path),
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                status_code = getattr(resp, "status", 200)
                resp.read()
        except urllib.error.HTTPError as exc:
            msg = f"WebUI returned HTTP {exc.code} at {endpoint}"
            _set_status(scene, msg)
            self.report({"WARNING"}, msg)
            return {"CANCELLED"}
        except urllib.error.URLError:
            msg = f"WebUI not reachable at {base_url}. Start server.py first."
            _set_status(scene, msg)
            self.report({"WARNING"}, msg)
            return {"CANCELLED"}
        except Exception as exc:
            msg = f"Send failed: {exc}"
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        msg = f"Sent scene to WebUI (HTTP {status_code})"
        _set_status(scene, msg)
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class SUNDSVALL_OT_open_webui(Operator):
    bl_idname = "sundsvall.open_webui"
    bl_label = "Open WebUI in Browser"
    bl_description = "Open the Sundsvall PixRenderer Studio WebUI in your default browser"
    bl_options = {"REGISTER"}

    def execute(self, context):
        url = context.scene.sundsvall_bridge.webui_url.strip()
        if not url:
            self.report({"ERROR"}, "WebUI URL is empty.")
            return {"CANCELLED"}
        webbrowser.open(url)
        _set_status(context.scene, f"Opened {url}")
        return {"FINISHED"}


class SUNDSVALL_OT_load_overlay(Operator):
    bl_idname = "sundsvall.load_overlay"
    bl_label = "Load PixRenderer Comparison Overlay"
    bl_description = (
        "Load PixRenderer MP4 as a semi-transparent Camera Background Movie "
        "(and optionally add side-by-side strips in Blender's VSE)"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        props = scene.sundsvall_bridge
        pix_path = _abs_path(props.pixrenderer_mp4)
        if not pix_path or not os.path.exists(pix_path):
            msg = f"PixRenderer MP4 not found: {pix_path or '(empty)'}"
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        if not scene.camera or not scene.camera.data:
            msg = "No active camera in scene."
            _set_status(scene, msg)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        cam = scene.camera.data
        cam.show_background_images = True

        # Reuse existing tagged overlay slot if present
        bg = None
        for existing in cam.background_images:
            if existing.clip and existing.clip.get(OVERLAY_CLIP_TAG):
                bg = existing
                break
        if bg is None:
            bg = cam.background_images.new()

        clip = bpy.data.movieclips.load(pix_path, check_existing=True)
        clip[OVERLAY_CLIP_TAG] = True
        bg.source = "MOVIE_CLIP"
        bg.clip = clip
        bg.alpha = props.overlay_opacity
        bg.display_depth = props.overlay_display_depth
        bg.show_background_image = True
        bg.frame_method = "FIT"

        notes = ["Loaded camera overlay"]

        if props.open_in_vse:
            se = scene.sequence_editor_create()
            strips = _get_vse_strips(se)
            res_x = max(1, scene.render.resolution_x)
            # Clear prior Sundsvall comparison strips to avoid stacking duplicates
            for strip in list(strips):
                if strip.name.startswith("Sundsvall_"):
                    strips.remove(strip)

            pix_strip = _add_movie_strip(
                strips,
                name="Sundsvall_PixRenderer",
                filepath=pix_path,
                channel=2,
                frame_start=scene.frame_start,
            )
            pix_strip.transform.offset_x = res_x * 0.25
            pix_strip.transform.scale_x = 0.5
            pix_strip.transform.scale_y = 0.5

            struct_path = _abs_path(props.structure_mp4)
            if struct_path and os.path.exists(struct_path):
                struct_strip = _add_movie_strip(
                    strips,
                    name="Sundsvall_Structure",
                    filepath=struct_path,
                    channel=1,
                    frame_start=scene.frame_start,
                )
                struct_strip.transform.offset_x = -res_x * 0.25
                struct_strip.transform.scale_x = 0.5
                struct_strip.transform.scale_y = 0.5
                notes.append("added side-by-side VSE strips")
            else:
                notes.append("added PixRenderer VSE strip")

        msg = " & ".join(notes)
        _set_status(scene, msg)
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class SUNDSVALL_OT_clear_overlay(Operator):
    bl_idname = "sundsvall.clear_overlay"
    bl_label = "Clear Overlay"
    bl_description = "Remove the PixRenderer Camera Background Movie overlay"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        removed = 0
        if scene.camera and scene.camera.data:
            cam = scene.camera.data
            for bg in list(cam.background_images):
                if bg.clip and bg.clip.get(OVERLAY_CLIP_TAG):
                    cam.background_images.remove(bg)
                    removed += 1
        msg = f"Removed {removed} overlay(s)" if removed else "No Sundsvall overlay active"
        _set_status(scene, msg)
        self.report({"INFO"}, msg)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# UI Panel
# ---------------------------------------------------------------------------

class SUNDSVALL_PT_bridge_panel(Panel):
    bl_label = "Sundsvall Studio"
    bl_idname = "SUNDSVALL_PT_bridge_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Sundsvall"

    def draw(self, context):
        layout = self.layout
        props = context.scene.sundsvall_bridge

        # Scene & Export
        box = layout.box()
        box.label(text="Scene & Export", icon="SCENE_DATA")
        box.operator("sundsvall.open_master_blend", icon="FILE_BLEND")
        box.prop(props, "export_resolution_scale")
        row = box.row(align=True)
        row.operator("sundsvall.export_structure_pass", text="Export Structure MP4", icon="RENDER_ANIMATION")
        row.operator("sundsvall.export_frame0", text="Export Frame 0", icon="IMAGE_DATA")

        # Paths
        box = layout.box()
        box.label(text="Paths & WebUI", icon="FILE_FOLDER")
        box.prop(props, "webui_url")
        box.prop(props, "city_json")
        box.prop(props, "structure_mp4")
        box.prop(props, "pixrenderer_mp4")
        box.prop(props, "style_ref_image")
        box.prop(props, "frame0_image")
        box.prop(props, "prompt_path")

        # WebUI Bridge
        box = layout.box()
        box.label(text="PixRenderer WebUI", icon="URL")
        col = box.column(align=True)
        col.operator("sundsvall.send_to_webui", icon="EXPORT")
        col.operator("sundsvall.open_webui", icon="WORLD")

        # Comparison Overlay
        box = layout.box()
        box.label(text="Comparison Overlay", icon="OVERLAY")
        box.prop(props, "overlay_opacity", slider=True)
        box.prop(props, "overlay_display_depth", expand=True)
        box.prop(props, "open_in_vse")
        row = box.row(align=True)
        row.operator("sundsvall.load_overlay", text="Load Overlay", icon="VIEW_CAMERA")
        row.operator("sundsvall.clear_overlay", text="", icon="X")

        # Status
        box = layout.box()
        box.label(text=f"Status: {props.status_message}", icon="INFO")


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

CLASSES = (
    SundsvallBridgeSettings,
    SUNDSVALL_OT_open_master_blend,
    SUNDSVALL_OT_export_frame0,
    SUNDSVALL_OT_export_structure_pass,
    SUNDSVALL_OT_send_to_webui,
    SUNDSVALL_OT_open_webui,
    SUNDSVALL_OT_load_overlay,
    SUNDSVALL_OT_clear_overlay,
    SUNDSVALL_PT_bridge_panel,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.sundsvall_bridge = PointerProperty(type=SundsvallBridgeSettings)


def unregister():
    if hasattr(bpy.types.Scene, "sundsvall_bridge"):
        del bpy.types.Scene.sundsvall_bridge
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
