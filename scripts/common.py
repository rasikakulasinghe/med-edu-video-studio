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
SOUND_MODES = ("silent", "narration_only", "narration_sfx_music", "music_only")
VOICE_MODES = frozenset({"narration_only", "narration_sfx_music"})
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


def load_storyboard(project_dir: Path) -> dict[str, Any]:
    """storyboard.json as {"scenes": [...]}; a clear message when it is missing or has another shape."""
    path = project_dir / "storyboard.json"
    if not path.exists():
        raise FileNotFoundError(f"storyboard.json not found in {project_dir}")
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        raise ValueError('storyboard.json must be an object with a list of scenes: { "scenes": [ ... ] }.')
    if not all(isinstance(s, dict) for s in data["scenes"]):
        raise ValueError("every entry of scenes in storyboard.json must be an object { ... }.")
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


# Scene fields that never change the picture (timing cursors, narration, and values written by the tools).
STATUS_FIELDS = frozenset({
    "start_sec", "preview_image", "content_hash", "rendered_hash", "render_status", "chunk_path", "preview_hash",
    "render_engine", "fallback_used", "accept_fallback", "voice_sec", "preview_note", "unpointed_labels",
})
SPOKEN_FIELDS = frozenset({"narration", "subtitle_text"})
# Bump when the renderers change what an unchanged storyboard looks like, so old chunks are re-rendered.
RENDER_REVISION = 5


@functools.lru_cache(maxsize=512)
def _digest_cached(path: str, mtime_ns: int, size: int) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def file_digest(path: Path) -> str | None:
    """SHA-256 of a file's content (cached by path, mtime and size)."""
    if not path.is_file():
        return None
    st = path.stat()
    return _digest_cached(str(path.resolve()), st.st_mtime_ns, st.st_size)


def mesh_companion_refs(mesh: Path) -> list[str]:
    """Relative paths of the files a .gltf or .obj needs (buffers, material libraries, textures)."""
    if mesh.suffix.lower() not in {".gltf", ".obj"} or not mesh.is_file():
        return []
    st = mesh.stat()
    return list(_companion_refs_cached(str(mesh), st.st_mtime_ns, st.st_size))


@functools.lru_cache(maxsize=64)
def _companion_refs_cached(path: str, mtime_ns: int, size: int) -> tuple[str, ...]:
    mesh = Path(path)
    refs: set[str] = set()
    try:
        if mesh.suffix.lower() == ".gltf":
            data = json.loads(mesh.read_text(encoding="utf-8"))
            for group in ("buffers", "images"):
                for entry in data.get(group, []) or []:
                    uri = entry.get("uri", "")
                    if uri and not uri.startswith("data:") and "://" not in uri:
                        refs.add(uri)
        elif mesh.suffix.lower() == ".obj":
            for line in mesh.read_text(encoding="utf-8", errors="ignore").splitlines():
                if not line.strip().lower().startswith("mtllib "):
                    continue
                mtl_name = line.strip().split(None, 1)[1].strip()
                refs.add(mtl_name)
                mtl = mesh.parent / mtl_name
                if mtl.is_file():
                    for mline in mtl.read_text(encoding="utf-8", errors="ignore").splitlines():
                        parts = mline.strip().split(None, 1)
                        if len(parts) == 2 and parts[0].lower().startswith("map_"):
                            refs.add(parts[1].strip())
    except (OSError, ValueError, AttributeError):
        pass
    return tuple(sorted(refs))


def scene_source_files(scene: dict[str, Any], base_dir: Path) -> dict[str, Path]:
    """Every file a scene's picture depends on: asset, mesh companions and custom scene scripts."""
    out: dict[str, Path] = {}

    def _abs(raw: Any) -> Path:
        p = Path(str(raw))
        return p if p.is_absolute() else base_dir / p

    if scene.get("asset_path"):
        asset = _abs(scene["asset_path"])
        out["asset"] = asset
        if asset.is_file():
            for ref in mesh_companion_refs(asset):
                out[f"companion:{ref}"] = asset.parent / ref
    if scene.get("anatomy_model"):
        # The review is part of the record, so a sign-off redraws the scene without its "not reviewed" mark.
        folder = SKILL_ROOT / "assets" / "anatomy" / str(scene["anatomy_model"])
        out["library_model"], out["library_record"] = folder / "model.glb", folder / "model.json"
    if scene.get("custom_scene_script"):
        out["script"] = _abs(scene["custom_scene_script"])
    else:
        # The 3D engines pick these up by name without the storyboard mentioning them.
        for ext in ("mjs", "py"):
            out[f"script:{ext}"] = base_dir / "scenes" / f"{scene.get('scene_id')}.{ext}"
    return out


