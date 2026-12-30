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
import sys
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = SKILL_ROOT / "templates"
BRANDS_DIR = TEMPLATES_DIR / "brands"
GLOSSARIES_DIR = TEMPLATES_DIR / "glossaries"
USER_BRANDS_DIR = Path.home() / ".config" / "med-edu-video-studio" / "brands"

_HEX_COLOR_RE = re.compile(r"^#?(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
_SCENE_ID_RE = re.compile(r"^S[0-9]{2,3}$")
_PHI_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("MRN / Medical Record Number", re.compile(r"\b(?:MRN|Medical\s+Record\s*(?:No\.?|#|Number)?)\s*[:#-]?\s*[A-Z0-9-]{4,}\b", re.IGNORECASE)),
    ("SSN-like identifier", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("Date of birth", re.compile(r"\b(?:DOB|Date\s+of\s+Birth)\s*[:#-]?\s*\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\b", re.IGNORECASE)),
    ("Patient name tag", re.compile(r"\bPatient\s+Name\s*:\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+")),
)


def configure_utf8_stdio() -> None:
    """Prevent Windows cp1252 crashes when printing Unicode clinical symbols (·, →, ≥, ±, ²)."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


configure_utf8_stdio()


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "med-video-project"


def is_valid_hex_color(value: str) -> bool:
    return bool(value and _HEX_COLOR_RE.match(value.strip()))


def normalize_hex_color(value: str, fallback: str = "#0B1220") -> str:
    """Validate and normalize a hex color to canonical #RRGGBB (prevents FFmpeg filter injection)."""
    if not isinstance(value, str) or not is_valid_hex_color(value):
        return fallback
    c = value.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return f"#{c.upper()}"


def is_valid_scene_id(scene_id: str) -> bool:
    return bool(isinstance(scene_id, str) and _SCENE_ID_RE.match(scene_id))


def resolve_safe_subpath(base_dir: Path, target: str | Path) -> Path:
    """Resolve target under base_dir and reject path traversal or symlink escapes."""
    base_real = base_dir.resolve()
    raw_path = Path(target)
    candidate = raw_path if raw_path.is_absolute() else (base_real / raw_path)
    resolved = candidate.resolve()
    try:
        resolved.relative_to(base_real)
    except ValueError as exc:
        raise ValueError(f"Unsafe path outside project workspace: '{target}' -> '{resolved}'") from exc
    return resolved


def detect_phi_warnings(text: str) -> list[str]:
    """Lightweight heuristic scan for potential patient PHI patterns before cloud API submission."""
    if not text:
        return []
    hits: list[str] = []
    for label, pat in _PHI_PATTERNS:
        if pat.search(text):
            hits.append(label)
    return hits


def is_offline_mode() -> bool:
    return os.environ.get("MED_EDU_OFFLINE", "").strip().lower() in {"1", "true", "yes"}


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in {path} (line {exc.lineno}, col {exc.colno}): {exc.msg}") from exc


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
    data = load_json(project_file)
    if not isinstance(data, dict):
        raise ValueError(f"project.json in {project_dir} must be a JSON object.")
    return data


def save_project(project_dir: Path, project: dict[str, Any]) -> None:
    project["updated_at"] = utc_now()
    save_json(project_dir / "project.json", project)


def find_brand_kit(kit_id: str) -> Path | None:
    """Safely look up a brand kit by validated ID (rejects path traversal like '../')."""
    if not isinstance(kit_id, str) or not _SAFE_ID_RE.match(kit_id.strip()):
        return None
    clean_id = kit_id.strip()
    for base in (USER_BRANDS_DIR, BRANDS_DIR):
        if not base.exists():
            continue
        candidate = (base / f"{clean_id}.json").resolve()
        try:
            candidate.relative_to(base.resolve())
        except ValueError:
            continue
        if candidate.is_file():
            return candidate
    return None


def _sanitize_brand_palette(brand: dict[str, Any]) -> dict[str, Any]:
    """Ensure every palette color in a loaded brand kit is a safe #RRGGBB hex string."""
    pal = brand.get("palette")
    if not isinstance(pal, dict):
        return brand
    defaults = {
        "background": "#0B1220",
        "surface": "#131F33",
        "surface_alt": "#1B2B45",
        "grid_line": "#1E293B",
        "text_primary": "#F1F5F9",
        "text_secondary": "#CBD5E1",
        "accent_primary": "#38BDF8",
        "accent_secondary": "#F59E0B",
        "clinical_positive": "#34D399",
        "clinical_alert": "#F87171",
    }
    for key, fallback in defaults.items():
        if key in pal:
            pal[key] = normalize_hex_color(str(pal[key]), fallback)
    if isinstance(pal.get("data_series"), list):
        pal["data_series"] = [normalize_hex_color(str(c), "#38BDF8") for c in pal["data_series"]]
    return brand


def load_brand_kit(project_dir: Path, kit_id: str | None = None) -> dict[str, Any]:
    local_copy = project_dir / "brand.json"
    if local_copy.exists() and kit_id is None:
        return _sanitize_brand_palette(load_json(local_copy))
    target_id = kit_id or "clinical-dark-studio"
    path = find_brand_kit(target_id)
    if path is None:
        raise FileNotFoundError(f"Brand kit '{target_id}' not found.")
    return _sanitize_brand_palette(load_json(path))


def unique_dest_path(dest_dir: Path, filename: str, src_path: Path | None = None) -> Path:
    """Return a non-colliding path inside dest_dir (reuses exact same file, suffixes duplicates)."""
    safe_name = Path(filename).name or "asset"
    candidate = dest_dir / safe_name
    if not candidate.exists():
        return candidate
    if src_path is not None and candidate.resolve() == src_path.resolve():
        return candidate
    # Reuse if byte-identical to avoid needless duplicates
    if src_path is not None and src_path.is_file() and candidate.is_file():
        if src_path.stat().st_size == candidate.stat().st_size:
            h1 = hashlib.sha256(src_path.read_bytes()).digest()
            h2 = hashlib.sha256(candidate.read_bytes()).digest()
            if h1 == h2:
                return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    idx = 2
    while True:
        alt = dest_dir / f"{stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
        idx += 1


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
        "fade_edges": bool(scene.get("fade_edges", False)),
        "camera": scene.get("camera"),
        "cutaway": scene.get("cutaway"),
        "motion": scene.get("motion"),
        "model_rotation": scene.get("model_rotation"),
        "preserve_scale": scene.get("preserve_scale"),
        "scale_bar": scene.get("scale_bar"),
        "custom_scene_script": scene.get("custom_scene_script"),
        "mode": video.get("mode"),
        "scene_style": video.get("scene_style"),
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

    for path_key, hash_prefix in (("asset_path", "asset"), ("custom_scene_script", "script")):
        raw_p = scene.get(path_key)
        if raw_p:
            resolved = Path(raw_p)
            if not resolved.is_absolute():
                resolved = base_dir / raw_p
            if resolved.exists() and resolved.is_file():
                st = resolved.stat()
                payload[f"{hash_prefix}_mtime_ns"] = st.st_mtime_ns
                payload[f"{hash_prefix}_size"] = st.st_size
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


@functools.lru_cache(maxsize=64)
def load_ttf_font(size: int, bold: bool = False) -> Any:
    """Load a crisp cross-platform TrueType sans-serif font for Pillow rendering."""
    from PIL import ImageFont

    size = max(10, int(size))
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


def find_browser_binary() -> str | None:
    """Locate Chrome/Chromium/Edge on PATH or standard Windows/macOS install locations."""
    found = which_any("google-chrome", "chromium", "chromium-browser", "chrome", "msedge")
    if found:
        return found
    sys_name = platform.system().lower()
    extra: list[str] = []
    if sys_name == "windows":
        prog = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        prog86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")
        extra = [
            os.path.join(prog, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(prog86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(prog, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(prog86, "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
    elif sys_name == "darwin":
        extra = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
    for path in extra:
        if path and os.path.isfile(path):
            return path
    return None


def probe_media_duration(media_path: Path) -> float | None:
    ffprobe = which_any("ffprobe", "ffprobe.exe")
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
        "ffmpeg": which_any("ffmpeg", "ffmpeg.exe"),
        "ffprobe": which_any("ffprobe", "ffprobe.exe"),
        "node": which_any("node", "node.exe"),
        "npm": which_any("npm.cmd", "npm"),
        "blender": which_any("blender", "blender.exe"),
        "chrome": find_browser_binary(),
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
