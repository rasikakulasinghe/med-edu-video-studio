#!/usr/bin/env python3
"""Shared utilities for med-edu-video-studio CLI scripts."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = SKILL_ROOT / "templates"
BRANDS_DIR = TEMPLATES_DIR / "brands"
GLOSSARIES_DIR = TEMPLATES_DIR / "glossaries"
USER_BRANDS_DIR = Path.home() / ".config" / "med-edu-video-studio" / "brands"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "med-video-project"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    tmp.replace(path)


def load_project(project_dir: Path) -> dict[str, Any]:
    project_file = project_dir / "project.json"
    if not project_file.exists():
        raise FileNotFoundError(f"project.json not found in {project_dir}")
    return load_json(project_file)


def save_project(project_dir: Path, project: dict[str, Any]) -> None:
    project["updated_at"] = utc_now()
    save_json(project_dir / "project.json", project)


def find_brand_kit(kit_id: str) -> Path | None:
    for base in (USER_BRANDS_DIR, BRANDS_DIR):
        candidate = base / f"{kit_id}.json"
        if candidate.exists():
            return candidate
    return None


def load_brand_kit(project_dir: Path, kit_id: str | None = None) -> dict[str, Any]:
    local_copy = project_dir / "brand.json"
    if local_copy.exists() and kit_id is None:
        return load_json(local_copy)
    target_id = kit_id or "clinical-dark-studio"
    path = find_brand_kit(target_id)
    if path is None:
        raise FileNotFoundError(f"Brand kit '{target_id}' not found.")
    return load_json(path)


def scene_content_hash(scene: dict[str, Any], project: dict[str, Any]) -> str:
    """Deterministic SHA-256 hash of a scene's render-relevant specification."""
    payload = {
        "scene_id": scene.get("scene_id"),
        "title": scene.get("title"),
        "duration_sec": scene.get("duration_sec"),
        "on_screen_text": scene.get("on_screen_text"),
        "clinical_teaching_point": scene.get("clinical_teaching_point"),
        "visual_directive": scene.get("visual_directive"),
        "engine_override": scene.get("engine_override"),
        "anatomy_preset": scene.get("anatomy_preset"),
        "asset_path": scene.get("asset_path"),
        "callouts": scene.get("callouts", []),
        "citation_tag": scene.get("citation_tag"),
        "mode": project.get("video", {}).get("mode"),
        "engines_3d": project.get("video", {}).get("engines_3d", []),
        "aspect_ratio": project.get("video", {}).get("aspect_ratio"),
        "width": project.get("video", {}).get("width"),
        "height": project.get("video", {}).get("height"),
        "fps": project.get("video", {}).get("fps"),
        "brand_kit": project.get("brand_kit"),
    }
    asset_path = scene.get("asset_path")
    if asset_path:
        resolved = Path(asset_path)
        if not resolved.is_absolute():
            resolved = Path(".") / asset_path
        if resolved.exists() and resolved.is_file():
            st = resolved.stat()
            payload["asset_mtime_ns"] = st.st_mtime_ns
            payload["asset_size"] = st.st_size
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return (128, 128, 128)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    channels = []
    for c in (r / 255.0, g / 255.0, b / 255.0):
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def which_any(*names: str) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def probe_media_duration(media_path: Path) -> float | None:
    ffprobe = which_any("ffprobe")
    if not ffprobe or not media_path.exists():
        return None
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    try:
        return float(res.stdout.strip())
    except ValueError:
        return None


def detect_hardware() -> dict[str, Any]:
    sys_name = platform.system().lower()
    gpu_info = "none"
    has_gpu = False
    if which_any("nvidia-smi"):
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and res.stdout.strip():
            has_gpu = True
            gpu_info = res.stdout.strip().splitlines()[0]
    elif sys_name == "darwin" and platform.machine() == "arm64":
        has_gpu = True
        gpu_info = "Apple Silicon Metal GPU"
    return {
        "os": sys_name,
        "arch": platform.machine(),
        "cpu_count": os.cpu_count() or 2,
        "has_gpu": has_gpu,
        "gpu": gpu_info,
        "ffmpeg": which_any("ffmpeg"),
        "ffprobe": which_any("ffprobe"),
        "node": which_any("node"),
        "npm": which_any("npm"),
        "blender": which_any("blender"),
        "chrome": which_any("google-chrome", "chromium", "chromium-browser", "chrome"),
    }


def validate_project_basic(project: dict[str, Any]) -> list[str]:
    """Lightweight stdlib structural validator (works even without jsonschema installed)."""
    errors: list[str] = []
    required_top = [
        "schema_version",
        "project_id",
        "title",
        "stage",
        "video",
        "audio",
        "subtitles",
        "clinical",
        "brand_kit",
        "gates",
        "scenes",
    ]
    for key in required_top:
        if key not in project:
            errors.append(f"Missing top-level field: {key}")
    valid_modes = {"motion_graphic", "still_image", "broll_clip", "3d_anatomy"}
    mode = project.get("video", {}).get("mode")
    if mode not in valid_modes:
        errors.append(f"Invalid video.mode '{mode}'; must be one of {sorted(valid_modes)}")
    valid_aspects = {"16:9", "9:16"}
    aspect = project.get("video", {}).get("aspect_ratio")
    if aspect not in valid_aspects:
        errors.append(f"Invalid video.aspect_ratio '{aspect}'; must be 16:9 or 9:16")
    valid_sound = {"silent", "narration_only", "narration_sfx_music"}
    if project.get("audio", {}).get("sound_mode") not in valid_sound:
        errors.append("Invalid audio.sound_mode")
    valid_subs = {"off", "burned_in", "soft_srt_vtt", "both"}
    if project.get("subtitles", {}).get("mode") not in valid_subs:
        errors.append("Invalid subtitles.mode")
    return errors
