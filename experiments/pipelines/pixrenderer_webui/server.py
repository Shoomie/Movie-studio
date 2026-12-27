#!/usr/bin/env python3
"""Sundsvall PixRenderer Studio — Zero-dependency local WebUI server.

Serves a dual-monitor synchronized video studio for Blender structure passes and
PixRenderer neural renders, with HTTP 206 byte-range streaming, live render job
management, Blender add-on scene sync, and Nano Banana 3 Frame-0 style locking.

Usage:
    python3 experiments/pipelines/pixrenderer_webui/server.py --port 8765
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

# Workspace & directory paths
APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
UPLOAD_DIR = APP_DIR / "uploads"
WORKSPACE_ROOT = APP_DIR.parents[2].resolve()  # .../Anime
RENDER_SCRIPT = WORKSPACE_ROOT / "experiments" / "sundsvall_scene" / "render_pixrenderer_lowvram.py"
RENDER_OUT_DIR = APP_DIR / "renders"
ENV_FILE = WORKSPACE_ROOT / ".env"

SCAN_DIRS = [
    WORKSPACE_ROOT / "experiments" / "pipelines",
    WORKSPACE_ROOT / "experiments" / "sundsvall_scene",
    WORKSPACE_ROOT / "projects" / "002_sundsvall_future" / "references" / "final_bible",
]

SKIP_DIR_NAMES = {
    ".venv",
    "__pycache__",
    "node_modules",
    ".git",
    "frames",
    "cache",
    "static",
}

DEFAULT_STATE = {
    "structure_video": "experiments/pipelines/stora_torget_gis/out/stora_torget_blender.mp4",
    "rendered_video": "experiments/pipelines/stora_torget_gis/out/stora_torget_pixrenderer_ref.mp4",
    "reference_image": "projects/002_sundsvall_future/references/final_bible/02_sundsvall_stora_torget_LOCKED.jpg",
    "frame0_image": "",
    "blend_path": "experiments/pipelines/stora_torget_gis/out/stora_torget.blend",
    "prompt_path": "experiments/pipelines/stora_torget_gis/prompt_stora_torget_90s.txt",
    "prompt_text": "",
    "mode": "reference-image",
    "source": "default",
}

# Progress regex matching render_pixrenderer_lowvram.py output:
# [render] 24/72 frames | elapsed 12.3s | 1.95 FPS | peak VRAM 4.12 GB
PROGRESS_RE = re.compile(
    r"\[render\]\s+(\d+)/(\d+)\s+frames\s*\|\s*elapsed\s+([\d.]+)s\s*\|\s*([\d.]+)\s+FPS\s*\|\s*peak VRAM\s+([\d.]+)\s+GB"
)
MEDIA_EXTENSIONS = {
    "videos": {".mp4", ".mov", ".webm", ".mkv"},
    "images": {".jpg", ".jpeg", ".png", ".webp"},
    "prompts": {".txt"},
    "blends": {".blend"},
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_env_key(name: str) -> str | None:
    """Safely read an environment variable or key from workspace .env without logging it."""
    val = os.environ.get(name)
    if val:
        return val.strip()
    if ENV_FILE.is_file():
        try:
            for line in ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                k, v = stripped.split("=", 1)
                if k.strip() == name:
                    cleaned = v.strip().strip('"').strip("'")
                    return cleaned or None
        except OSError:
            return None
    return None


def resolve_safe_path(raw_path: str) -> Path | None:
    """Resolve a relative or absolute path inside WORKSPACE_ROOT. Return None if invalid/outside."""
    if not raw_path or not isinstance(raw_path, str):
        return None
    try:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = WORKSPACE_ROOT / candidate
        resolved = candidate.resolve()
        resolved.relative_to(WORKSPACE_ROOT)
        return resolved
    except (ValueError, OSError):
        return None


def rel_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(WORKSPACE_ROOT).as_posix()
    except ValueError:
        return str(path)


def media_url(rel_or_abs: str) -> str:
    if not rel_or_abs:
        return ""
    p = resolve_safe_path(rel_or_abs)
    if not p:
        return ""
    return "/media?path=" + urllib.parse.quote(rel_path(p), safe="/")


def pick_python_executable() -> str:
    """Prefer the PixRenderer venv python if available."""
    venv_py = WORKSPACE_ROOT / "experiments" / "PixRenderer" / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


class StudioState:
    """Thread-safe shared scene state synced between the WebUI and the Blender add-on."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revision = 1
        self._data: dict[str, Any] = dict(DEFAULT_STATE)
        self._data["updated_at"] = now_iso()
        # Normalize defaults that exist on disk
        for key in ("structure_video", "rendered_video", "reference_image", "blend_path", "prompt_path"):
            p = resolve_safe_path(self._data[key])
            if not p or not p.is_file():
                self._data[key] = ""
        if self._data["prompt_path"]:
            p = resolve_safe_path(self._data["prompt_path"])
            if p and p.is_file():
                try:
                    self._data["prompt_text"] = p.read_text(encoding="utf-8", errors="ignore").strip()
                except OSError:
                    pass

    def get(self) -> dict[str, Any]:
        with self._lock:
            out = dict(self._data)
            out["revision"] = self._revision
            out["urls"] = {
                "structure_video": media_url(out.get("structure_video", "")),
                "rendered_video": media_url(out.get("rendered_video", "")),
                "reference_image": media_url(out.get("reference_image", "")),
                "frame0_image": media_url(out.get("frame0_image", "")),
            }
            out["gemini_api_configured"] = bool(load_env_key("GEMINI_API_KEY"))
            return out

    def update(self, payload: dict[str, Any], source: str = "api") -> tuple[dict[str, Any], list[str]]:
        warnings: list[str] = []
        allowed_paths = (
            "structure_video",
            "rendered_video",
            "reference_image",
            "frame0_image",
            "blend_path",
            "prompt_path",
        )
        with self._lock:
            changed = False
            for key in allowed_paths:
                if key not in payload or payload[key] is None:
                    continue
                val = str(payload[key]).strip()
                if not val:
                    if self._data.get(key) != "":
                        self._data[key] = ""
                        changed = True
                    continue
                p = resolve_safe_path(val)
                if not p:
                    warnings.append(f"Rejected {key}: path outside workspace root")
                    continue
                if not p.exists():
                    warnings.append(f"Warning {key}: file not found yet ({rel_path(p)})")
                normalized = rel_path(p)
                if self._data.get(key) != normalized:
                    self._data[key] = normalized
                    changed = True

            if "prompt_text" in payload and payload["prompt_text"] is not None:
                text = str(payload["prompt_text"])
                if self._data.get("prompt_text") != text:
                    self._data["prompt_text"] = text
                    changed = True
            elif "prompt_path" in payload and payload["prompt_path"]:
                p = resolve_safe_path(str(payload["prompt_path"]))
                if p and p.is_file():
                    try:
                        text = p.read_text(encoding="utf-8", errors="ignore").strip()
                        self._data["prompt_text"] = text
                        changed = True
                    except OSError:
                        warnings.append(f"Could not read prompt_path: {rel_path(p)}")

            if "mode" in payload and payload["mode"] in ("reference-image", "first-frame"):
                if self._data.get("mode") != payload["mode"]:
                    self._data["mode"] = payload["mode"]
                    changed = True

            if changed or payload:
                self._data["source"] = str(payload.get("source") or source)
                self._data["updated_at"] = now_iso()
                self._revision += 1

        return self.get(), warnings