def _scene_payload(
    scene: dict[str, Any], project: dict[str, Any], project_dir: Path | None, skip: frozenset[str]
) -> dict[str, Any]:
    clinical = project.get("clinical", {})
    video = project.get("video", {})
    base_dir = project_dir if project_dir is not None else Path(".")
    payload: dict[str, Any] = {
        "scene": {k: v for k, v in scene.items() if k not in skip and v is not None},
        "video": {k: video.get(k) for k in ("mode", "scene_style", "engines_3d", "aspect_ratio", "width", "height", "fps")},
        "brand_kit": project.get("brand_kit"),
        "specialty": clinical.get("specialty"),
        "show_on_screen_citations": clinical.get("show_on_screen_citations", True),
        "show_medical_disclaimer": clinical.get("show_medical_disclaimer", True),
        # Burned-in captions reserve a band of the frame, so they change the layout of the picture.
        "captions_burned": project.get("subtitles", {}).get("mode") in {"burned_in", "both"},
        "files": {k: file_digest(p) for k, p in scene_source_files(scene, base_dir).items()},
    }
    if project_dir is not None:
        payload["brand_file"] = file_digest(base_dir / "brand.json")
    return payload


def _hash_payload(payload: dict[str, Any], length: int) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:length]


def scene_content_hash(
    scene: dict[str, Any],
    project: dict[str, Any],
    project_dir: Path | None = None,
) -> str:
    """Hash of everything that changes a scene's picture; a different hash means the chunk is stale."""
    payload = _scene_payload(scene, project, project_dir, STATUS_FIELDS | SPOKEN_FIELDS)
    payload["revision"] = RENDER_REVISION
    return _hash_payload(payload, 16)


def scene_preview_hash(scene: dict[str, Any], project: dict[str, Any], project_dir: Path | None = None) -> str:
    """Hash of what a preview shows. The length of a scene is not in it, so fitting it to a voice keeps the preview."""
    payload = _scene_payload(scene, project, project_dir, STATUS_FIELDS | SPOKEN_FIELDS | {"duration_sec"})
    payload["video"].pop("fps", None)
    payload["revision"] = RENDER_REVISION
    return _hash_payload(payload, 16)


def scene_approval_hash(scene: dict[str, Any], project: dict[str, Any], project_dir: Path | None = None) -> str:
    """Hash of what the person approved: picture, words and sources, but not the length of the scene."""
    payload = _scene_payload(scene, project, project_dir, STATUS_FIELDS | {"duration_sec"})
    payload["video"].pop("fps", None)
    payload.pop("captions_burned", None)
    return _hash_payload(payload, 24)


def approve_storyboard(project: dict[str, Any], scenes: list[dict[str, Any]], project_dir: Path) -> None:
    """Record Gate 2 together with a fingerprint of exactly what was approved."""
    gates = project.setdefault("gates", {})
    gates["storyboard_approved"] = True
    gates["storyboard_approved_at"] = utc_now()
    gates["approved_scenes"] = [
        {"scene_id": s.get("scene_id"), "hash": scene_approval_hash(s, project, project_dir)} for s in scenes
    ]


# Every setting the user can choose: name for --asked, what to call it, how to read its value.
SETTINGS: tuple[tuple[str, str, Any], ...] = (
    ("visuals", "kind of visuals", lambda p: p["video"]["mode"].replace("_", " ")),
    ("length", "length", lambda p: f"{p['video']['target_duration_sec']:g} s"),
    ("shape", "shape", lambda p: p["video"]["aspect_ratio"]),
    ("quality", "size and frame rate", lambda p: f"{p['video']['resolution']}, {p['video']['fps']} fps"),
    ("sound", "sound", lambda p: p["audio"]["sound_mode"].replace("_", " ")),
    ("voice", "voice", lambda p: p["audio"]["tts_provider"] if p["audio"]["sound_mode"] in VOICE_MODES and p["audio"]["tts_provider"] != "user_upload" else None),
    ("music", "music and effects", lambda p: f"{p['audio']['background_music']} / {p['audio']['event_sfx']}" if "music" in p["audio"]["sound_mode"] else None),
    ("subtitles", "subtitles", lambda p: p["subtitles"]["mode"].replace("_", " ")),
    ("theme", "colours", lambda p: p["brand_kit"]),
    ("level", "level", lambda p: p["intake"]["target_level"]),
)


