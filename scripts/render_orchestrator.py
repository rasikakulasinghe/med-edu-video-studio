#!/usr/bin/env python3
"""Resumable, content-hashed scene render orchestrator across all 4 medical video modes."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from common import (
    SKILL_ROOT,
    detect_hardware,
    hex_to_rgb,
    load_brand_kit,
    load_json,
    load_project,
    load_ttf_font,
    normalize_hex_color,
    resolve_safe_subpath,
    save_json,
    save_project,
    scene_content_hash,
    which_any,
)


def capcut_video_encode_args(fps: int) -> list[str]:
    """Return CapCut-compatible H.264 High yuv420p CFR BT.709 faststart FFmpeg encode flags."""
    return [
        "-c:v", "libx264",
        "-profile:v", "high",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-g", str(max(1, fps)),
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-movflags", "+faststart",
    ]


def _optional_edge_fade(scene: dict[str, Any], dur: float, max_fade: float = 0.35) -> str:
    """Only apply fade-to-black if explicitly requested; default to clean full-frame cuts for CapCut joins."""
    if not scene.get("fade_edges"):
        return ""
    fade_d = min(max_fade, dur / 4.0)
    fade_out_st = max(0.0, dur - fade_d)
    return f",fade=t=in:st=0:d={fade_d:.3f},fade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}"


def _quiet_npm_env(has_gpu: bool) -> dict[str, str]:
    env = os.environ.copy()
    env["NPM_CONFIG_LOGLEVEL"] = "error"
    env["NPM_CONFIG_UPDATE_NOTIFIER"] = "false"
    env["NO_UPDATE_NOTIFIER"] = "1"
    if not has_gpu:
        env["REMOTION_GL"] = "swangle"
    return env


def render_motion_card_fallback(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    out_mp4: Path,
    ffmpeg: str,
) -> None:
    """High-craft deterministic motion-graphic fallback using Pillow + FFmpeg animation (scales across 720p/1080p/4K/1:1)."""
    from PIL import Image, ImageDraw

    w = int(project["video"]["width"])
    h = int(project["video"]["height"])
    fps = int(project["video"]["fps"])
    dur = float(scene["duration_sec"])
    frames = max(1, int(round(dur * fps)))
    pal = brand["palette"]
    aspect = project["video"]["aspect_ratio"]
    is_vert = aspect == "9:16"
    is_sq = aspect == "1:1"
    s = min(w, h) / 1080.0
    px = lambda val: max(1, int(round(val * s)))

    base_margin = int(brand.get("layout", {}).get("safe_margin_9_16_side_px" if is_vert else "safe_margin_16_9_px", 72))
    margin = px(base_margin)
    top_y = px(int(brand.get("layout", {}).get("safe_margin_9_16_top_px", 220))) if is_vert else margin

    f_chapter = load_ttf_font(px(22 if (is_vert or is_sq) else 24), bold=True)
    f_title = load_ttf_font(px(42 if (is_vert or is_sq) else 50), bold=True)
    f_body = load_ttf_font(px(26 if (is_vert or is_sq) else 30))
    f_label = load_ttf_font(px(19 if (is_vert or is_sq) else 22), bold=True)
    f_callout = load_ttf_font(px(24 if (is_vert or is_sq) else 28), bold=True)
    f_footer = load_ttf_font(px(19 if (is_vert or is_sq) else 22))

    base_png = out_mp4.with_suffix(".card.png")
    img = Image.new("RGB", (w, h), hex_to_rgb(pal["background"]))
    draw = ImageDraw.Draw(img)

    grid_rgb = hex_to_rgb(pal.get("grid_line", "#1E293B"))
    grid_step = max(32, px(64))
    for gx in range(0, w, grid_step):
        draw.line([(gx, 0), (gx, h)], fill=grid_rgb, width=1)
    for gy in range(0, h, grid_step):
        draw.line([(0, gy), (w, gy)], fill=grid_rgb, width=1)

    bottom_pad = px(int(brand.get("layout", {}).get("safe_margin_9_16_bottom_px", 280))) if is_vert else px(110)
    panel = [margin, top_y, w - margin, h - bottom_pad]
    draw.rounded_rectangle(panel, radius=px(24), fill=hex_to_rgb(pal["surface"]), outline=grid_rgb, width=max(2, px(3)))
    draw.rectangle([panel[0], panel[1], panel[2], panel[1] + px(10)], fill=hex_to_rgb(pal["accent_primary"]))

    pad_in = px(44)
    chapter = scene.get("chapter") or project["clinical"]["specialty"].replace("_", " ").upper()
    draw.text((panel[0] + pad_in, panel[1] + px(34)), f"{chapter.upper()}  ·  {scene['scene_id']}", fill=hex_to_rgb(pal["accent_primary"]), font=f_chapter)

    y_cur = panel[1] + px(76)
    title_wrap = 28 if is_vert else (32 if is_sq else 46)
    for tline in textwrap.wrap(scene["title"], width=title_wrap)[:2]:
        draw.text((panel[0] + pad_in, y_cur), tline, fill=hex_to_rgb(pal["text_primary"]), font=f_title)
        y_cur += px(54 if (is_vert or is_sq) else 62)

    y_cur += px(14)
    body_text = scene.get("on_screen_text") or scene.get("clinical_teaching_point") or scene.get("visual_directive", "")
    wrap_w = 38 if is_vert else (46 if is_sq else 74)
    for line in textwrap.wrap(body_text, width=wrap_w)[:4]:
        draw.text((panel[0] + pad_in, y_cur), line, fill=hex_to_rgb(pal.get("text_secondary", pal["text_primary"])), font=f_body)
        y_cur += px(36 if (is_vert or is_sq) else 40)

    callouts = scene.get("callouts", [])
    if callouts:
        y_cur += px(22)
        draw.text((panel[0] + pad_in, y_cur), "KEY CLINICAL LANDMARKS & PARAMETERS", fill=hex_to_rgb(pal["accent_secondary"]), font=f_label)
        y_cur += px(36)
        series = pal.get("data_series", [pal["accent_primary"]])
        for idx, item in enumerate(callouts[:5]):
            if y_cur + px(62) > panel[3] - px(70):
                break
            accent = series[idx % len(series)]
            box = [panel[0] + pad_in, y_cur, panel[2] - pad_in, y_cur + px(56)]
            draw.rounded_rectangle(box, radius=px(10), fill=hex_to_rgb(pal.get("surface_alt", pal["surface"])), outline=hex_to_rgb(accent), width=max(1, px(2)))
            draw.rectangle([box[0], box[1], box[0] + px(10), box[3]], fill=hex_to_rgb(accent))
            draw.text((box[0] + px(24), box[1] + px(13)), item[:72], fill=hex_to_rgb(pal["text_primary"]), font=f_callout)
            y_cur += px(68)

    inst = brand.get("institution_name", "Postgraduate Medical Education")
    draw.text((panel[0] + pad_in, panel[3] - px(48)), inst, fill=hex_to_rgb(pal.get("text_secondary", pal["text_primary"])), font=f_footer)
    if scene.get("citation_tag") and project["clinical"].get("show_on_screen_citations"):
        cit = f"Ref: {scene['citation_tag']}"
        draw.text((max(panel[0] + pad_in, panel[2] - px(400)), panel[3] - px(48)), cit[:40], fill=hex_to_rgb(pal["accent_secondary"]), font=f_footer)

    img.save(base_png)
    try:
        fade_expr = _optional_edge_fade(scene, dur, max_fade=0.35)
        vf = (
            f"zoompan=z='1+0.04*min(1,on/{max(1, frames)})':d={frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps},"
            f"setsar=1{fade_expr},format=yuv420p"
        )
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-v",
                "error",
                "-i",
                str(base_png),
                "-t",
                f"{dur:.3f}",
                "-vf",
                vf,
                *capcut_video_encode_args(fps),
                "-an",
                str(out_mp4),
            ],
            check=True,
        )
    finally:
        base_png.unlink(missing_ok=True)


def render_still_image_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_mp4: Path,
    ffmpeg: str,
) -> None:
    asset_rel = scene.get("asset_path")
    src = None
    if asset_rel:
        cand = Path(asset_rel)
        src = cand if cand.is_absolute() else (project_dir / asset_rel)
    if src is None or not src.is_file():
        print(f"  [FALLBACK] {scene['scene_id']}: still image asset missing ({asset_rel}); rendering branded card fallback.")
        render_motion_card_fallback(scene, project, brand, out_mp4, ffmpeg)
        return

    w = int(project["video"]["width"])
    h = int(project["video"]["height"])
    fps = int(project["video"]["fps"])
    dur = float(scene["duration_sec"])
    frames = max(1, int(round(dur * fps)))
    fade_expr = _optional_edge_fade(scene, dur, max_fade=0.35)
    safe_bg = normalize_hex_color(str(brand["palette"].get("background", "#0B1220")), "#0B1220")

    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={safe_bg},"
        f"zoompan=z='1+0.08*min(1,on/{max(1, frames)})':d={frames}:"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps},"
        f"setsar=1{fade_expr},format=yuv420p"
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
            "-t",
            f"{dur:.3f}",
            "-vf",
            vf,
            *capcut_video_encode_args(fps),
            "-an",
            str(out_mp4),
        ],
        check=True,
    )


def render_broll_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_mp4: Path,
    ffmpeg: str,
) -> None:
    asset_rel = scene.get("asset_path")
    src = None
    if asset_rel:
        cand = Path(asset_rel)
        src = cand if cand.is_absolute() else (project_dir / asset_rel)
    if src is None or not src.is_file():
        print(f"  [FALLBACK] {scene['scene_id']}: B-roll clip asset missing ({asset_rel}); rendering branded card fallback.")
        render_motion_card_fallback(scene, project, brand, out_mp4, ffmpeg)
        return

    w = int(project["video"]["width"])
    h = int(project["video"]["height"])
    fps = int(project["video"]["fps"])
    dur = float(scene["duration_sec"])
    fade_expr = _optional_edge_fade(scene, dur, max_fade=0.3)
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps}"
        f"{fade_expr},format=yuv420p"
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-stream_loop",
            "-1",
            "-i",
            str(src),
            "-t",
            f"{dur:.3f}",
            "-vf",
            vf,
            *capcut_video_encode_args(fps),
            "-an",
            str(out_mp4),
        ],
        check=True,
    )


def build_remotion_scene_props(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
) -> dict[str, Any]:
    """Build per-scene MedicalSceneProps matching engine/remotion-template/src/MedicalScene.tsx."""
    pal = brand["palette"]
    show_cit = bool(project["clinical"].get("show_on_screen_citations", True))
    return {
        "sceneId": scene["scene_id"],
        "title": scene["title"],
        "chapter": scene.get("chapter") or project["clinical"]["specialty"].replace("_", " ").upper(),
        "onScreenText": scene.get("on_screen_text") or scene.get("clinical_teaching_point") or "",
        "callouts": scene.get("callouts", []),
        "citationTag": scene.get("citation_tag", "") if show_cit else "",
        "accentColor": pal["accent_primary"],
        "secondaryAccent": pal["accent_secondary"],
        "bgColor": pal["background"],
        "surfaceColor": pal["surface"],
        "surfaceAltColor": pal.get("surface_alt", pal["surface"]),
        "gridColor": pal.get("grid_line", "#263652"),
        "textColor": pal["text_primary"],
        "institution": brand.get("institution_name", "Postgraduate Medical Education"),
        "durationSec": float(scene["duration_sec"]),
        "fps": int(project["video"]["fps"]),
        "width": int(project["video"]["width"]),
        "height": int(project["video"]["height"]),
    }


def _remotion_comp_id(aspect_ratio: str) -> str:
    if aspect_ratio == "9:16":
        return "MedicalSceneVertical"
    if aspect_ratio == "1:1":
        return "MedicalSceneSquare"
    return "MedicalScene"


def build_remotion_bundle(remotion_dir: Path, env: dict[str, str]) -> Path | None:
    """Bundle Remotion once per run to avoid re-bundling webpack/esbuild for every scene."""
    npx = which_any("npx", "npx.cmd")
    if not npx or not (remotion_dir / "node_modules" / "@remotion").exists():
        return None
    bundle_dir = Path(tempfile.mkdtemp(prefix="med_edu_remotion_bundle_"))
    res = subprocess.run(
        [npx, "--quiet", "remotion", "bundle", "src/index.ts", "--out-dir", str(bundle_dir), "--log", "error"],
        cwd=str(remotion_dir),
        env=env,
        stdout=subprocess.DEVNULL,
    )
    if res.returncode == 0 and (bundle_dir / "index.html").exists():
        return bundle_dir
    shutil.rmtree(bundle_dir, ignore_errors=True)
    return None


def try_remotion_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_path: Path,
    has_gpu: bool,
    still_only: bool = False,
    bundle_dir: Path | None = None,
) -> bool:
    remotion_dir = SKILL_ROOT / "engine" / "remotion-template"
    npx = which_any("npx", "npx.cmd")
    if not npx or not (remotion_dir / "node_modules" / "@remotion").exists():
        return False
    env = _quiet_npm_env(has_gpu)

    entry = str(bundle_dir) if bundle_dir is not None else "src/index.ts"
    comp_id = _remotion_comp_id(project["video"]["aspect_ratio"])
    props_file = project_dir / "build" / f".remotion_props_{scene['scene_id']}.json"
    props_file.parent.mkdir(parents=True, exist_ok=True)
    props = build_remotion_scene_props(scene, project, brand)
    save_json(props_file, props)

    try:
        if still_only:
            fps = int(project["video"]["fps"])
            mid_frame = max(0, int(round(float(scene["duration_sec"]) * fps * 0.45)))
            cmd = [
                npx, "--quiet", "remotion", "still", entry, comp_id, str(out_path),
                "--props", str(props_file), "--frame", str(mid_frame), "--log", "error",
            ]
        else:
            cmd = [
                npx, "--quiet", "remotion", "render", entry, comp_id, str(out_path),
                "--props", str(props_file), "--log", "error",
            ]
        res = subprocess.run(cmd, cwd=str(remotion_dir), env=env, stdout=subprocess.DEVNULL)
        return res.returncode == 0 and out_path.exists()
    finally:
        props_file.unlink(missing_ok=True)


def _scene_uses_threejs(scene: dict[str, Any], project: dict[str, Any]) -> bool:
    engines = [scene["engine_override"]] if scene.get("engine_override") else project["video"].get("engines_3d", [])
    blender_bin = which_any("blender", "blender.exe")
    if "blender_bpy" in engines and blender_bin:
        return False
    return any(e in engines for e in ("open_mesh_threejs", "procedural_threejs"))


def try_threejs_batch(
    jobs: list[dict[str, Any]],
    project_dir: Path,
) -> bool:
    """Render multiple Three.js scenes in ONE browser + HTTP server session."""
    if not jobs:
        return False
    three_script = SKILL_ROOT / "engine" / "threejs-anatomy" / "render_3d.mjs"
    node_bin = which_any("node", "node.exe")
    if not (node_bin and three_script.exists() and (SKILL_ROOT / "engine" / "threejs-anatomy" / "node_modules").exists()):
        return False
    manifest_path = project_dir / "build" / f".threejs_batch_{os.getpid()}.json"
    save_json(manifest_path, {"jobs": jobs})
    try:
        res = subprocess.run([node_bin, str(three_script), "--project", str(project_dir), "--batch", str(manifest_path)])
        return res.returncode == 0 and all(Path(j["out_path"]).exists() for j in jobs)
    finally:
        manifest_path.unlink(missing_ok=True)


def try_3d_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    project_dir: Path,
    out_path: Path,
    still_only: bool = False,
) -> bool:
    engines = [scene["engine_override"]] if scene.get("engine_override") else project["video"].get("engines_3d", [])
    blender_bin = which_any("blender", "blender.exe")
    if "blender_bpy" in engines and blender_bin:
        blender_script = SKILL_ROOT / "engine" / "blender-anatomy" / "render_anatomy.py"
        if blender_script.exists():
            cmd = [
                blender_bin, "-b", "-P", str(blender_script), "--",
                "--project", str(project_dir), "--scene", scene["scene_id"], "--out", str(out_path),
            ]
            if still_only:
                cmd.append("--still")
            res = subprocess.run(cmd)
            if res.returncode == 0 and out_path.exists():
                return True
    if any(e in engines for e in ("open_mesh_threejs", "procedural_threejs")):
        three_script = SKILL_ROOT / "engine" / "threejs-anatomy" / "render_3d.mjs"
        node_bin = which_any("node", "node.exe")
        if node_bin and three_script.exists() and (SKILL_ROOT / "engine" / "threejs-anatomy" / "node_modules").exists():
            cmd = [
                node_bin, str(three_script),
                "--project", str(project_dir), "--scene", scene["scene_id"], "--out", str(out_path),
            ]
            if still_only:
                cmd.append("--still")
            res = subprocess.run(cmd)
            if res.returncode == 0 and out_path.exists():
                return True
    return False


def render_broll_preview_still(
    scene: dict[str, Any],
    project: dict[str, Any],
    project_dir: Path,
    out_png: Path,
    ffmpeg: str,
) -> bool:
    """Extract a mid-clip aspect-normalized keyframe PNG from a B-roll video asset."""
    asset_rel = scene.get("asset_path")
    if not asset_rel:
        return False
    src = Path(asset_rel)
    if not src.is_absolute():
        src = project_dir / asset_rel
    if not src.is_file():
        return False
    aspect = project["video"]["aspect_ratio"]
    pw, ph = (540, 960) if aspect == "9:16" else ((720, 720) if aspect == "1:1" else (960, 540))
    seek_sec = min(1.0, max(0.0, float(scene["duration_sec"]) * 0.25))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            ffmpeg, "-y", "-v", "error", "-ss", f"{seek_sec:.2f}", "-i", str(src),
            "-vframes", "1", "-vf", f"scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph}",
            str(out_png),
        ]
    )
    if res.returncode != 0 or not out_png.exists():
        res = subprocess.run(
            [
                ffmpeg, "-y", "-v", "error", "-i", str(src), "-vframes", "1",
                "-vf", f"scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph}",
                str(out_png),
            ]
        )
    return res.returncode == 0 and out_png.exists()


def render_scene_preview(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_png: Path,
    has_gpu: bool,
    ffmpeg: str | None,
    remotion_bundle: Path | None = None,
) -> str:
    """Render a single preview still PNG for Gate 2 storyboard inspection; returns engine used."""
    from storyboard_build import render_fallback_preview_still

    mode = project["video"]["mode"]
    out_png.parent.mkdir(parents=True, exist_ok=True)

    if mode == "motion_graphic":
        if try_remotion_scene(scene, project, brand, project_dir, out_png, has_gpu, still_only=True, bundle_dir=remotion_bundle):
            return "remotion_still"
    elif mode == "3d_anatomy":
        if try_3d_scene(scene, project, project_dir, out_png, still_only=True):
            return "3d_viewport_still"
    elif mode == "broll_clip" and ffmpeg:
        if render_broll_preview_still(scene, project, project_dir, out_png, ffmpeg):
            return "broll_keyframe"

    render_fallback_preview_still(scene, project, brand, out_png, project_dir)
    return "pillow_preview"


def main() -> int:
    parser = argparse.ArgumentParser(description="Resumable scene-level render orchestrator.")
    parser.add_argument("project_dir")
    parser.add_argument("--scenes", default="", help="Comma-separated scene IDs to render (e.g., S02,S04).")
    parser.add_argument("--preview", action="store_true", help="Render per-scene preview stills (build/previews/SXX.png) for Gate 2 review.")
    parser.add_argument("--force", action="store_true", help="Re-render even if content hash matches cached chunk.")
    parser.add_argument("--workers", type=int, default=0, help="Max parallel workers for independent FFmpeg scenes (0=auto).")
    parser.add_argument("--allow-unapproved", action="store_true", help="Bypass Gate 2 approval check (for smoke testing only).")
    args = parser.parse_args()

    ffmpeg = which_any("ffmpeg", "ffmpeg.exe")
    if not args.preview and not ffmpeg:
        print("ERROR: ffmpeg is required for rendering.", file=sys.stderr)
        return 2

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
        brand = load_brand_kit(project_dir)
        sb_path = project_dir / "storyboard.json"
        if not sb_path.exists():
            print(f"ERROR: storyboard.json not found in {project_dir}", file=sys.stderr)
            return 2
        sb = load_json(sb_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    scenes: list[dict[str, Any]] = sb.get("scenes", [])
    if not scenes:
        print("ERROR: storyboard.json contains no scenes.", file=sys.stderr)
        return 2

    known_ids = {s["scene_id"] for s in scenes}
    target_ids = {s.strip() for s in args.scenes.split(",") if s.strip()} if args.scenes else None
    if target_ids is not None:
        unknown = sorted(target_ids - known_ids)
        if unknown:
            print(f"ERROR: Unknown scene ID(s): {', '.join(unknown)}. Available: {', '.join(sorted(known_ids))}", file=sys.stderr)
            return 2

    hw = detect_hardware()
    mode = project["video"]["mode"]
    remotion_dir = SKILL_ROOT / "engine" / "remotion-template"
    remotion_installed = (remotion_dir / "node_modules" / "@remotion").exists()
    remotion_bundle: Path | None = None

    try:
        if args.preview:
            selected = [s for s in scenes if target_ids is None or s["scene_id"] in target_ids]
            # Pre-validate preview paths stay inside project workspace
            preview_targets: list[tuple[dict[str, Any], Path, str]] = []
            for sc in selected:
                sid = sc["scene_id"]
                prev_rel = sc.get("preview_image") or f"build/previews/{sid}.png"
                try:
                    prev_abs = resolve_safe_subpath(project_dir, prev_rel)
                except ValueError as exc:
                    print(f"ERROR: Scene {sid} has unsafe preview_image: {exc}", file=sys.stderr)
                    return 2
                preview_targets.append((sc, prev_abs, str(prev_abs.relative_to(project_dir))))

            if mode == "motion_graphic" and len(selected) > 1 and remotion_installed:
                remotion_bundle = build_remotion_bundle(remotion_dir, _quiet_npm_env(hw["has_gpu"]))

            # Batch Three.js preview stills into ONE headless Chromium session when >= 2 scenes use Three.js
            batched_3d_done: set[str] = set()
            if mode == "3d_anatomy":
                three_jobs = [
                    {"scene_id": sc["scene_id"], "out_path": str(prev_abs), "still": True}
                    for sc, prev_abs, _ in preview_targets
                    if _scene_uses_threejs(sc, project)
                ]
                if len(three_jobs) >= 2 and try_threejs_batch(three_jobs, project_dir):
                    batched_3d_done = {j["scene_id"] for j in three_jobs}

            previewed = 0
            for sc, prev_abs, prev_rel in preview_targets:
                sid = sc["scene_id"]
                if sid in batched_3d_done:
                    engine_used = "3d_viewport_still"
                else:
                    engine_used = render_scene_preview(
                        sc, project, brand, project_dir, prev_abs, hw["has_gpu"], ffmpeg, remotion_bundle=remotion_bundle
                    )
                sc["preview_image"] = prev_rel
                if sc.get("render_status", "pending") == "pending":
                    sc["render_status"] = "previewed"
                previewed += 1
                print(f"[PREVIEW] {sid} -> {prev_rel} ({engine_used})")
            sb["scenes"] = scenes
            save_json(sb_path, sb)
            project["scenes"] = scenes
            save_project(project_dir, project)
            print(f"Preview generation complete: {previewed} scene still(s) written.")
            return 0

        # Gate 2 enforcement BEFORE any bundling or rendering!
        if not project["gates"].get("storyboard_approved") and not args.allow_unapproved:
            print(
                "BLOCKED (Gate 2): Storyboard has not been approved yet. "
                "Present storyboard_viewer.html to the user and run storyboard_build.py <P> --approve first.",
                file=sys.stderr,
            )
            return 3

        # Filter scenes first so cached/skipped scenes never trigger unnecessary Remotion bundling
        to_render: list[tuple[dict[str, Any], str, Path, str]] = []
        skipped_ids: list[str] = []
        for sc in scenes:
            sid = sc["scene_id"]
            if target_ids is not None and sid not in target_ids:
                continue
            new_hash = scene_content_hash(sc, project, project_dir)
            chunk_rel = f"build/chunks/{sid}.mp4"
            chunk_abs = resolve_safe_subpath(project_dir, chunk_rel)
            chunk_abs.parent.mkdir(parents=True, exist_ok=True)

            cached_hash = sc.get("rendered_hash")
            if (
                not args.force
                and chunk_abs.exists()
                and cached_hash == new_hash
                and sc.get("render_status") == "rendered"
            ):
                skipped_ids.append(sid)
                continue
            to_render.append((sc, new_hash, chunk_abs, chunk_rel))

        if not to_render:
            if skipped_ids:
                preview_list = ", ".join(skipped_ids[:8]) + (f" ... (+{len(skipped_ids) - 8})" if len(skipped_ids) > 8 else "")
                print(f"[SKIP] {len(skipped_ids)} unchanged scene(s): {preview_list}")
            if all(s.get("render_status") == "rendered" for s in scenes):
                project["stage"] = "rendered"
                save_project(project_dir, project)
            print(f"Render complete: 0 rendered, {len(skipped_ids)} cached/skipped.")
            return 0

        project["stage"] = "rendering"
        save_project(project_dir, project)

        # Bundle Remotion only if >= 2 stale/pending scenes actually need Remotion rendering
        if mode == "motion_graphic" and len(to_render) > 1 and remotion_installed:
            remotion_bundle = build_remotion_bundle(remotion_dir, _quiet_npm_env(hw["has_gpu"]))

        # Batch Three.js full renders into ONE browser session when >= 2 stale scenes use Three.js
        batched_3d_done: set[str] = set()
        if mode == "3d_anatomy":
            three_jobs = [
                {"scene_id": sc["scene_id"], "out_path": str(chunk_abs), "still": False}
                for sc, _, chunk_abs, _ in to_render
                if _scene_uses_threejs(sc, project)
            ]
            if len(three_jobs) >= 2:
                print(f"[RENDER] Batching {len(three_jobs)} Three.js 3D scene(s) in single Chromium session ...")
                if try_threejs_batch(three_jobs, project_dir):
                    batched_3d_done = {j["scene_id"] for j in three_jobs}

        max_workers = args.workers if args.workers > 0 else min(4, max(1, hw["cpu_count"] // 2))
        can_parallel = max_workers > 1 and len(to_render) > 1 and mode in {"still_image", "broll_clip"}

        def _render_one(item: tuple[dict[str, Any], str, Path, str]) -> tuple[dict[str, Any], str, str]:
            sc, new_hash, chunk_abs, chunk_rel = item
            sid = sc["scene_id"]
            if sid in batched_3d_done:
                return sc, new_hash, chunk_rel
            print(f"[RENDER] {sid} ({mode}, {sc['duration_sec']}s) ...")
            if mode == "motion_graphic":
                if not try_remotion_scene(sc, project, brand, project_dir, chunk_abs, hw["has_gpu"], bundle_dir=remotion_bundle):
                    print(f"  [FALLBACK] {sid}: Remotion runtime not installed; rendering Pillow+FFmpeg motion card.")
                    render_motion_card_fallback(sc, project, brand, chunk_abs, ffmpeg)  # type: ignore[arg-type]
            elif mode == "still_image":
                render_still_image_scene(sc, project, brand, project_dir, chunk_abs, ffmpeg)  # type: ignore[arg-type]
            elif mode == "broll_clip":
                render_broll_scene(sc, project, brand, project_dir, chunk_abs, ffmpeg)  # type: ignore[arg-type]
            elif mode == "3d_anatomy":
                if not try_3d_scene(sc, project, project_dir, chunk_abs):
                    print(f"  [FALLBACK] {sid}: 3D runtime (Blender/Three.js deps) not installed; rendering anatomical card fallback.")
                    render_motion_card_fallback(sc, project, brand, chunk_abs, ffmpeg)  # type: ignore[arg-type]
            return sc, new_hash, chunk_rel

        rendered_count = 0
        if can_parallel:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                fut_map = {pool.submit(_render_one, item): item[0] for item in to_render}
                for fut in as_completed(fut_map):
                    sc_ref = fut_map[fut]
                    try:
                        sc_done, new_hash, chunk_rel = fut.result()
                    except Exception as exc:
                        sc_ref["render_status"] = "failed"
                        sb["scenes"] = scenes
                        save_json(sb_path, sb)
                        project["scenes"] = scenes
                        save_project(project_dir, project)
                        print(f"ERROR: Scene {sc_ref['scene_id']} failed to render: {exc}", file=sys.stderr)
                        return 1
                    sc_done["content_hash"] = new_hash
                    sc_done["rendered_hash"] = new_hash
                    sc_done["render_status"] = "rendered"
                    sc_done["chunk_path"] = chunk_rel
                    rendered_count += 1
                    sb["scenes"] = scenes
                    save_json(sb_path, sb)
                    project["scenes"] = scenes
                    save_project(project_dir, project)
        else:
            for item in to_render:
                sc_ref = item[0]
                try:
                    sc_done, new_hash, chunk_rel = _render_one(item)
                except Exception as exc:
                    sc_ref["render_status"] = "failed"
                    sb["scenes"] = scenes
                    save_json(sb_path, sb)
                    project["scenes"] = scenes
                    save_project(project_dir, project)
                    print(f"ERROR: Scene {sc_ref['scene_id']} failed to render: {exc}", file=sys.stderr)
                    return 1
                sc_done["content_hash"] = new_hash
                sc_done["rendered_hash"] = new_hash
                sc_done["render_status"] = "rendered"
                sc_done["chunk_path"] = chunk_rel
                rendered_count += 1
                sb["scenes"] = scenes
                save_json(sb_path, sb)
                project["scenes"] = scenes
                save_project(project_dir, project)

        if skipped_ids:
            preview_list = ", ".join(skipped_ids[:8]) + (f" ... (+{len(skipped_ids) - 8})" if len(skipped_ids) > 8 else "")
            print(f"[SKIP] {len(skipped_ids)} unchanged scene(s): {preview_list}")

        if all(s.get("render_status") == "rendered" for s in scenes):
            project["stage"] = "rendered"
        save_project(project_dir, project)
        print(f"Render complete: {rendered_count} rendered, {len(skipped_ids)} cached/skipped.")
        return 0
    finally:
        if remotion_bundle is not None:
            shutil.rmtree(remotion_bundle, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