class RenderJobManager:
    """Manages a single active PixRenderer subprocess to prevent concurrent GPU usage."""

    def __init__(self, state: StudioState) -> None:
        self._state = state
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._job: dict[str, Any] = {
            "job_id": None,
            "status": "idle",
            "progress": {
                "done": 0,
                "total": 0,
                "percent": 0.0,
                "elapsed_s": 0.0,
                "fps": 0.0,
                "peak_vram_gb": 0.0,
            },
            "output_video": "",
            "output_url": "",
            "command": [],
            "started_at": None,
            "finished_at": None,
            "returncode": None,
            "error": None,
            "logs": [],
        }
        self._log_buf: deque[str] = deque(maxlen=120)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            out = json.loads(json.dumps(self._job))
            out["logs"] = list(self._log_buf)
            return out

    def start(self, params: dict[str, Any]) -> tuple[bool, int, dict[str, Any]]:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return False, HTTPStatus.CONFLICT, {
                    "error": "A PixRenderer job is already running on the GPU.",
                    "job": json.loads(json.dumps(self._job)),
                }

            structure_raw = str(params.get("structure_video") or "").strip()
            structure_path = resolve_safe_path(structure_raw)
            if not structure_path or not structure_path.is_file():
                return False, HTTPStatus.BAD_REQUEST, {
                    "error": f"Invalid or missing structure_video: {structure_raw}"
                }

            prompt = str(params.get("prompt") or "").strip()
            if not prompt:
                return False, HTTPStatus.BAD_REQUEST, {"error": "Prompt is required."}

            mode = str(params.get("mode") or "reference-image")
            if mode not in ("reference-image", "first-frame"):
                return False, HTTPStatus.BAD_REQUEST, {
                    "error": "mode must be 'reference-image' or 'first-frame'."
                }

            style_raw = str(params.get("style_image") or "").strip()
            style_path: Path | None = None
            if style_raw:
                style_path = resolve_safe_path(style_raw)
                if not style_path or not style_path.is_file():
                    return False, HTTPStatus.BAD_REQUEST, {
                        "error": f"Invalid or missing style_image: {style_raw}"
                    }

            try:
                strength = float(params.get("strength", 0.85))
            except (TypeError, ValueError):
                return False, HTTPStatus.BAD_REQUEST, {"error": "strength must be a number."}
            strength = max(0.25, min(1.0, strength))

            try:
                seed = int(params.get("seed", 7))
            except (TypeError, ValueError):
                seed = 7

            max_frames_raw = params.get("max_frames")
            max_frames: int | None = None
            if max_frames_raw not in (None, "", 0, "0"):
                try:
                    max_frames = max(1, min(600, int(max_frames_raw)))
                except (TypeError, ValueError):
                    return False, HTTPStatus.BAD_REQUEST, {"error": "max_frames must be an integer."}

            fast = bool(params.get("fast", False))
            crop = bool(params.get("crop", False))
            side_by_side = bool(params.get("side_by_side", False))

            if not RENDER_SCRIPT.is_file():
                return False, HTTPStatus.INTERNAL_SERVER_ERROR, {
                    "error": f"Render script not found: {rel_path(RENDER_SCRIPT)}"
                }

            RENDER_OUT_DIR.mkdir(parents=True, exist_ok=True)
            job_id = uuid.uuid4().hex[:8]
            out_raw = str(params.get("out") or "").strip()
            if out_raw:
                out_path = resolve_safe_path(out_raw)
                if not out_path:
                    return False, HTTPStatus.BAD_REQUEST, {"error": "out path outside workspace root."}
            else:
                stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", structure_path.stem)[:40]
                out_path = RENDER_OUT_DIR / f"{stem}_{mode.replace('-', '')}_s{int(round(strength * 100))}_{job_id}.mp4"

            cmd = [
                pick_python_executable(),
                str(RENDER_SCRIPT),
                "--structure",
                str(structure_path),
                "--prompt",
                prompt,
                "--out",
                str(out_path),
                "--strength",
                f"{strength:.2f}",
                "--seed",
                str(seed),
            ]
            if style_path:
                cmd.extend(["--first-frame" if mode == "first-frame" else "--reference-image", str(style_path)])
            if max_frames is not None:
                cmd.extend(["--max-frames", str(max_frames)])
            if fast:
                cmd.append("--fast")
            if crop:
                cmd.append("--crop")
            if side_by_side:
                cmd.append("--side-by-side")

            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"

            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(WORKSPACE_ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    env=env,
                    start_new_session=True,
                )
            except OSError as exc:
                return False, HTTPStatus.INTERNAL_SERVER_ERROR, {
                    "error": f"Failed to launch render subprocess: {exc}"
                }

            self._proc = proc
            self._log_buf.clear()
            self._log_buf.append(f"[studio] Job {job_id} started -> {rel_path(out_path)}")
            self._job = {
                "job_id": job_id,
                "status": "running",
                "progress": {
                    "done": 0,
                    "total": max_frames or 0,
                    "percent": 0.0,
                    "elapsed_s": 0.0,
                    "fps": 0.0,
                    "peak_vram_gb": 0.0,
                },
                "output_video": rel_path(out_path),
                "output_url": media_url(rel_path(out_path)),
                "command": cmd,
                "started_at": now_iso(),
                "finished_at": None,
                "returncode": None,
                "error": None,
                "logs": [],
            }

            reader = threading.Thread(target=self._watch_process, args=(proc, job_id, out_path), daemon=True)
            reader.start()

            return True, HTTPStatus.ACCEPTED, {
                "job_id": job_id,
                "status": "running",
                "output_video": rel_path(out_path),
                "output_url": media_url(rel_path(out_path)),
                "command": cmd,
            }

    def _watch_process(self, proc: subprocess.Popen[str], job_id: str, out_path: Path) -> None:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            if not line:
                continue
            with self._lock:
                if self._job.get("job_id") != job_id:
                    continue
                self._log_buf.append(line)
                m = PROGRESS_RE.search(line)
                if m:
                    done, total = int(m.group(1)), int(m.group(2))
                    pct = (done / total * 100.0) if total > 0 else 0.0
                    self._job["progress"] = {
                        "done": done,
                        "total": total,
                        "percent": round(pct, 1),
                        "elapsed_s": float(m.group(3)),
                        "fps": float(m.group(4)),
                        "peak_vram_gb": float(m.group(5)),
                    }
        rc = proc.wait()
        with self._lock:
            if self._job.get("job_id") != job_id:
                return
            self._proc = None
            self._job["returncode"] = rc
            self._job["finished_at"] = now_iso()
            if self._job["status"] == "cancelled":
                self._log_buf.append(f"[studio] Job {job_id} cancelled.")
            elif rc == 0:
                self._job["status"] = "completed"
                self._job["progress"]["percent"] = 100.0
                self._log_buf.append(f"[studio] Job {job_id} completed: {rel_path(out_path)}")
            else:
                self._job["status"] = "failed"
                self._job["error"] = f"Process exited with code {rc}"
                self._log_buf.append(f"[studio] Job {job_id} failed (exit code {rc}).")

        if rc == 0 and out_path.is_file():
            self._state.update({"rendered_video": rel_path(out_path)}, source="pixrenderer_job")

    def cancel(self) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            proc = self._proc
            if proc is None or proc.poll() is not None:
                return False, {"status": self._job.get("status", "idle"), "message": "No active render job."}
            self._job["status"] = "cancelled"
            self._log_buf.append("[studio] Sending SIGTERM to active render process...")
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except OSError:
            proc.terminate()
        try:
            proc.wait(timeout=4.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                proc.kill()
        return True, {"status": "cancelled", "job_id": self._job.get("job_id")}

    def shutdown(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            self.cancel()


def discover_assets() -> dict[str, list[dict[str, Any]]]:
    """Auto-discover videos, reference images, prompts, and .blend files across workspace dirs."""
    found: dict[str, list[dict[str, Any]]] = {
        "videos": [],
        "images": [],
        "prompts": [],
        "blends": [],
    }
    seen: set[str] = set()
    scan_targets = list(SCAN_DIRS) + [UPLOAD_DIR, RENDER_OUT_DIR]

    for root in scan_targets:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_NAMES and not d.startswith("."))
            for fname in sorted(filenames):
                fpath = Path(dirpath) / fname
                ext = fpath.suffix.lower()
                rp = rel_path(fpath)
                if rp in seen:
                    continue
                bucket: str | None = None
                for k, exts in MEDIA_EXTENSIONS.items():
                    if ext in exts:
                        bucket = k
                        break
                if not bucket:
                    continue
                seen.add(rp)
                try:
                    stat = fpath.stat()
                except OSError:
                    continue
                item: dict[str, Any] = {
                    "name": fname,
                    "path": rp,
                    "url": media_url(rp) if bucket in ("videos", "images") else "",
                    "size_bytes": stat.st_size,
                    "mtime": int(stat.st_mtime),
                    "folder": rel_path(fpath.parent),
                }
                if bucket == "prompts":
                    try:
                        item["preview"] = fpath.read_text(encoding="utf-8", errors="ignore").strip()[:280]
                    except OSError:
                        item["preview"] = ""
                found[bucket].append(item)

    # Sort videos and images nicely (most useful folders first, then alpha)
    for key in found:
        found[key].sort(key=lambda x: (x["folder"], x["name"].lower()))
    return found


def extract_frame0(structure_video: Path) -> tuple[bool, Path | None, str]:
    """Extract frame 0 of a video to uploads/ via ffmpeg."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(
        f"{structure_video.resolve()}::{structure_video.stat().st_mtime_ns}".encode("utf-8")
    ).hexdigest()[:10]
    out_img = UPLOAD_DIR / f"frame0_{re.sub(r'[^a-zA-Z0-9_-]+', '_', structure_video.stem)[:28]}_{digest}.png"
    if out_img.is_file() and out_img.stat().st_size > 0:
        return True, out_img, "cached"

    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(structure_video),
        "-frames:v",
        "1",
        str(out_img),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if res.returncode != 0 or not out_img.is_file():
            return False, None, res.stderr.strip() or "ffmpeg failed to extract frame 0"
        return True, out_img, "extracted"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, None, str(exc)


def build_nanobanana_prompt(scene_prompt: str, ref_name: str = "") -> str:
    core = scene_prompt.strip() or (
        "1990s hand-inked cel-anime wide establishing shot of rainy futuristic Sundsvall, Sweden at night, "
        "historic Stenstan architecture, wet cobblestone reflections, warm vintage streetlamps, muted slate-blue sky"
    )
    ref_clause = f" Match the exact color palette, ink linework weight, and painterly gouache lighting of {ref_name}." if ref_name else ""
    return (
        "OVERPAINT THIS EXACT 3D FRAME 0 WITHOUT MOVING CAMERA, BUILDINGS, OR SILHOUETTES.\n"
        "Preserve 100% of the geometry, perspective, horizon line, lamppost placement, and vanishing points.\n"
        f"Target look: {core}{ref_clause}\n"
        "Style rules: authentic 1990s theatrical anime background painting (hand-inked dark sepia/charcoal linework, "
        "layered matte gouache brushwork, subtle film grain, moody rainy reflections, zero 3D CG plastic sheen, "
        "no added text or watermarks, crisp 16:9 composition)."
    )


def call_gemini_overpaint(frame0_path: Path, ref_path: Path | None, prompt: str) -> tuple[bool, str, Path | None]:
    """Optional live Nano Banana 3 overpaint call when GEMINI_API_KEY is configured."""
    api_key = load_env_key("GEMINI_API_KEY")
    if not api_key:
        return False, "GEMINI_API_KEY is not configured in .env", None

    model = load_env_key("NANOBANANA_MODEL") or "gemini-2.5-flash-image-preview"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"

    parts: list[dict[str, Any]] = [{"text": prompt}]
    f0_mime = mimetypes.guess_type(frame0_path.name)[0] or "image/png"
    parts.append({
        "inline_data": {
            "mime_type": f0_mime,
            "data": base64.b64encode(frame0_path.read_bytes()).decode("ascii"),
        }
    })
    if ref_path and ref_path.is_file():
        r_mime = mimetypes.guess_type(ref_path.name)[0] or "image/jpeg"
        parts.append({
            "inline_data": {
                "mime_type": r_mime,
                "data": base64.b64encode(ref_path.read_bytes()).decode("ascii"),
            }
        })

    body = json.dumps({
        "contents": [{"parts": parts}],
        "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
    }).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Never leak URL containing api_key
        return False, f"Gemini API returned HTTP {exc.code}", None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return False, f"Gemini API request failed: {type(exc).__name__}", None

    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                raw = base64.b64decode(inline["data"])
                mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                ext = ".png" if "png" in mime else ".jpg"
                out_path = UPLOAD_DIR / f"locked_style_{uuid.uuid4().hex[:8]}{ext}"
                out_path.write_bytes(raw)
                return True, f"Generated locked Frame 0 via {model}", out_path

    return False, "Gemini API responded without an image payload (use manual upload or check model access).", None


def parse_range_header(range_header: str, file_size: int) -> tuple[int, int] | None:
    """Parse HTTP Range header ('bytes=start-end'). Returns inclusive (start, end) or None if invalid."""
    if not range_header.startswith("bytes="):
        return None
    spec = range_header[6:].strip()
    if "," in spec:
        spec = spec.split(",", 1)[0].strip()
    m = re.fullmatch(r"(\d*)-(\d*)", spec)
    if not m:
        return None
    start_s, end_s = m.group(1), m.group(2)
    if not start_s and not end_s:
        return None
    if not start_s:
        suffix = int(end_s)
        if suffix <= 0:
            return None
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else file_size - 1
    if start >= file_size or end < start:
        return None
    end = min(end, file_size - 1)
    return start, end


class StudioHandler(BaseHTTPRequestHandler):
    server: StudioHTTPServer  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Suppress noisy polling logs unless verbose
        if self.server.verbose:
            sys.stderr.write(f"[{self.log_date_time_string()}] {fmt % args}\n")

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Filename")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, HEAD, OPTIONS")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        if length > 35 * 1024 * 1024:
            raise ValueError("Request body exceeds 35 MB limit")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Filename")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, HEAD, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path

        if route in ("/", "/index.html"):
            self._serve_file(STATIC_DIR / "index.html", content_type="text/html; charset=utf-8", cache="no-cache")
            return

        if route.startswith("/static/"):
            rel = route[len("/static/"):].lstrip("/")
            try:
                target = (STATIC_DIR / rel).resolve()
                target.relative_to(STATIC_DIR.resolve())
            except ValueError:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden"})
                return
            if not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Static file not found"})
                return
            self._serve_file(target, cache="public, max-age=60")
            return

        if route == "/api/health":
            self._send_json(HTTPStatus.OK, {
                "ok": True,
                "app": "Sundsvall PixRenderer Studio",
                "version": "1.0.0",
                "workspace": str(WORKSPACE_ROOT),
                "gemini_api_configured": bool(load_env_key("GEMINI_API_KEY")),
            })
            return

        if route == "/api/assets":
            self._send_json(HTTPStatus.OK, discover_assets())
            return

        if route == "/api/state":
            self._send_json(HTTPStatus.OK, self.server.state.get())
            return

        if route == "/api/job":
            self._send_json(HTTPStatus.OK, self.server.jobs.get_status())
            return

        if route == "/media":
            qs = urllib.parse.parse_qs(parsed.query)
            raw_path = (qs.get("path") or [""])[0]
            target = resolve_safe_path(raw_path)
            if target is None:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Path outside allowlisted workspace root"})
                return
            if not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Media file not found"})
                return
            self._serve_media_with_range(target)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {route}"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path

        if route == "/api/load_scene":
            try:
                payload = self._read_json()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            state, warnings = self.server.state.update(payload, source=str(payload.get("source") or "blender_addon"))
            self._send_json(HTTPStatus.OK, {"ok": True, "state": state, "warnings": warnings})
            return

        if route == "/api/render":
            try:
                payload = self._read_json()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            ok, code, result = self.server.jobs.start(payload)
            self._send_json(code, {"ok": ok, **result})
            return

        if route == "/api/cancel":
            ok, result = self.server.jobs.cancel()
            self._send_json(HTTPStatus.OK, {"ok": ok, **result})
            return

        if route == "/api/nanobanana_lock":
            try:
                payload = self._read_json()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._handle_nanobanana_lock(payload)
            return

        if route == "/api/upload_style_image":
            self._handle_upload_style_image()
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown POST route: {route}"})

    def _handle_nanobanana_lock(self, payload: dict[str, Any]) -> None:
        state = self.server.state.get()
        structure_raw = str(payload.get("structure_video") or state.get("structure_video") or "").strip()
        structure_path = resolve_safe_path(structure_raw)
        if not structure_path or not structure_path.is_file():
            self._send_json(HTTPStatus.BAD_REQUEST, {
                "error": f"Valid structure_video required to extract Frame 0 (got: {structure_raw or 'empty'})"
            })
            return

        ok, frame0_path, status_msg = extract_frame0(structure_path)
        if not ok or frame0_path is None:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Frame 0 extraction failed: {status_msg}"})
            return

        ref_raw = str(payload.get("reference_image") or state.get("reference_image") or "").strip()
        ref_path = resolve_safe_path(ref_raw) if ref_raw else None
        prompt_text = str(payload.get("prompt") or state.get("prompt_text") or "").strip()
        overpaint_prompt = build_nanobanana_prompt(prompt_text, ref_path.name if ref_path else "")

        has_key = bool(load_env_key("GEMINI_API_KEY"))
        response: dict[str, Any] = {
            "ok": True,
            "frame0_path": rel_path(frame0_path),
            "frame0_url": media_url(rel_path(frame0_path)),
            "extraction_status": status_msg,
            "reference_image": rel_path(ref_path) if ref_path and ref_path.is_file() else "",
            "reference_url": media_url(rel_path(ref_path)) if ref_path and ref_path.is_file() else "",
            "overpaint_prompt": overpaint_prompt,
            "gemini_api_configured": has_key,
            "api_status": "ready" if has_key else "manual_mode_no_key",
        }

        if payload.get("generate") and has_key:
            gen_ok, gen_msg, out_img = call_gemini_overpaint(frame0_path, ref_path, overpaint_prompt)
            response["generated"] = gen_ok
            response["generation_message"] = gen_msg
            if gen_ok and out_img:
                rel = rel_path(out_img)
                response["locked_image_path"] = rel
                response["locked_image_url"] = media_url(rel)
                self.server.state.update({"frame0_image": rel, "mode": "first-frame"}, source="nanobanana_api")

        self._send_json(HTTPStatus.OK, response)

    def _handle_upload_style_image(self) -> None:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        ctype = (self.headers.get("Content-Type") or "").lower()
        filename = "locked_style.png"
        raw_bytes: bytes = b""

        try:
            if "application/json" in ctype:
                data = self._read_json()
                filename = str(data.get("filename") or filename)
                b64 = str(data.get("data_base64") or "")
                if not b64:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "data_base64 is required."})
                    return
                if "," in b64 and b64.startswith("data:"):
                    b64 = b64.split(",", 1)[1]
                raw_bytes = base64.b64decode(b64)
            else:
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length <= 0 or length > 25 * 1024 * 1024:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid image upload size (max 25 MB)."})
                    return
                filename = self.headers.get("X-Filename") or filename
                raw_bytes = self.rfile.read(length)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Failed to parse upload: {exc}"})
            return

        if not raw_bytes:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Empty image upload."})
            return

        ext = Path(filename).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            ext = ".png"
        safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(filename).stem)[:36] or "locked_style"
        out_path = UPLOAD_DIR / f"{safe_stem}_{uuid.uuid4().hex[:6]}{ext}"
        out_path.write_bytes(raw_bytes)

        rel = rel_path(out_path)
        self.server.state.update({"frame0_image": rel, "mode": "first-frame"}, source="style_upload")
        self._send_json(HTTPStatus.OK, {
            "ok": True,
            "path": rel,
            "url": media_url(rel),
            "filename": out_path.name,
            "mode": "first-frame",
        })

    def _serve_file(self, path: Path, content_type: str | None = None, cache: str = "no-store") -> None:
        if not path.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found"})
            return
        data = path.read_bytes()
        ctype = content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _serve_media_with_range(self, path: Path) -> None:
        file_size = path.stat().st_size
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix.lower() == ".mp4":
            ctype = "video/mp4"
        range_header = self.headers.get("Range")

        if range_header:
            parsed = parse_range_header(range_header, file_size)
            if parsed is None:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            start, end = parsed
            length = end - start + 1
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if self.command == "HEAD":
                return
            self._stream_slice(path, start, length)
            return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_size))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        self._stream_slice(path, 0, file_size)

    def _stream_slice(self, path: Path, start: int, length: int) -> None:
        remaining = length
        chunk_size = 64 * 1024
        try:
            with path.open("rb") as f:
                f.seek(start)
                while remaining > 0:
                    chunk = f.read(min(chunk_size, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass


class StudioHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], verbose: bool = False) -> None:
        self.state = StudioState()
        self.jobs = RenderJobManager(self.state)
        self.verbose = verbose
        super().__init__(server_address, StudioHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sundsvall PixRenderer Studio local WebUI server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--verbose", action="store_true", help="Log every HTTP request")
    args = parser.parse_args()

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    RENDER_OUT_DIR.mkdir(parents=True, exist_ok=True)

    server = StudioHTTPServer((args.host, args.port), verbose=args.verbose)

    def _shutdown(signum: int, _frame: Any) -> None:
        print(f"\n[studio] Caught signal {signum}, shutting down cleanly...", flush=True)
        server.jobs.shutdown()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(
        f"[studio] Sundsvall PixRenderer Studio listening on http://{args.host}:{args.port}\n"
        f"[studio] Workspace root: {WORKSPACE_ROOT}\n"
        f"[studio] Render Python : {pick_python_executable()}\n"
        f"[studio] Gemini API key: {'configured' if load_env_key('GEMINI_API_KEY') else 'not set (manual upload mode)'}",
        flush=True,
    )
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
