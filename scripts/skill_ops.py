#!/usr/bin/env python3
"""Unified cross-platform skill operation CLI for med-edu-video-studio.

Supports fast-path maintenance, diagnostics, project lifecycle, catalog, and verification
operations without entering the full video creation pipeline:
  --doctor, --update, --install, --version,
  --status <P>, --resume <P>, --clean <P>, --qa <P>,
  --test, --brands, --glossaries, --presets
Composable modifiers: --json, --dry-run, --offline, --force, --all, --live-engines, --specialty.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from anatomy_library import is_reviewed, load_model, model_names
from common import (
    BRANDS_DIR,
    GLOSSARIES_DIR,
    SKILL_ROOT,
    SOUND_MODES,
    USER_BRANDS_DIR,
    approval_problem,
    contrast_ratio,
    delivery_fingerprint,
    detect_hardware,
    find_browser_binary,
    find_headless_shell,
    font_files,
    lint_storyboard_pedagogy,
    load_brand_kit,
    load_json,
    load_project,
    resolve_safe_subpath,
    save_json,
    save_project,
    scene_content_hash,
    subtitle_fingerprint,
    unresolved_markers,
    validate_project_basic,
    voice_problem,
    which_any,
)
from storyboard_build import has_real_preview
from storyboard_checks import GRAPHIC_TYPES, validate_storyboard

REPO_SLUG = "rasikakulasinghe/med-edu-video-studio"
REPO_URL = f"https://github.com/{REPO_SLUG}.git"
RAW_VERSION_URL = f"https://raw.githubusercontent.com/{REPO_SLUG}/main/VERSION"
RELEASES_API_URL = f"https://api.github.com/repos/{REPO_SLUG}/releases/latest"
USER_AGENT = "med-edu-video-studio-ops/1.0"

API_KEY_VARS = (
    "GEMINI_API_KEY",
    "ELEVENLABS_API_KEY",
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "RUNWAY_API_KEY",
    "KLING_API_KEY",
)

STUDIO_PRESETS: dict[str, Any] = {
    "visual_modes": [
        {
            "id": "motion_graphic",
            "engines": ["remotion_v4", "pillow_ffmpeg_fallback"],
            "best_for": "Clinical pathways, PK/PD curves, diagnostic algorithms, guidelines",
        },
        {
            "id": "still_image",
            "engines": ["ffmpeg_ken_burns"],
            "best_for": "Radiology (CT/MRI/X-ray), histology, ECGs, slides, open medical figures",
        },
        {
            "id": "broll_clip",
            "engines": ["ffmpeg_clip_normalizer"],
            "best_for": "Clinical/lab footage, POCUS/endoscopy clips, stock or AI B-roll",
        },
        {
            "id": "3d_anatomy",
            "engines": ["open_mesh_threejs", "procedural_threejs", "blender_bpy"],
            "best_for": "Surgical landmarks, 3D organ pathology, cellular/receptor models",
        },
    ],
    "3d_engines": [
        {"id": "open_mesh_threejs", "description": "Real models in Three.js: the built-in library (anatomy_model) or your own GLB, glTF or OBJ"},
        {"id": "procedural_threejs", "description": "Built-in procedural Three.js WebGL anatomical organ presets"},
        {"id": "blender_bpy", "description": "Headless Blender Python photorealistic CGI (Cycles-CPU / EEVEE)"},
    ],
    "3d_procedural_organ_presets": [
        {"id": "heart", "description": "Four chambers, valves, septum, papillary muscles, great vessels, coronary arteries; beats at heart_rate_bpm"},
        {"id": "vessel", "description": "Arterial wall (adventitia, media, intima), plaque and biconcave red cells"},
        {"id": "biliary", "description": "Gallbladder, cystic duct, common hepatic/bile duct & Triangle of Calot"},
        {"id": "brain", "description": "Hemispheres, cerebellum, brainstem, circle of Willis with basilar and vertebral arteries"},
        {"id": "kidney", "description": "Bean-shaped kidney with cortex, pyramids, pelvis, ureter and renal vessels"},
        {"id": "lung", "description": "Trachea, asymmetric main bronchi, three right and two left lobes with fissures"},
        {"id": "synapse", "description": "Presynaptic bouton with vesicles inside, synaptic cleft with transmitter, postsynaptic receptors"},
        {"id": "cell", "description": "Eukaryotic cell membrane, nucleus & mitochondria"},
    ],
    "motion_graphics": list(GRAPHIC_TYPES),
    "sound_modes": list(SOUND_MODES),
    "tts_providers": ["none", "user_upload", "kokoro", "gemini", "elevenlabs"],
    "subtitle_modes": ["off", "burned_in", "soft_srt_vtt", "both"],
    "aspect_ratios": ["16:9", "9:16", "1:1"],
    "resolutions": ["720p", "1080p", "4k"],
    "fps_options": [24, 30, 60],
    "delivery_format": "capcut_clip",
}

def read_skill_version() -> str:
    vf = SKILL_ROOT / "VERSION"
    if vf.exists():
        return vf.read_text(encoding="utf-8").strip() or "0.0.0"
    return "0.0.0"


def _parse_semver(v: str) -> tuple[int, int, int] | None:
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", v.strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _run_capture(cmd: list[str], cwd: Path | None = None, timeout: int = 20) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git_info() -> dict[str, Any]:
    git_bin = which_any("git", "git.exe")
    if not git_bin or not (SKILL_ROOT / ".git").exists():
        return {"is_git": False}

    def git(*args: str) -> str | None:
        res = _run_capture([git_bin, "-C", str(SKILL_ROOT), *args], timeout=10)
        if res and res.returncode == 0:
            return res.stdout.strip()
        return None

    branch = git("rev-parse", "--abbrev-ref", "HEAD") or "unknown"
    sha = git("rev-parse", "--short", "HEAD") or "unknown"
    status = git("status", "--porcelain")
    dirty = bool(status)
    remote = git("remote", "get-url", "origin") or REPO_URL
    behind_str = git("rev-list", "--count", "HEAD..@{u}")
    ahead_str = git("rev-list", "--count", "@{u}..HEAD")
    return {
        "is_git": True,
        "branch": branch,
        "commit": sha,
        "dirty": dirty,
        "remote": remote,
        "behind_origin": int(behind_str) if behind_str and behind_str.isdigit() else None,
        "ahead_origin": int(ahead_str) if ahead_str and ahead_str.isdigit() else None,
    }


def _format_bytes(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


def _emit(payload: dict[str, Any], as_json: bool, lines: list[str]) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print("\n".join(lines))


def _first_version_line(bin_path: str | None, args: list[str]) -> str | None:
    if not bin_path:
        return None
    res = _run_capture([bin_path, *args], timeout=10)
    if not res or res.returncode != 0:
        return None
    out = (res.stdout or res.stderr).strip()
    return out.splitlines()[0].strip() if out else None


def _os_remediation_hints(missing_core: list[str], missing_opt: list[str], missing_py: list[str]) -> list[str]:
    sys_name = platform.system().lower()
    hints: list[str] = []
    if "ffmpeg" in missing_core or "ffprobe" in missing_core or "PIL" in missing_core:
        if sys_name == "darwin":
            hints.append("macOS        : brew install ffmpeg python && pip3 install pillow")
        elif sys_name == "windows":
            hints.append("Windows      : winget install Gyan.FFmpeg Python.Python.3.12 && pip install pillow")
        else:
            hints.append("Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y ffmpeg python3-pil")
    if "remotion_node_modules" in missing_opt or "threejs_node_modules" in missing_opt or "threejs_browser" in missing_opt:
        hints.append(f"Node engines : python3 {SKILL_ROOT / 'scripts' / 'skill_ops.py'} --install")
    if "node" in missing_opt or "npm" in missing_opt:
        if sys_name == "darwin":
            hints.append("Node (opt)   : brew install node")
        elif sys_name == "windows":
            hints.append("Node (opt)   : winget install OpenJS.NodeJS")
        else:
            hints.append("Node (opt)   : sudo apt-get install -y nodejs npm")
    if "blender" in missing_opt:
        if sys_name == "darwin":
            hints.append("Blender (opt): brew install --cask blender")
        elif sys_name == "windows":
            hints.append("Blender (opt): winget install BlenderFoundation.Blender")
        else:
            hints.append("Blender (opt): sudo apt-get install -y blender")
    if "faster_whisper" in missing_py:
        hints.append("Whisper (opt): pip install faster-whisper")
    if "kokoro" in missing_py:
        hints.append("Kokoro (opt) : pip install kokoro soundfile numpy")
    return hints


# ---------------------------------------------------------------------------
# 1. --doctor
# ---------------------------------------------------------------------------
def _playwright_browser() -> bool:
    """True when the browser that this version of Playwright starts is on the disk."""
    folder, node = SKILL_ROOT / "engine" / "threejs-anatomy", which_any("node", "node.exe")
    if not node or not (folder / "node_modules" / "playwright").exists():
        return False
    res = _run_capture([node, "-e", "console.log(require('playwright').chromium.executablePath())"], cwd=folder, timeout=20)
    return bool(res and res.returncode == 0 and res.stdout.strip() and Path(res.stdout.strip()).exists())


def cmd_doctor(args: argparse.Namespace) -> int:
    hw = detect_hardware()
    version = read_skill_version()
    git = _git_info()
    py_ver = platform.python_version()
    py_ok = sys.version_info >= (3, 10)

    ffmpeg_bin = which_any("ffmpeg", "ffmpeg.exe")
    ffprobe_bin = which_any("ffprobe", "ffprobe.exe")
    node_bin = which_any("node", "node.exe")
    npm_bin = which_any("npm.cmd", "npm")
    npx_bin = which_any("npx.cmd", "npx")
    git_bin = which_any("git", "git.exe")
    chrome_bin = find_browser_binary()
    blender_bin = which_any("blender", "blender.exe")

    ffmpeg_caps = {"libx264": False, "aac": False, "ass_filter": False, "version": None}
    if ffmpeg_bin:
        ffmpeg_caps["version"] = _first_version_line(ffmpeg_bin, ["-version"])
        enc_res = _run_capture([ffmpeg_bin, "-hide_banner", "-encoders"], timeout=10)
        if enc_res and enc_res.returncode == 0:
            ffmpeg_caps["libx264"] = "libx264" in enc_res.stdout
            ffmpeg_caps["aac"] = bool(re.search(r"\baac\b", enc_res.stdout))
        flt_res = _run_capture([ffmpeg_bin, "-hide_banner", "-filters"], timeout=10)
        if flt_res and flt_res.returncode == 0:
            ffmpeg_caps["ass_filter"] = bool(re.search(r"\bass\b", flt_res.stdout))

    py_mods: dict[str, bool] = {}
    for mod in ("PIL", "faster_whisper", "whisper", "kokoro", "soundfile"):
        # Only looked up: importing the speech packages takes many seconds.
        py_mods[mod] = importlib.util.find_spec(mod) is not None

    remotion_ready = (SKILL_ROOT / "engine" / "remotion-template" / "node_modules" / "@remotion").exists()
    three_ready = (SKILL_ROOT / "engine" / "threejs-anatomy" / "node_modules" / "three").exists()
    pw_ready = (SKILL_ROOT / "engine" / "threejs-anatomy" / "node_modules" / "playwright").exists()

    browser_ready = bool(chrome_bin or find_headless_shell() or _playwright_browser())

    ttf_path = next(iter(font_files()), None)
    disk = shutil.disk_usage(SKILL_ROOT)
    free_gb = round(disk.free / (1024 ** 3), 2)

    api_keys = {k: bool(os.environ.get(k)) for k in API_KEY_VARS}
    set_keys = [k for k, v in api_keys.items() if v]

    missing_core: list[str] = []
    if not py_ok:
        missing_core.append("python3>=3.10")
    if not ffmpeg_bin:
        missing_core.append("ffmpeg")
    if not ffprobe_bin:
        missing_core.append("ffprobe")
    if not py_mods["PIL"]:
        missing_core.append("PIL")

    missing_opt: list[str] = []
    if not node_bin:
        missing_opt.append("node")
    if not npm_bin:
        missing_opt.append("npm")
    if not browser_ready:
        missing_opt.append("chrome/chromium")
    if not blender_bin:
        missing_opt.append("blender")
    if not remotion_ready:
        missing_opt.append("remotion_node_modules")
    if not (three_ready and pw_ready):
        missing_opt.append("threejs_node_modules")
    elif not browser_ready:
        missing_opt.append("threejs_browser")

    missing_py = [m for m in ("faster_whisper", "kokoro") if not py_mods[m]]

    warnings: list[str] = []
    if platform.system().lower() == "windows" and len(str(SKILL_ROOT)) > 65:
        warnings.append(
            f"Skill path length ({len(str(SKILL_ROOT))} chars) > 65; may cause Windows headless Chromium issues."
        )
    if free_gb < 2.0:
        warnings.append(f"Low free disk space ({free_gb} GB at {SKILL_ROOT}); recommend >= 2.0 GB for video renders.")
    if ffmpeg_bin and not ffmpeg_caps["libx264"]:
        warnings.append("FFmpeg is missing libx264 encoder; H.264 MP4 encoding may fail.")
    if ffmpeg_bin and not ffmpeg_caps["ass_filter"]:
        warnings.append("FFmpeg is missing libass ('ass' filter); burned-in subtitles will fail.")
    if not ttf_path:
        warnings.append("No standard TrueType sans-serif font detected; Pillow fallback cards may use default font.")

    hints = _os_remediation_hints(missing_core, missing_opt, missing_py)
    status = "ERROR" if missing_core else ("WARN" if warnings else "OK")

    payload = {
        "operation": "doctor",
        "status": status,
        "skill": {
            "version": version,
            "root": str(SKILL_ROOT),
            "git": git,
        },
        "offline": bool(args.offline),
        "core": {
            "python3": {"ok": py_ok, "version": py_ver, "path": sys.executable},
            "ffmpeg": {"ok": bool(ffmpeg_bin), "path": ffmpeg_bin, **ffmpeg_caps},
            "ffprobe": {"ok": bool(ffprobe_bin), "path": ffprobe_bin},
            "PIL": {"ok": py_mods["PIL"]},
        },
        "optional_tools": {
            "node": {"ok": bool(node_bin), "path": node_bin, "version": _first_version_line(node_bin, ["--version"])},
            "npm": {"ok": bool(npm_bin), "path": npm_bin},
            "npx": {"ok": bool(npx_bin), "path": npx_bin},
            "git": {"ok": bool(git_bin), "path": git_bin},
            "chrome_or_edge": {"ok": bool(chrome_bin), "path": chrome_bin},
            "blender": {"ok": bool(blender_bin), "path": blender_bin, "version": _first_version_line(blender_bin, ["--version"])},
        },
        "engines": {
            "remotion_template": {"ready": remotion_ready},
            "threejs_anatomy": {"ready": three_ready and pw_ready and browser_ready, "three": three_ready, "playwright": pw_ready, "browser": browser_ready},
            "blender_bpy": {"ready": bool(blender_bin)},
        },
        "python_modules": py_mods,
        "truetype_font": ttf_path,
        "hardware": {
            "os": hw["os"],
            "arch": hw["arch"],
            "cpu_count": hw["cpu_count"],
            "has_gpu": hw["has_gpu"],
            "gpu": hw["gpu"],
            "disk_free_gb": free_gb,
        },
        "api_keys_set": set_keys,
        "missing_core": missing_core,
        "warnings": warnings,
        "remediation": hints,
    }

    lines = [
        f"=== med-edu-video-studio Doctor (v{version} | {platform.system()}/{platform.machine()}) ===",
        f"Skill Root : {SKILL_ROOT}" + (f" (git: {git['branch']}@{git['commit']}{'*' if git['dirty'] else ''})" if git["is_git"] else " (non-git install)"),
        "",
        "Core Dependencies (Required):",
        f"  [{'OK' if py_ok else 'FAIL':<7}] python3          -> {py_ver} ({sys.executable})",
        f"  [{'OK' if ffmpeg_bin else 'MISSING':<7}] ffmpeg           -> {ffmpeg_bin or 'not found'}"
        + (f" [libx264={'OK' if ffmpeg_caps['libx264'] else 'NO'}, aac={'OK' if ffmpeg_caps['aac'] else 'NO'}, libass={'OK' if ffmpeg_caps['ass_filter'] else 'NO'}]" if ffmpeg_bin else ""),
        f"  [{'OK' if ffprobe_bin else 'MISSING':<7}] ffprobe          -> {ffprobe_bin or 'not found'}",
        f"  [{'OK' if py_mods['PIL'] else 'MISSING':<7}] Pillow (PIL)     -> {'installed' if py_mods['PIL'] else 'not installed'}",
        "",
        "Optional Render Engines & Tools:",
        f"  [{'OK' if node_bin else 'ABSENT':<7}] node             -> {payload['optional_tools']['node']['version'] or 'not found'} ({node_bin or '-'})",
        f"  [{'OK' if npm_bin else 'ABSENT':<7}] npm / npx        -> {npm_bin or 'not found'}",
        f"  [{'OK' if chrome_bin else 'ABSENT':<7}] chrome/edge      -> {chrome_bin or 'not found'}",
        f"  [{'OK' if blender_bin else 'ABSENT':<7}] blender (3D)     -> {payload['optional_tools']['blender']['version'] or 'not found'}",
        f"  [{'READY' if remotion_ready else 'NOT SET':<7}] remotion engine  -> engine/remotion-template/node_modules",
        f"  [{'READY' if (three_ready and pw_ready and browser_ready) else 'NOT SET':<7}] three.js engine  -> three={'OK' if three_ready else 'NO'}, playwright={'OK' if pw_ready else 'NO'}, browser={'OK' if browser_ready else 'NO'}",
        "",
        "Python Speech/Audio & Typography:",
        f"  Modules : faster_whisper={'OK' if py_mods['faster_whisper'] else 'absent'}, whisper={'OK' if py_mods['whisper'] else 'absent'}, kokoro={'OK' if py_mods['kokoro'] else 'absent'}",
        f"  TTF Font: {ttf_path or 'fallback default bitmap font'}",
        "",
        "Hardware & Environment:",
        f"  Compute : {hw['cpu_count']} cores | " + (f"GPU ({hw['gpu']})" if hw["has_gpu"] else "CPU fallback (REMOTION_GL=swangle, SwiftShader, Cycles-CPU)"),
        f"  Disk    : {free_gb} GB free",
        "  API Keys: " + ("offline mode (--offline active)" if args.offline else (", ".join(set_keys) if set_keys else "none set (100% local free mode)")),
    ]
    if warnings:
        lines.append("")
        lines.append("Warnings:")
        for w in warnings:
            lines.append(f"  [WARN] {w}")
    if hints:
        lines.append("")
        lines.append("Suggested Remediation:")
        for h in hints:
            lines.append(f"  {h}")
    lines.append("")
    lines.append(f"Doctor Result: {status}" + (f" (missing required: {', '.join(missing_core)})" if missing_core else ""))

    if getattr(args, "compact", False) and args.json:
        compact_payload = {
            "operation": "doctor",
            "status": status,
            "version": version,
            "missing_core": missing_core,
            "engines": {
                "remotion": remotion_ready,
                "threejs": three_ready and pw_ready,
                "blender": bool(blender_bin),
            },
            "has_gpu": hw["has_gpu"],
            "disk_free_gb": free_gb,
            "api_keys": set_keys,
            "warnings": warnings,
        }
        print(json.dumps(compact_payload, separators=(",", ":"), ensure_ascii=False))
        return 1 if missing_core else 0

    _emit(payload, args.json, lines)
    return 1 if missing_core else 0


# ---------------------------------------------------------------------------
# 2. --update
# ---------------------------------------------------------------------------
def _fetch_remote_version_http() -> tuple[str | None, str | None]:
    """Fetch latest version string from GitHub raw VERSION / Releases API."""
    remote_ver = None
    release_url = None
    try:
        req = urllib.request.Request(RAW_VERSION_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as resp:
            remote_ver = resp.read().decode("utf-8").strip()
    except (urllib.error.URLError, TimeoutError, OSError):
        pass
    try:
        req = urllib.request.Request(RELEASES_API_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name") or "").lstrip("v").strip()
            if tag and not remote_ver:
                remote_ver = tag
            release_url = data.get("html_url")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        pass
    return remote_ver, release_url


def cmd_update(args: argparse.Namespace) -> int:
    local_ver = read_skill_version()
    if args.offline:
        payload = {"operation": "update", "status": "blocked_offline", "local_version": local_ver}
        _emit(payload, args.json, ["ERROR: --update requires network access and cannot run with --offline."])
        return 2

    git_bin = which_any("git", "git.exe")
    is_git = bool(git_bin and (SKILL_ROOT / ".git").exists())

    if not is_git:
        remote_ver, release_url = _fetch_remote_version_http()
        update_available = False
        if remote_ver:
            lv, rv = _parse_semver(local_ver), _parse_semver(remote_ver)
            update_available = bool(lv and rv and rv > lv) or (remote_ver != local_ver)
        payload = {
            "operation": "update",
            "install_type": "non_git",
            "local_version": local_ver,
            "remote_version": remote_ver,
            "update_available": update_available,
            "release_url": release_url or f"https://github.com/{REPO_SLUG}/releases",
            "dry_run": bool(args.dry_run),
        }
        lines = [
            f"Local version  : v{local_ver} (non-git installation at {SKILL_ROOT})",
            f"Remote version : {f'v{remote_ver}' if remote_ver else 'unreachable'}",
        ]
        if update_available:
            lines.append("Update available! Because this copy is not a git clone, update manually via:")
            lines.append(f"  git clone {REPO_URL} <skill-dir>")
            lines.append(f"  or download release: {payload['release_url']}")
        elif remote_ver:
            lines.append("You are already on the latest version.")
        else:
            lines.append("Could not reach GitHub to check for updates.")
        _emit(payload, args.json, lines)
        return 0 if remote_ver else 1

    def git(*gargs: str, timeout: int = 30) -> subprocess.CompletedProcess[str] | None:
        return _run_capture([git_bin, "-C", str(SKILL_ROOT), *gargs], timeout=timeout)  # type: ignore[arg-type]

    fetch = git("fetch", "--tags", "origin", timeout=45)
    if not fetch or fetch.returncode != 0:
        err = (fetch.stderr.strip() if fetch else "git fetch timed out") or "git fetch failed"
        payload = {"operation": "update", "status": "fetch_failed", "error": err, "local_version": local_ver}
        _emit(payload, args.json, [f"ERROR: Failed to fetch updates from origin: {err}"])
        return 1

    info = _git_info()
    upstream_res = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    upstream = upstream_res.stdout.strip() if (upstream_res and upstream_res.returncode == 0) else "origin/main"

    behind_res = git("rev-list", "--count", f"HEAD..{upstream}")
    ahead_res = git("rev-list", "--count", f"{upstream}..HEAD")
    behind = int(behind_res.stdout.strip()) if (behind_res and behind_res.returncode == 0 and behind_res.stdout.strip().isdigit()) else 0
    ahead = int(ahead_res.stdout.strip()) if (ahead_res and ahead_res.returncode == 0 and ahead_res.stdout.strip().isdigit()) else 0

    incoming_commits: list[str] = []
    changed_files: list[str] = []
    if behind > 0:
        log_res = git("log", "--oneline", f"HEAD..{upstream}")
        if log_res and log_res.returncode == 0:
            incoming_commits = [ln for ln in log_res.stdout.strip().splitlines() if ln.strip()]
        diff_res = git("diff", "--name-only", f"HEAD..{upstream}")
        if diff_res and diff_res.returncode == 0:
            changed_files = [ln.strip() for ln in diff_res.stdout.strip().splitlines() if ln.strip()]

    engines_needing_npm = [
        eng
        for eng in ("engine/remotion-template", "engine/threejs-anatomy")
        if f"{eng}/package.json" in changed_files and (SKILL_ROOT / eng / "node_modules").exists()
    ]

    if args.dry_run:
        payload = {
            "operation": "update",
            "status": "update_available" if behind > 0 else "up_to_date",
            "dry_run": True,
            "local_version": local_ver,
            "branch": info.get("branch"),
            "upstream": upstream,
            "commit": info.get("commit"),
            "dirty": info.get("dirty"),
            "behind": behind,
            "ahead": ahead,
            "incoming_commits": incoming_commits,
            "engines_needing_npm": engines_needing_npm,
        }
        lines = [
            f"Skill update check (dry-run): v{local_ver} ({info.get('branch')}@{info.get('commit')})",
            f"Upstream       : {upstream} (behind={behind}, ahead={ahead}, dirty={info.get('dirty')})",
        ]
        if behind == 0:
            lines.append("Already up to date.")
        else:
            lines.append(f"Available commits ({behind}):")
            for c in incoming_commits[:15]:
                lines.append(f"  - {c}")
            if engines_needing_npm:
                lines.append(f"Would also run `npm install` in: {', '.join(engines_needing_npm)}")
        _emit(payload, args.json, lines)
        return 0

    if behind == 0:
        payload = {
            "operation": "update",
            "status": "up_to_date",
            "local_version": local_ver,
            "branch": info.get("branch"),
            "commit": info.get("commit"),
            "ahead": ahead,
        }
        msg = f"med-edu-video-studio v{local_ver} ({info.get('branch')}@{info.get('commit')}) is already up to date."
        if ahead > 0:
            msg += f" (local branch is {ahead} commit(s) ahead of {upstream})"
        _emit(payload, args.json, [msg])
        return 0

    if info.get("dirty") and not args.force:
        payload = {
            "operation": "update",
            "status": "dirty_working_tree",
            "local_version": local_ver,
            "behind": behind,
        }
        _emit(
            payload,
            args.json,
            [
                f"BLOCKED: Local skill directory has uncommitted edits ({SKILL_ROOT}).",
                "Commit or stash your changes first, or re-run with `--update --force` to auto-stash around the pull.",
            ],
        )
        return 2

    stashed = False
    if info.get("dirty") and args.force:
        st = git("stash", "push", "-u", "-m", "skill_ops --update autostash")
        if not st or st.returncode != 0:
            err = st.stderr.strip() if st else "git stash failed"
            _emit({"operation": "update", "status": "stash_failed", "error": err}, args.json, [f"ERROR: {err}"])
            return 1
        stashed = True

    branch_name = str(info.get("branch") or "")
    if not branch_name or branch_name in {"HEAD", "unknown"}:
        if stashed:
            git("stash", "pop")
        payload = {"operation": "update", "status": "detached_head", "local_version": local_ver}
        _emit(
            payload,
            args.json,
            ["BLOCKED: Skill repo is in detached HEAD state. Checkout 'main' first (git checkout main) before running --update."],
        )
        return 2

    pull = git("pull", "--ff-only", "origin", branch_name, timeout=60)
    if not pull or pull.returncode != 0:
        err = (pull.stderr.strip() if pull else "git pull timed out") or "git pull --ff-only failed"
        if stashed:
            git("stash", "pop")
        payload = {"operation": "update", "status": "pull_failed", "error": err}
        _emit(payload, args.json, [f"ERROR: Fast-forward update failed: {err}"])
        return 1

    stash_warning = None
    if stashed:
        pop = git("stash", "pop")
        if not pop or pop.returncode != 0:
            stash_warning = "Auto-stashed local edits could not be cleanly re-applied; inspect `git stash list`."

    npm_refreshed: list[str] = []
    npm_bin = which_any("npm.cmd", "npm")
    if npm_bin:
        for eng in engines_needing_npm:
            eng_dir = SKILL_ROOT / eng
            res = _run_capture([npm_bin, "install"], cwd=eng_dir, timeout=300)
            if res and res.returncode == 0:
                npm_refreshed.append(eng)

    new_ver = read_skill_version()
    new_info = _git_info()
    payload = {
        "operation": "update",
        "status": "updated",
        "previous_version": local_ver,
        "new_version": new_ver,
        "new_commit": new_info.get("commit"),
        "commits_applied": incoming_commits,
        "npm_refreshed": npm_refreshed,
        "warning": stash_warning,
    }
    lines = [
        f"Updated med-edu-video-studio: v{local_ver} -> v{new_ver} ({new_info.get('branch')}@{new_info.get('commit')})",
        f"Applied {len(incoming_commits)} commit(s):",
        *[f"  - {c}" for c in incoming_commits[:15]],
    ]
    if npm_refreshed:
        lines.append(f"Refreshed Node engine dependencies: {', '.join(npm_refreshed)}")
    if stash_warning:
        lines.append(f"WARNING: {stash_warning}")
    _emit(payload, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# 3. --install
# ---------------------------------------------------------------------------
def cmd_install(args: argparse.Namespace) -> int:
    npm_bin = which_any("npm.cmd", "npm")
    engines = ["engine/remotion-template", "engine/threejs-anatomy"]
    actions: list[dict[str, Any]] = []
    errors: list[str] = []

    if args.offline and not args.dry_run:
        payload = {"operation": "install", "status": "blocked_offline"}
        _emit(payload, args.json, ["ERROR: --install requires network access to install npm packages (cannot run with --offline)."])
        return 2

    for rel in engines:
        eng_dir = SKILL_ROOT / rel
        pkg = eng_dir / "package.json"
        if not pkg.exists():
            continue
        if not npm_bin:
            actions.append({"engine": rel, "status": "skipped_no_npm"})
            continue
        if args.dry_run:
            actions.append({"engine": rel, "status": "planned", "command": f"{npm_bin} install (cwd={eng_dir})"})
            continue
        print(f"Installing Node dependencies in {rel} ...", file=sys.stderr if args.json else sys.stdout)
        res = subprocess.run([npm_bin, "install"], cwd=str(eng_dir), capture_output=args.json, text=True)
        if res.returncode == 0:
            actions.append({"engine": rel, "status": "installed"})
        else:
            err_msg = (res.stderr or res.stdout or "npm install failed").strip()[:300]
            actions.append({"engine": rel, "status": "failed", "error": err_msg})
            errors.append(f"{rel}: {err_msg}")

    # npm brings the drawing library but not the browser that it draws with.
    if (SKILL_ROOT / "engine/threejs-anatomy/node_modules/playwright").exists() and not (find_browser_binary() or find_headless_shell() or _playwright_browser()):
        npx = which_any("npx.cmd", "npx")
        command = [str(npx), "playwright", "install", "--only-shell", "chromium"]
        if args.dry_run or not npx:
            actions.append({"engine": "browser for 3D", "status": "planned" if npx else "skipped_no_npx", "command": " ".join(command)})
        else:
            print("Installing the browser that draws 3D scenes ...", file=sys.stderr if args.json else sys.stdout)
            res = _run_capture(command, cwd=SKILL_ROOT / "engine" / "threejs-anatomy", timeout=600)
            ok = bool(res and res.returncode == 0)
            actions.append({"engine": "browser for 3D", "status": "installed" if ok else "failed"})
            if not ok:
                errors.append(
                    "browser for 3D: the download failed" + (f" ({(res.stderr or res.stdout).strip()[-200:]})" if res else "")
                    + ". Allow cdn.playwright.dev on this network, or install Chrome or Edge."
                )

    missing_core: list[str] = []
    if not which_any("ffmpeg", "ffmpeg.exe"):
        missing_core.append("ffmpeg")
    if not which_any("ffprobe", "ffprobe.exe"):
        missing_core.append("ffprobe")
    try:
        __import__("PIL")
    except Exception:
        missing_core.append("PIL")

    missing_opt = [] if npm_bin else ["node", "npm"]
    hints = _os_remediation_hints(missing_core, missing_opt, [])

    payload = {
        "operation": "install",
        "dry_run": bool(args.dry_run),
        "npm": npm_bin,
        "actions": actions,
        "missing_core": missing_core,
        "remediation": hints,
        "errors": errors,
    }
    lines = ["=== med-edu-video-studio Engine Install ==="]
    for a in actions:
        lines.append(f"  [{a['status'].upper():<14}] {a['engine']}" + (f" -> {a.get('command', '')}" if a.get("command") else ""))
    if hints:
        lines.append("")
        lines.append("System / Missing Tool Hints:")
        for h in hints:
            lines.append(f"  {h}")
    if errors:
        lines.append("")
        lines.append("Errors:")
        for e in errors:
            lines.append(f"  [ERROR] {e}")
    _emit(payload, args.json, lines)
    return 1 if errors else 0


# ---------------------------------------------------------------------------
# 4. --version
# ---------------------------------------------------------------------------
def cmd_version(args: argparse.Namespace) -> int:
    ver = read_skill_version()
    git = _git_info()
    payload = {
        "operation": "version",
        "name": "med-edu-video-studio",
        "version": ver,
        "skill_root": str(SKILL_ROOT),
        "python": platform.python_version(),
        "git": git,
    }
    lines = [f"med-edu-video-studio v{ver}"]
    if git["is_git"]:
        dirty = " (dirty)" if git["dirty"] else ""
        lines.append(f"  Git    : {git['branch']}@{git['commit']}{dirty}")
        if git.get("behind_origin"):
            lines.append(f"  Notice : {git['behind_origin']} commit(s) behind origin (run --update)")
    lines.append(f"  Path   : {SKILL_ROOT}")
    lines.append(f"  Python : {platform.python_version()}")
    _emit(payload, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# 5. --status <P>
# ---------------------------------------------------------------------------
def _inspect_project_state(project_dir: Path) -> dict[str, Any]:
    project = load_project(project_dir)
    sb_path = project_dir / "storyboard.json"
    sb = load_json(sb_path) if sb_path.exists() else None
    scenes = sb.get("scenes", []) if sb else project.get("scenes", [])

    counts = {"rendered_fresh": 0, "stale": 0, "previewed": 0, "pending": 0, "failed": 0}
    scene_details: list[dict[str, Any]] = []
    for sc in scenes:
        sid = sc.get("scene_id", "?")
        cur_hash = scene_content_hash(sc, project, project_dir)
        chunk_rel = sc.get("chunk_path") or f"build/chunks/{sid}.mp4"
        try:
            chunk_exists = resolve_safe_subpath(project_dir, chunk_rel).exists()
        except ValueError:
            chunk_exists = False
        prev_rel = sc.get("preview_image") or f"build/previews/{sid}.png"
        try:
            prev_exists = resolve_safe_subpath(project_dir, prev_rel).exists()
        except ValueError:
            prev_exists = False
        raw_status = sc.get("render_status", "pending")

        if raw_status == "failed":
            state = "failed"
        elif raw_status == "rendered" and chunk_exists and sc.get("rendered_hash") == cur_hash:
            state = "rendered_fresh"
        elif raw_status == "rendered":
            state = "stale"
        elif raw_status == "previewed" or prev_exists:
            state = "previewed"
        else:
            state = "pending"
        counts[state] += 1
        scene_details.append({"scene_id": sid, "state": state, "duration_sec": sc.get("duration_sec", 0)})

    sub_mode = project["subtitles"]["mode"]
    sound_mode = project["audio"]["sound_mode"]
    final_mp4 = project_dir / "output" / "final.mp4"
    artifacts = {
        "storyboard_json": sb_path.exists(),
        "storyboard_viewer": (project_dir / "storyboard_viewer.html").exists(),
        "voice_wav": (project_dir / "build" / "voice.wav").exists(),
        "words_json": (project_dir / "build" / "words.json").exists(),
        "subtitles_srt": (project_dir / "output" / "subtitles.srt").exists(),
        "subtitles_vtt": (project_dir / "output" / "subtitles.vtt").exists(),
        "captions_burned_ass": (project_dir / "build" / "captions_burned.ass").exists(),
        "final_mp4": final_mp4.exists(),
        "final_mp4_bytes": final_mp4.stat().st_size if final_mp4.exists() else 0,
        "contact_sheet": (project_dir / "build" / "contact_sheet_final.jpg").exists(),
    }

    marker_count = sum(unresolved_markers(project_dir).values())
    approval = approval_problem(project, scenes, project_dir) if scenes else "there is no storyboard yet"
    voice_issue = voice_problem(project, scenes, project_dir) if scenes else None

    gates = project.get("gates", {})
    if not scenes:
        next_step = "Write storyboard.json and run render_orchestrator.py --preview + storyboard_build.py"
    elif approval:
        if not gates.get("idea_approved"):
            next_step = f'Gate 1 is open: ask which idea to use, then storyboard_build.py {project_dir} --idea "<the picked idea>"'
        elif any(not has_real_preview(s, project, project_dir) for s in scenes) and counts["rendered_fresh"] < len(scenes):
            next_step = f"Generate Gate 2 previews: render_orchestrator.py {project_dir} --preview && storyboard_build.py {project_dir}"
        else:
            next_step = f"Await Gate 2 user approval, then run: storyboard_build.py {project_dir} --approve"
    elif counts["rendered_fresh"] < len(scenes):
        next_step = f"Render pending/stale scenes: skill_ops.py --resume {project_dir}"
    elif sub_mode != "off" and (
        (sub_mode in {"soft_srt_vtt", "both"} and not (artifacts["subtitles_srt"] and artifacts["subtitles_vtt"]))
        or (sub_mode in {"burned_in", "both"} and not artifacts["captions_burned_ass"])
    ):
        next_step = f"Generate subtitles & master: skill_ops.py --resume {project_dir}"
    elif not artifacts["final_mp4"]:
        next_step = f"Master & run QA: skill_ops.py --resume {project_dir}"
    elif not artifacts["contact_sheet"]:
        next_step = f"Run final QA gate: skill_ops.py --qa {project_dir}"
    else:
        next_step = "Ready for delivery (or edit scenes & re-run --resume for targeted updates)."

    return {
        "project_dir": str(project_dir),
        "title": project.get("title"),
        "stage": project.get("stage"),
        "mode": project["video"]["mode"],
        "engines_3d": project["video"].get("engines_3d", []),
        "aspect_ratio": project["video"]["aspect_ratio"],
        "resolution": f"{project['video']['width']}x{project['video']['height']}",
        "fps": project["video"]["fps"],
        "target_duration_sec": project["video"]["target_duration_sec"],
        "measured_duration_sec": project["video"].get("measured_duration_sec"),
        "sound_mode": sound_mode,
        "subtitles_mode": sub_mode,
        "specialty": project["clinical"]["specialty"],
        "brand_kit": project.get("brand_kit"),
        "gates": {
            "idea_approved": bool(gates.get("idea_approved")),
            "storyboard_approved": approval is None,
        },
        "approval_problem": approval,
        "voice_problem": voice_issue,
        "fallback_scenes": [s.get("scene_id") for s in scenes if s.get("fallback_used")],
        "subtitles_current": sub_mode == "off" or project["subtitles"].get("built_for") == subtitle_fingerprint(project, scenes),
        "final_current": bool(scenes) and project.get("mastered_for") == delivery_fingerprint(project, scenes, project_dir),
        "scene_total": len(scenes),
        "scene_counts": counts,
        "scenes": scene_details,
        "artifacts": artifacts,
        "unresolved_markers": marker_count,
        "next_step": next_step,
    }


def cmd_status(args: argparse.Namespace) -> int:
    project_dir = Path(args.status).resolve()
    try:
        st = _inspect_project_state(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        _emit({"operation": "status", "error": str(exc)}, args.json, [f"ERROR: {exc}"])
        return 2

    payload = {"operation": "status", **st}
    c = st["scene_counts"]
    art = st["artifacts"]
    dirty_ids = [s["scene_id"] for s in st["scenes"] if s["state"] in {"stale", "pending", "failed"}]
    if getattr(args, "compact", False) and args.json:
        compact = {
            "operation": "status",
            "title": st["title"],
            "stage": st["stage"],
            "mode": st["mode"],
            "aspect_ratio": st["aspect_ratio"],
            "resolution": st["resolution"],
            "gates": st["gates"],
            "scene_total": st["scene_total"],
            "scene_counts": c,
            "dirty_scenes": dirty_ids,
            "fallback_scenes": st["fallback_scenes"],
            "approval_problem": st["approval_problem"],
            "voice_problem": st["voice_problem"],
            "final_mp4": art["final_mp4"],
            "next_step": st["next_step"],
        }
        print(json.dumps(compact, separators=(",", ":"), ensure_ascii=False))
        return 0

    mode_str = st["mode"] + (f" ({', '.join(st['engines_3d'])})" if st["engines_3d"] else "")
    lines = [
        f"=== Project Status: {st['title']} ===",
        f"  Path      : {st['project_dir']}",
        f"  Stage     : {st['stage']} | Gate 1: {'OK' if st['gates']['idea_approved'] else 'pending'} | Gate 2: {'APPROVED' if st['gates']['storyboard_approved'] else 'PENDING'}",
        f"  Video     : {mode_str} | {st['aspect_ratio']} ({st['resolution']} @ {st['fps']} fps) | target {st['target_duration_sec']}s",
        f"  Audio/Sub : sound={st['sound_mode']} | subtitles={st['subtitles_mode']} | brand={st['brand_kit']} | specialty={st['specialty']}",
        f"  Scenes ({st['scene_total']}): fresh={c['rendered_fresh']}, stale={c['stale']}, previewed={c['previewed']}, pending={c['pending']}, failed={c['failed']}"
        + (f" (needs render: {', '.join(dirty_ids[:10])})" if dirty_ids else ""),
        f"  Deliver   : final.mp4={'OK (' + _format_bytes(art['final_mp4_bytes']) + ')' if art['final_mp4'] else 'missing'} | "
        f"srt={'OK' if art['subtitles_srt'] else '-'} | vtt={'OK' if art['subtitles_vtt'] else '-'} | "
        f"contact_sheet={'OK' if art['contact_sheet'] else '-'}",
    ]
    if st["approval_problem"] and st["scene_total"]:
        lines.append(f"  Approval  : {st['approval_problem']}")
    if st["voice_problem"]:
        lines.append(f"  Voice     : {st['voice_problem']}")
    if st["fallback_scenes"]:
        lines.append(f"  Cards     : {', '.join(st['fallback_scenes'])} are plain text cards, not the planned pictures")
    if st["unresolved_markers"]:
        lines.append(f"  Clinical  : WARNING — {st['unresolved_markers']} unresolved TODO/TBD/UNVERIFIED marker(s)")
    lines.append(f"  Next Step : {st['next_step']}")
    _emit(payload, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# 6. --resume <P>
# ---------------------------------------------------------------------------
def cmd_resume(args: argparse.Namespace) -> int:
    project_dir = Path(args.resume).resolve()
    try:
        st = _inspect_project_state(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        _emit({"operation": "resume", "error": str(exc)}, args.json, [f"ERROR: {exc}"])
        return 2

    if st["scene_total"] == 0:
        # Still Gate 2: nothing has been shown, let alone approved.
        st["approval_problem"] = "there is no storyboard yet"
    if not st["gates"]["storyboard_approved"]:
        payload = {
            "operation": "resume",
            "status": "blocked_gate_2",
            "project_dir": str(project_dir),
            "reason": st["approval_problem"],
            "next_step": st["next_step"],
        }
        _emit(
            payload,
            args.json,
            [
                f"BLOCKED (Gate 2): {st['approval_problem']}; --resume will never bypass Gate 2.",
                f"Next Step: {st['next_step']}",
            ],
        )
        return 3

    scripts_dir = SKILL_ROOT / "scripts"
    c = st["scene_counts"]
    art = st["artifacts"]
    sub_mode = st["subtitles_mode"]

    if st["voice_problem"]:
        _emit(
            {
                "operation": "resume",
                "status": "missing_audio" if not art["voice_wav"] else "stale_audio",
                "project_dir": str(project_dir),
                "next_step": f"Run audio_pipeline.py {project_dir} --audio <file> or --tts <kokoro|gemini|elevenlabs> first.",
            },
            args.json,
            [
                f"BLOCKED: {st['voice_problem']}.",
                f"Run audio_pipeline.py {project_dir} --audio <file> or --tts <kokoro|gemini|elevenlabs> first.",
            ],
        )
        return 2

    # Content fingerprints, not file dates, decide what is out of date
    gloss_path, srt_path = project_dir / "glossary.json", project_dir / "output" / "subtitles.srt"
    glossary_newer = gloss_path.exists() and srt_path.exists() and gloss_path.stat().st_mtime > srt_path.stat().st_mtime
    subs_stale = sub_mode != "off" and (not st["subtitles_current"] or glossary_newer)
    master_stale = not art["final_mp4"] or not st["final_current"]

    steps: list[tuple[str, list[str]]] = []
    need_render = c["rendered_fresh"] < st["scene_total"]
    if need_render:
        steps.append(("render", [sys.executable, str(scripts_dir / "render_orchestrator.py"), str(project_dir)]))

    need_subs = False
    if sub_mode != "off":
        missing_soft = sub_mode in {"soft_srt_vtt", "both"} and not (art["subtitles_srt"] and art["subtitles_vtt"])
        missing_ass = sub_mode in {"burned_in", "both"} and not art["captions_burned_ass"]
        if need_render or missing_soft or missing_ass or subs_stale:
            need_subs = True
            steps.append(("subtitles", [sys.executable, str(scripts_dir / "subtitle_engine.py"), str(project_dir)]))

    if need_render or need_subs or master_stale:
        steps.append(("master", [sys.executable, str(scripts_dir / "audio_master.py"), str(project_dir)]))

    steps.append(("qa", [sys.executable, str(scripts_dir / "deliver_qa.py"), str(project_dir)]))

    if args.dry_run:
        payload = {
            "operation": "resume",
            "dry_run": True,
            "project_dir": str(project_dir),
            "planned_steps": [{"step": name, "command": cmd} for name, cmd in steps],
        }
        lines = [f"Resume plan for {project_dir} (dry-run):"]
        for idx, (name, cmd) in enumerate(steps, 1):
            lines.append(f"  {idx}. [{name}] {' '.join(cmd)}")
        _emit(payload, args.json, lines)
        return 0

    env = dict(os.environ)
    if args.offline:
        env["MED_EDU_OFFLINE"] = "1"

    executed: list[dict[str, Any]] = []
    for name, cmd in steps:
        if not args.json:
            print(f"[RESUME:{name.upper()}] {' '.join(cmd)}")
        res = subprocess.run(cmd, env=env, capture_output=args.json, text=True)
        executed.append({"step": name, "returncode": res.returncode})
        if res.returncode != 0:
            err_tail = ((res.stderr or res.stdout or "").strip()[-400:]) if args.json else ""
            payload = {"operation": "resume", "status": "failed", "failed_step": name, "executed": executed, "error": err_tail}
            if args.json:
                print(json.dumps(payload, indent=2))
            return res.returncode

    payload = {"operation": "resume", "status": "complete", "project_dir": str(project_dir), "executed": executed}
    _emit(payload, args.json, [f"Resume complete for {project_dir} ({len(executed)} step(s) succeeded)."])
    return 0


# ---------------------------------------------------------------------------
# 7. --clean <P>
# ---------------------------------------------------------------------------
def cmd_clean(args: argparse.Namespace) -> int:
    project_dir = Path(args.clean).resolve()
    if not (project_dir / "project.json").exists():
        _emit(
            {"operation": "clean", "error": f"Refusing to clean: project.json not found in {project_dir}"},
            args.json,
            [f"ERROR: Refusing to clean '{project_dir}' — not a med-edu-video-studio project (missing project.json)."],
        )
        return 2

    build_dir = project_dir / "build"
    targets: list[Path] = []
    for sub in ("chunks", "previews", "stems", "_qa_frames"):
        d = build_dir / sub
        if d.exists():
            for item in sorted(d.rglob("*")):
                if item.is_file():
                    targets.append(item)
    for fname in ("concat_list.txt", "concat.txt", "captions_burned.ass", "contact_sheet_final.jpg"):
        f = build_dir / fname
        if f.is_file():
            targets.append(f)
    if build_dir.exists():
        for item in sorted(build_dir.rglob("*")):
            if item.is_file() and (item.name.endswith(".tmp") or item.name.endswith(".card.png")):
                if item not in targets:
                    targets.append(item)
    if args.all and (build_dir / "voice_parts").is_dir():
        targets.extend(sorted(p for p in (build_dir / "voice_parts").iterdir() if p.suffix in {".wav", ".json"}))
    if args.all:
        for fname in ("voice.wav", "words.json", "voice_timing.txt"):
            f = build_dir / fname
            if f.is_file() and f not in targets:
                targets.append(f)

    total_bytes = sum(f.stat().st_size for f in targets if f.exists())
    rel_targets = [str(f.relative_to(project_dir)) for f in targets]

    if not args.dry_run:
        for f in targets:
            f.unlink(missing_ok=True)
        qa_frames = build_dir / "_qa_frames"
        if qa_frames.exists():
            shutil.rmtree(qa_frames, ignore_errors=True)

        # Keep project.json & storyboard.json render metadata consistent with cleaned chunks
        project = load_project(project_dir)
        sb_path = project_dir / "storyboard.json"
        sb = load_json(sb_path) if sb_path.exists() else None

        def reset_scenes(scene_list: list[dict[str, Any]]) -> None:
            for sc in scene_list:
                sc.pop("rendered_hash", None)
                sc.pop("chunk_path", None)
                if sc.get("render_status") in {"rendered", "previewed", "failed"}:
                    sc["render_status"] = "pending"

        reset_scenes(project.get("scenes", []))
        if args.all:
            project["audio"]["voice_wav"] = None
            project["audio"]["words_json"] = None
            project["audio"]["voice_for"] = None
        if sb is not None:
            reset_scenes(sb.get("scenes", []))
            save_json(sb_path, sb)
        save_project(project_dir, project)

    payload = {
        "operation": "clean",
        "project_dir": str(project_dir),
        "dry_run": bool(args.dry_run),
        "all": bool(args.all),
        "files_count": len(targets),
        "bytes_reclaimed": total_bytes,
        "preserved": ["project.json", "script.txt", "storyboard.json", "assets/", "brand.json", "clinical_facts.md", "assets_license.md", "output/"],
        "files": rel_targets[:50],
    }
    verb = "Would remove" if args.dry_run else "Removed"
    lines = [
        f"{verb} {len(targets)} intermediate build file(s) ({_format_bytes(total_bytes)}) from {project_dir}.",
        "Preserved: project.json, script.txt, storyboard.json, assets/, brand.json, clinical_facts.md, assets_license.md, output/",
    ]
    _emit(payload, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# 8. --qa <P>
# ---------------------------------------------------------------------------
def cmd_qa(args: argparse.Namespace) -> int:
    project_dir = Path(args.qa).resolve()
    try:
        project = load_project(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        _emit({"operation": "qa", "error": str(exc)}, args.json, [f"ERROR: {exc}"])
        return 2

    failures: list[str] = []
    warnings: list[str] = []

    failures.extend(validate_project_basic(project))

    try:
        brand = load_brand_kit(project_dir)
        pal = brand.get("palette", {})
        c_primary = contrast_ratio(pal.get("text_primary", "#FFFFFF"), pal.get("background", "#000000"))
        c_accent = contrast_ratio(pal.get("accent_primary", "#38BDF8"), pal.get("background", "#000000"))
        if c_primary < 4.5:
            warnings.append(f"Brand primary contrast {c_primary}:1 is below WCAG AA 4.5:1.")
        if c_accent < 3.0:
            warnings.append(f"Brand accent contrast {c_accent}:1 is below WCAG graphical 3.0:1.")
    except FileNotFoundError as exc:
        failures.append(str(exc))
        c_primary, c_accent = 0.0, 0.0

    sb_path = project_dir / "storyboard.json"
    pedagogy_warnings: list[str] = []
    if sb_path.exists():
        sb = load_json(sb_path)
        scenes = sb.get("scenes", [])
        sb_errors, sb_warnings = validate_storyboard(project, scenes, project_dir)
        failures.extend(sb_errors)
        warnings.extend(sb_warnings)
        pedagogy_warnings = lint_storyboard_pedagogy(scenes, project["audio"]["sound_mode"])
        warnings.extend(pedagogy_warnings)
    else:
        warnings.append("storyboard.json not found yet (pre-storyboard stage).")

    for name, count in unresolved_markers(project_dir).items():
        failures.append(f"{name} contains {count} unresolved TODO / TBD / UNVERIFIED marker(s).")

    final_mp4 = project_dir / "output" / "final.mp4"
    deliver_qa_ran = False
    deliver_qa_rc = None
    deliver_qa_out = ""
    if final_mp4.exists():
        deliver_qa_ran = True
        res = _run_capture([sys.executable, str(SKILL_ROOT / "scripts" / "deliver_qa.py"), str(project_dir)], timeout=120)
        if res is None:
            failures.append("deliver_qa.py timed out or could not execute.")
        else:
            deliver_qa_rc = res.returncode
            deliver_qa_out = (res.stdout + ("\n" + res.stderr if res.stderr else "")).strip()
            if res.returncode != 0:
                failures.append(f"deliver_qa.py exited with code {res.returncode}.")
            for tag, bucket in (("[FAIL] ", failures), ("[WARN] ", warnings)):
                found = [ln.split(tag, 1)[1] for ln in deliver_qa_out.splitlines() if tag in ln]
                bucket.extend(f for f in found if f not in bucket)

    status = "FAIL" if failures else ("PASS_WITH_WARNINGS" if warnings else "PASS")
    payload = {
        "operation": "qa",
        "project_dir": str(project_dir),
        "status": status,
        "wcag_primary": c_primary,
        "wcag_accent": c_accent,
        "pedagogy_warnings": pedagogy_warnings,
        "deliver_qa_ran": deliver_qa_ran,
        "deliver_qa_returncode": deliver_qa_rc,
        "failures": failures,
        "warnings": warnings,
    }
    lines = [
        f"=== Project QA Audit: {project.get('title')} ===",
        f"  Brand WCAG : primary={c_primary}:1, accent={c_accent}:1",
        f"  Pedagogy   : {'OK' if not pedagogy_warnings else f'{len(pedagogy_warnings)} pacing/density warning(s)'}",
        f"  Final MP4  : {'audited via deliver_qa.py' if deliver_qa_ran else 'not rendered yet (pre-render structural QA only)'}",
    ]
    if deliver_qa_out:
        lines.append("")
        lines.append("--- deliver_qa.py ---")
        lines.append(deliver_qa_out)
        lines.append("---------------------")
    for w in warnings:
        lines.append(f"  [WARN] {w}")
    for f in failures:
        lines.append(f"  [FAIL] {f}")
    lines.append(f"QA Result: {status}")
    _emit(payload, args.json, lines)
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# 9. --test
# ---------------------------------------------------------------------------
def cmd_test(args: argparse.Namespace) -> int:
    smoke = SKILL_ROOT / "evals" / "workflow_smoke_test.py"
    if not smoke.exists():
        print(f"ERROR: Smoke test script not found: {smoke}", file=sys.stderr)
        return 2
    cmd = [sys.executable, str(smoke)]
    if args.live_engines:
        cmd.append("--require-live-engines")
    if getattr(args, "quiet", False):
        cmd.append("--quiet")
    env = dict(os.environ)
    if args.offline:
        env["MED_EDU_OFFLINE"] = "1"
    # The regression checks run beside the workflow suite; their report is printed after it.
    audit = [sys.executable, str(SKILL_ROOT / "evals" / "audit_regression_test.py")]
    if (SKILL_ROOT / "engine" / "threejs-anatomy" / "node_modules").exists() and (SKILL_ROOT / "engine" / "remotion-template" / "node_modules").exists():
        audit.append("--live")
    beside = subprocess.Popen(audit, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    res = subprocess.run(cmd, env=env)
    report = beside.communicate()[0]
    print(report)
    return res.returncode or beside.returncode


# ---------------------------------------------------------------------------
# 10. --brands
# ---------------------------------------------------------------------------
def cmd_brands(args: argparse.Namespace) -> int:
    seen: dict[str, tuple[Path, str]] = {}
    for scope, base in (("built-in", BRANDS_DIR), ("user", USER_BRANDS_DIR)):
        if not base.exists():
            continue
        for p in sorted(base.glob("*.json")):
            seen[p.stem] = (p, scope)

    items: list[dict[str, Any]] = []
    for kit_id, (path, scope) in seen.items():
        data = load_json(path)
        pal = data.get("palette", {})
        c_primary = contrast_ratio(pal.get("text_primary", "#FFFFFF"), pal.get("background", "#000000"))
        c_accent = contrast_ratio(pal.get("accent_primary", "#38BDF8"), pal.get("background", "#000000"))
        items.append(
            {
                "id": kit_id,
                "scope": scope,
                "name": data.get("name", kit_id),
                "wcag_primary": c_primary,
                "wcag_accent": c_accent,
                "path": str(path),
            }
        )

    payload = {"operation": "brands", "count": len(items), "brands": items}
    lines = [
        f"{'ID':<26} {'SCOPE':<10} {'PRIMARY':<12} {'ACCENT':<12} {'NAME'}",
        "-" * 82,
    ]
    for it in items:
        p_txt = f"{it['wcag_primary']:.1f}:1"
        a_txt = f"{it['wcag_accent']:.1f}:1"
        lines.append(f"{it['id']:<26} {it['scope']:<10} {p_txt:<12} {a_txt:<12} {it['name']}")
    if not items:
        lines = ["No brand kits found."]
    _emit(payload, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# 11. --glossaries
# ---------------------------------------------------------------------------
def cmd_glossaries(args: argparse.Namespace) -> int:
    from clinical_glossary import SPECIALTY_MAP

    files: list[dict[str, Any]] = []
    if GLOSSARIES_DIR.exists():
        for p in sorted(GLOSSARIES_DIR.glob("*.json")):
            data = load_json(p)
            terms = data.get("terms", [])
            files.append(
                {
                    "id": p.stem,
                    "specialty": data.get("specialty", p.stem),
                    "term_count": len(terms),
                    "sample_terms": terms[:6],
                }
            )

    resolved: dict[str, Any] | None = None
    if args.specialty:
        spec_key = args.specialty.lower().strip()
        mapped = ["core_clinical"] + SPECIALTY_MAP.get(spec_key, [spec_key])
        unique_terms: set[str] = set()
        used_files: list[str] = []
        for gname in mapped:
            gp = GLOSSARIES_DIR / f"{gname}.json"
            if gp.exists():
                used_files.append(gname)
                unique_terms.update(load_json(gp).get("terms", []))
        resolved = {
            "specialty": spec_key,
            "glossary_files": used_files,
            "total_unique_terms": len(unique_terms),
        }

    payload = {
        "operation": "glossaries",
        "glossaries": files,
        "specialty_map": SPECIALTY_MAP,
        "resolved": resolved,
    }
    lines = [
        f"{'GLOSSARY':<24} {'TERMS':<8} {'SAMPLE TERMS'}",
        "-" * 82,
    ]
    for g in files:
        sample = ", ".join(g["sample_terms"][:4])
        lines.append(f"{g['id']:<24} {g['term_count']:<8} {sample}")
    lines.append("")
    lines.append("Specialty Aliases: " + ", ".join(sorted(SPECIALTY_MAP.keys())))
    if resolved:
        lines.append(
            f"Resolved '{resolved['specialty']}': {', '.join(resolved['glossary_files'])} "
            f"({resolved['total_unique_terms']} unique terms)"
        )
    if getattr(args, "compact", False) and args.json:
        compact_g: dict[str, Any] = {
            "operation": "glossaries",
            "glossaries": {g["id"]: g["term_count"] for g in files},
        }
        if resolved is not None:
            compact_g["resolved"] = resolved
        print(json.dumps(compact_g, separators=(",", ":"), ensure_ascii=False))
        return 0

    _emit(payload, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# 12. --presets
# ---------------------------------------------------------------------------
def cmd_presets(args: argparse.Namespace) -> int:
    payload = {"operation": "presets", **STUDIO_PRESETS, "anatomy_models": model_names()}
    lines = [
        "=== med-edu-video-studio Capabilities & Presets ===",
        "",
        "Visual Modes (lock 1 per video):",
    ]
    for m in STUDIO_PRESETS["visual_modes"]:
        lines.append(f"  - {m['id']:<16} [{', '.join(m['engines'])}] — {m['best_for']}")
    lines.append("")
    lines.append("3D Anatomy Engines (combinable when mode=3d_anatomy):")
    for e in STUDIO_PRESETS["3d_engines"]:
        lines.append(f"  - {e['id']:<20} — {e['description']}")
    lines.append("")
    lines.append("Real models (anatomy_model; details: anatomy_library.py --show <model>):")
    for name in model_names():
        info = load_model(name)
        lines.append(f"  - {name:<12} — {info['title']}, {info['source']['title']}, {info['licence']['name']}, "
                     f"{'signed off' if is_reviewed(info) else 'not reviewed yet'}")
    lines.append("")
    lines.append("Built-in Three.js Procedural Organ Presets (8):")
    for p in STUDIO_PRESETS["3d_procedural_organ_presets"]:
        lines.append(f"  - {p['id']:<12} — {p['description']}")
    lines.append("")
    lines.append(f"Motion Graphics: {', '.join(STUDIO_PRESETS['motion_graphics'])}")
    lines.append(f"Sound Modes    : {', '.join(STUDIO_PRESETS['sound_modes'])}")
    lines.append(f"TTS Providers  : {', '.join(STUDIO_PRESETS['tts_providers'])}")
    lines.append(f"Subtitle Modes : {', '.join(STUDIO_PRESETS['subtitle_modes'])}")
    lines.append(f"Aspect / Res   : {', '.join(STUDIO_PRESETS['aspect_ratios'])} | {', '.join(STUDIO_PRESETS['resolutions'])} @ {', '.join(map(str, STUDIO_PRESETS['fps_options']))} fps")
    lines.append(f"Delivery Format: {STUDIO_PRESETS['delivery_format']} (CFR H.264 High yuv420p BT.709 SAR 1:1 +faststart)")
    _emit(payload, args.json, lines)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skill_ops.py",
        description="med-edu-video-studio skill operations CLI (--doctor, --update, --status, --resume, etc.).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 scripts/skill_ops.py --doctor --compact --json\n"
            "  python3 scripts/skill_ops.py --update --dry-run\n"
            "  python3 scripts/skill_ops.py --install\n"
            "  python3 scripts/skill_ops.py --status ./my-cardiology-video --compact --json\n"
            "  python3 scripts/skill_ops.py --resume ./my-cardiology-video --offline\n"
            "  python3 scripts/skill_ops.py --clean ./my-cardiology-video --dry-run\n"
            "  python3 scripts/skill_ops.py --qa ./my-cardiology-video\n"
            "  python3 scripts/skill_ops.py --test --quiet\n"
            "  python3 scripts/skill_ops.py --brands | --glossaries | --presets\n"
        ),
    )

    ops = parser.add_mutually_exclusive_group(required=True)
    ops.add_argument("--doctor", action="store_true", help="Run deep cross-platform environment, codec, engine & hardware diagnostics.")
    ops.add_argument("--update", action="store_true", help="Check and safely pull skill updates from GitHub.")
    ops.add_argument("--install", action="store_true", help="Install/repair local Remotion & Three.js Node engine packages.")
    ops.add_argument("--version", action="store_true", help="Show installed skill version, git provenance, and path.")
    ops.add_argument("--status", metavar="PROJECT_DIR", help="Show concise dashboard of project stage, gates, scene freshness & deliverables.")
    ops.add_argument("--resume", metavar="PROJECT_DIR", help="Resume an approved project from its exact checkpoint through QA.")
    ops.add_argument("--clean", metavar="PROJECT_DIR", help="Remove rebuildable build intermediates while preserving assets, scripts & output.")
    ops.add_argument("--qa", metavar="PROJECT_DIR", help="Run pre-render structural/WCAG/clinical audit and deliver_qa.py if rendered.")
    ops.add_argument("--test", action="store_true", help="Run the automated end-to-end smoke & regression test suite.")
    ops.add_argument("--brands", action="store_true", help="List built-in and user Medical Brand Kits with WCAG contrast ratios.")
    ops.add_argument("--glossaries", action="store_true", help="List postgraduate medical specialty glossaries and term counts.")
    ops.add_argument("--presets", action="store_true", help="List visual modes, 3D engines, 8 procedural organ presets & audio/subtitle options.")

    # Composable modifiers
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    parser.add_argument("--compact", action="store_true", help="Emit minimal token-efficient JSON payload (--doctor, --status, --glossaries).")
    parser.add_argument("--quiet", action="store_true", help="Emit concise pass/fail summary lines during --test.")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying files (--update, --install, --resume, --clean).")
    parser.add_argument("--offline", action="store_true", help="Strictly disable network calls and cloud API providers.")
    parser.add_argument("--force", action="store_true", help="Auto-stash local changes during --update when working tree is dirty.")
    parser.add_argument("--all", action="store_true", help="Also clear build/voice.wav and build/words.json during --clean.")
    parser.add_argument("--live-engines", action="store_true", help="Require live Remotion, Three.js, and Blender engines during --test.")
    parser.add_argument("--specialty", default="", help="Optional specialty filter for --glossaries (e.g. cardiology, neurology).")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.doctor:
        return cmd_doctor(args)
    if args.update:
        return cmd_update(args)
    if args.install:
        return cmd_install(args)
    if args.version:
        return cmd_version(args)
    if args.status:
        return cmd_status(args)
    if args.resume:
        return cmd_resume(args)
    if args.clean:
        return cmd_clean(args)
    if args.qa:
        return cmd_qa(args)
    if args.test:
        return cmd_test(args)
    if args.brands:
        return cmd_brands(args)
    if args.glossaries:
        return cmd_glossaries(args)
    if args.presets:
        return cmd_presets(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