def settings_not_asked(project: dict[str, Any]) -> list[str]:
    """'label: value' of every setting that the user neither chose nor left to the skill."""
    who = project.get("decisions")
    if not isinstance(who, dict):  # made by an older version
        return []
    rows = [(label, read(project)) for key, label, read in SETTINGS if who.get(key) == "default"]
    return [f"{label}: {value}" for label, value in rows if value]


def approval_problem(project: dict[str, Any], scenes: list[dict[str, Any]], project_dir: Path) -> str | None:
    """Return why the storyboard is not approved as it stands now, or None when the approval still holds."""
    gates = project.get("gates", {})
    if not gates.get("storyboard_approved"):
        return "the storyboard has not been approved yet"
    approved = gates.get("approved_scenes")
    if not approved:
        return "the approval was recorded by an older version that did not store what was approved"
    old = {a.get("scene_id"): a.get("hash") for a in approved}
    now = {s.get("scene_id"): scene_approval_hash(s, project, project_dir) for s in scenes}
    changed = [str(k) for k in now if k in old and old[k] != now[k]]
    added = [str(k) for k in now if k not in old]
    removed = [str(k) for k in old if k not in now]
    parts = []
    if changed:
        parts.append(f"changed since approval: {', '.join(changed)}")
    if added:
        parts.append(f"added since approval: {', '.join(added)}")
    if removed:
        parts.append(f"removed since approval: {', '.join(removed)}")
    if not parts and [a.get("scene_id") for a in approved] != [s.get("scene_id") for s in scenes]:
        parts.append("the scene order changed since approval")
    return "; ".join(parts) or None


def gate_2_blocked(project: dict[str, Any], scenes: list[dict[str, Any]], project_dir: Path) -> bool:
    """Print the Gate 2 block, if any. Every step that spends money or makes final media calls this."""
    problem = approval_problem(project, scenes, project_dir)
    if problem is None:
        return False
    print(
        f"BLOCKED (Gate 2): {problem}. Show the storyboard to the user again, and once they approve it run "
        f"storyboard_build.py {project_dir} --approve.",
        file=sys.stderr,
    )
    return True


def narration_text(scene: dict[str, Any]) -> str:
    return str(scene.get("narration") or "").strip()


def narration_fingerprint(scenes: list[dict[str, Any]]) -> str:
    """Hash of the spoken words and scene lengths; a generated voice only fits the storyboard it was made for."""
    joined = "\n".join(f"{float(s.get('duration_sec') or 0):.3f} {' '.join(narration_text(s).split())}" for s in scenes)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


TTS_PROVIDERS = frozenset({"kokoro", "gemini", "elevenlabs"})


def voice_problem(project: dict[str, Any], scenes: list[dict[str, Any]], project_dir: Path) -> str | None:
    """Return why build/voice.wav cannot be used for this storyboard, or None."""
    audio = project.get("audio", {})
    if audio.get("sound_mode") not in VOICE_MODES:
        return None
    if not (project_dir / "build" / "voice.wav").exists():
        return "build/voice.wav is missing; run audio_pipeline.py first"
    if audio.get("tts_provider") in TTS_PROVIDERS and audio.get("voice_for") != narration_fingerprint(scenes):
        return "the narration or a scene length changed after the voice was made; run audio_pipeline.py --tts again (only changed scenes are remade)"
    return None


def subtitle_fingerprint(project: dict[str, Any], scenes: list[dict[str, Any]]) -> str:
    """Hash of everything the subtitles depend on, stored when they are built."""
    cfg = {k: v for k, v in project.get("subtitles", {}).items() if k != "built_for"}
    rows = [
        [s.get("scene_id"), s.get("duration_sec"), s.get("subtitle_text"), s.get("narration"), s.get("on_screen_text"), s.get("voice_sec")]
        for s in scenes
    ]
    video = project.get("video", {})
    return _hash_payload({"cfg": cfg, "rows": rows, "size": [video.get("width"), video.get("height")]}, 16)


def delivery_fingerprint(project: dict[str, Any], scenes: list[dict[str, Any]], project_dir: Path) -> str:
    """Hash of everything that goes into final.mp4, so QA can tell a current file from an old one."""
    audio = {k: v for k, v in project.get("audio", {}).items() if k not in {"voice_wav", "words_json"}}
    return _hash_payload({
        "scenes": [[s.get("scene_id"), scene_content_hash(s, project, project_dir)] for s in scenes],
        "audio": audio,
        "voice": file_digest(project_dir / "build" / "voice.wav") if audio.get("sound_mode") in VOICE_MODES else None,
        "subtitles": subtitle_fingerprint(project, scenes) if project.get("subtitles", {}).get("mode") != "off" else None,
    }, 16)


