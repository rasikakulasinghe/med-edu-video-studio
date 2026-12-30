#!/usr/bin/env python3
"""Shared utilities for med-edu-video-studio CLI scripts."""

from __future__ import annotations

import datetime as dt
import functools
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

_HEX_COLOR_RE = re.compile(r"^#?(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "med-video-project"


def is_valid_hex_color(value: str) -> bool:
    return bool(value and _HEX_COLOR_RE.match(value.strip()))


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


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


def scene_content_hash(
    scene: dict[str, Any],
    project: dict[str, Any],
    project_dir: Path | None = None,
) -> str:
    """Deterministic SHA-256 hash of a scene's render-relevant specification."""
    clinical = project.get("clinical", {})
    video = project.get("video", {})
    payload: dict[str, Any] = {
        "scene_id": scene.get("scene_id"),
        "chapter": scene.get("chapter"),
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
        "mode": video.get("mode"),
        "engines_3d": video.get("engines_3d", []),
        "aspect_ratio": video.get("aspect_ratio"),
        "width": video.get("width"),
        "height": video.get("height"),
        "fps": video.get("fps"),
        "brand_kit": project.get("brand_kit"),
        "specialty": clinical.get("specialty"),
        "show_on_screen_citations": clinical.get("show_on_screen_citations", True),
    }
    base_dir = project_dir if project_dir is not None else Path(".")
    brand_file = base_dir / "brand.json"
    if project_dir is not None and brand_file.exists() and brand_file.is_file():
        bst = brand_file.stat()
        payload["brand_mtime_ns"] = bst.st_mtime_ns
        payload["brand_size"] = bst.st_size

    asset_path = scene.get("asset_path")
    if asset_path:
        resolved = Path(asset_path)
        if not resolved.is_absolute():
            resolved = base_dir / asset_path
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
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return (128, 128, 128)


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    channels = []
    for c in (r / 255.0, g / 255.0, b / 255.0):
        channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def escape_ffmpeg_concat_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg concat demuxer single-quoted lines."""
    return path.resolve().as_posix().replace("'", "'\\''")


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for unquoted FFmpeg filter options (e.g. ass=filename=...)."""
    s = path.resolve().as_posix()
    for ch in ("\\", ":", "'", "[", "]", ",", ";", " "):
        s = s.replace(ch, f"\\{ch}")
    return s


@functools.lru_cache(maxsize=32)
def load_ttf_font(size: int, bold: bool = False) -> Any:
    """Load a crisp cross-platform TrueType sans-serif font for Pillow rendering."""
    from PIL import ImageFont

    regular_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    bold_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    candidates = (bold_candidates + regular_candidates) if bold else (regular_candidates + bold_candidates)
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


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
        val = float(res.stdout.strip())
        return val if val >= 0 else None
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
    video = project.get("video", {})
    valid_modes = {"motion_graphic", "still_image", "broll_clip", "3d_anatomy"}
    mode = video.get("mode")
    if mode not in valid_modes:
        errors.append(f"Invalid video.mode '{mode}'; must be one of {sorted(valid_modes)}")
    valid_aspects = {"16:9", "9:16", "1:1"}
    aspect = video.get("aspect_ratio")
    if aspect not in valid_aspects:
        errors.append(f"Invalid video.aspect_ratio '{aspect}'; must be 16:9, 9:16, or 1:1")
    fps = video.get("fps")
    if fps not in {24, 30, 60}:
        errors.append(f"Invalid video.fps '{fps}'; must be 24, 30, or 60")
    dur = video.get("target_duration_sec")
    if not isinstance(dur, (int, float)) or dur <= 0 or dur > 3600:
        errors.append(f"Invalid video.target_duration_sec '{dur}'; must be in (0, 3600]")
    valid_sound = {"silent", "narration_only", "narration_sfx_music"}
    if project.get("audio", {}).get("sound_mode") not in valid_sound:
        errors.append("Invalid audio.sound_mode")
    valid_subs = {"off", "burned_in", "soft_srt_vtt", "both"}
    if project.get("subtitles", {}).get("mode") not in valid_subs:
        errors.append("Invalid subtitles.mode")
    return errors


def lint_storyboard_pedagogy(scenes: list[dict[str, Any]], sound_mode: str = "narration_only") -> list[str]:
    """Check postgraduate pedagogical pacing (WPM) and visual slide-density guardrails."""
    warnings: list[str] = []
    for sc in scenes:
        sid = str(sc.get("scene_id") or "?")
        try:
            dur = float(sc.get("duration_sec") or 0.0)
        except (TypeError, ValueError):
            dur = 0.0

        if dur > 0:
            if sound_mode == "silent":
                txt = (sc.get("on_screen_text") or sc.get("subtitle_text") or "").strip()
                words = len(txt.split())
                wpm = words / (dur / 60.0)
                if words >= 8 and wpm > 190.0:
                    warnings.append(
                        f"Scene {sid} silent reading pace is dense ({wpm:.0f} WPM; target <= 190 WPM with visual buffer)."
                    )
            else:
                txt = (sc.get("narration") or sc.get("subtitle_text") or "").strip()
                words = len(txt.split())
                wpm = words / (dur / 60.0)
                if words >= 6 and wpm > 165.0:
                    warnings.append(
                        f"Scene {sid} narration pacing is rushed ({wpm:.0f} WPM; target 130–165 WPM for medical clarity)."
                    )
                elif words >= 6 and dur >= 5.0 and wpm < 95.0:
                    warnings.append(
                        f"Scene {sid} narration pacing is slow ({wpm:.0f} WPM; check for excess dead air)."
                    )

        on_screen = (sc.get("on_screen_text") or "").strip()
        os_words = len(on_screen.split())
        if os_words > 18:
            warnings.append(
                f"Scene {sid} on_screen_text has {os_words} words (recommend <= 18 words to prevent slide clutter)."
            )

        callouts = sc.get("callouts") or []
        if isinstance(callouts, list) and len(callouts) > 4:
            warnings.append(
                f"Scene {sid} has {len(callouts)} callouts (recommend <= 4 callouts per scene)."
            )
    return warnings