def audio_peak_db(path: Path) -> float | None:
    """Loudest sample of an audio file in dBFS (None when it cannot be measured)."""
    ffmpeg = which_any("ffmpeg", "ffmpeg.exe")
    if not ffmpeg:
        return None
    res = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True
    )
    match = re.search(r"max_volume:\s*(-?[\d.]+|-inf)\s*dB", res.stderr)
    return float(match.group(1)) if match else None


SILENCE_DB = -50.0


def callout_text(callout: Any) -> str:
    """A callout is either a string or {"text": ..., "anchor": ...}."""
    if isinstance(callout, dict):
        return str(callout.get("text") or "").strip()
    return str(callout or "").strip()


def callout_texts(scene: dict[str, Any]) -> list[str]:
    return [t for t in (callout_text(c) for c in scene.get("callouts") or []) if t]


def unresolved_markers(project_dir: Path) -> dict[str, int]:
    """Count TODO/TBD/UNVERIFIED/FIXME markers in the facts, licence, storyboard and script files."""
    words_pat = r"\b(?:TODO|TBD|UNVERIFIED|FIXME)\b"
    pat = re.compile(words_pat)  # capitals only in running text: "todo" is an ordinary word in Spanish
    counts: dict[str, int] = {}
    for name in ("clinical_facts.md", "assets_license.md", "script.txt"):
        path = project_dir / name
        if path.exists():
            flags = re.IGNORECASE if path.suffix == ".md" else 0
            n = len(re.findall(words_pat, path.read_text(encoding="utf-8"), flags))
            if n:
                counts[name] = n
    sb = project_dir / "storyboard.json"
    if sb.exists():
        try:
            scenes = load_json(sb).get("scenes", [])
        except (ValueError, AttributeError):
            scenes = []
        words = json.dumps(
            [{k: v for k, v in s.items() if k not in STATUS_FIELDS} for s in scenes if isinstance(s, dict)],
            ensure_ascii=False,
        )
        n = len(pat.findall(words))
        if n:
            counts["storyboard.json"] = n
    return counts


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


FONTS_DIR = SKILL_ROOT / "assets" / "fonts"
# Bundled, so labels look the same on every machine and Sinhala, Tamil, Greek and math signs always draw.
_FONT_STACK: tuple[tuple[str, str], ...] = (
    ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf"),
    ("NotoSansSinhala-Regular.ttf", "NotoSansSinhala-Bold.ttf"),
    ("NotoSansTamil-Regular.ttf", "NotoSansTamil-Bold.ttf"),
    ("NotoSansMath-Regular.ttf", "NotoSansMath-Regular.ttf"),
)
# Other scripts fall back to a font of the machine when it has one.
_SYSTEM_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/Nirmala.ttf",
    "C:/Windows/Fonts/arial.ttf",
)


@functools.lru_cache(maxsize=512)
def _open_font(path: str, size: int) -> Any:
    from PIL import ImageFont

    return ImageFont.truetype(path, size=size)


@functools.lru_cache(maxsize=8)
def font_files(bold: bool = False) -> tuple[str, ...]:
    """Font files to try, in order, for each piece of text."""
    found = [str(FONTS_DIR / pair[1 if bold else 0]) for pair in _FONT_STACK]
    return tuple(p for p in (*found, *_SYSTEM_FONTS) if os.path.exists(p))


def load_ttf_font(size: int, bold: bool = False) -> Any:
    """Load the main sans-serif font. For text that may hold other scripts use overlay.draw_text."""
    from PIL import ImageFont

    size = max(10, int(size))
    for fp in font_files(bold):
        try:
            return _open_font(fp, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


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


def find_headless_shell() -> str | None:
    """A headless Chrome that Playwright (or the cloud machine) already installed; Remotion can use it instead of downloading its own."""
    home = Path.home()
    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH"), home / ".cache/ms-playwright", home / "Library/Caches/ms-playwright", "/opt/pw-browsers"]
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright")
    for root in roots:
        if not root or not Path(root).is_dir():
            continue
        for folder in sorted(Path(root).glob("chromium_headless_shell-*"), reverse=True):
            for name in ("chrome-headless-shell", "headless_shell", "chrome-headless-shell.exe", "headless_shell.exe"):
                found = next((p for p in folder.glob(f"*/{name}") if p.is_file()), None)
                if found:
                    return str(found)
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
    valid_sound = set(SOUND_MODES)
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
            if sound_mode not in VOICE_MODES:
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
