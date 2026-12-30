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


def render_motion_card_fallback(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    out_mp4: Path,
    ffmpeg: str,
) -> None:
    """High-craft deterministic motion-graphic fallback using Pillow + FFmpeg animation."""
    from PIL import Image, ImageDraw

    w = int(project["video"]["width"])
    h = int(project["video"]["height"])
    fps = int(project["video"]["fps"])
    dur = float(scene["duration_sec"])
    frames = max(1, int(round(dur * fps)))
    pal = brand["palette"]
    is_vert = project["video"]["aspect_ratio"] == "9:16"
    margin = int(brand.get("layout", {}).get("safe_margin_9_16_side_px" if is_vert else "safe_margin_16_9_px", 72))
    top_y = int(brand.get("layout", {}).get("safe_margin_9_16_top_px", 220)) if is_vert else margin

    f_chapter = load_ttf_font(22 if is_vert else 24, bold=True)
    f_title = load_ttf_font(44 if is_vert else 50, bold=True)
    f_body = load_ttf_font(28 if is_vert else 30)
    f_label = load_ttf_font(20 if is_vert else 22, bold=True)
    f_callout = load_ttf_font(26 if is_vert else 28, bold=True)
    f_footer = load_ttf_font(20 if is_vert else 22)

    base_png = out_mp4.with_suffix(".card.png")
    img = Image.new("RGB", (w, h), hex_to_rgb(pal["background"]))
    draw = ImageDraw.Draw(img)

    grid_rgb = hex_to_rgb(pal.get("grid_line", "#1E293B"))
    for gx in range(0, w, 64):
        draw.line([(gx, 0), (gx, h)], fill=grid_rgb, width=1)
    for gy in range(0, h, 64):
        draw.line([(0, gy), (w, gy)], fill=grid_rgb, width=1)

    bottom_pad = int(brand.get("layout", {}).get("safe_margin_9_16_bottom_px", 280)) if is_vert else 120
    panel = [margin, top_y, w - margin, h - bottom_pad]
    draw.rounded_rectangle(panel, radius=24, fill=hex_to_rgb(pal["surface"]), outline=grid_rgb, width=3)
    draw.rectangle([panel[0], panel[1], panel[2], panel[1] + 10], fill=hex_to_rgb(pal["accent_primary"]))

    chapter = scene.get("chapter") or project["clinical"]["specialty"].replace("_", " ").upper()
    draw.text((panel[0] + 44, panel[1] + 34), f"{chapter.upper()}  ·  {scene['scene_id']}", fill=hex_to_rgb(pal["accent_primary"]), font=f_chapter)

    y_cur = panel[1] + 76
    title_wrap = 28 if is_vert else 46
    for tline in textwrap.wrap(scene["title"], width=title_wrap)[:2]:
        draw.text((panel[0] + 44, y_cur), tline, fill=hex_to_rgb(pal["text_primary"]), font=f_title)
        y_cur += 56 if is_vert else 62

    y_cur += 16
    body_text = scene.get("on_screen_text") or scene.get("clinical_teaching_point") or scene.get("visual_directive", "")
    wrap_w = 40 if is_vert else 74
    for line in textwrap.wrap(body_text, width=wrap_w)[:4]:
        draw.text((panel[0] + 44, y_cur), line, fill=hex_to_rgb(pal.get("text_secondary", pal["text_primary"])), font=f_body)
        y_cur += 38 if is_vert else 40

    callouts = scene.get("callouts", [])
    if callouts:
        y_cur += 24
        draw.text((panel[0] + 44, y_cur), "KEY CLINICAL LANDMARKS & PARAMETERS", fill=hex_to_rgb(pal["accent_secondary"]), font=f_label)
        y_cur += 38
        series = pal.get("data_series", [pal["accent_primary"]])
        for idx, item in enumerate(callouts[:5]):
            if y_cur + 64 > panel[3] - 72:
                break
            accent = series[idx % len(series)]
            box = [panel[0] + 44, y_cur, panel[2] - 44, y_cur + 58]
            draw.rounded_rectangle(box, radius=10, fill=hex_to_rgb(pal.get("surface_alt", pal["surface"])), outline=hex_to_rgb(accent), width=2)
            draw.rectangle([box[0], box[1], box[0] + 10, box[3]], fill=hex_to_rgb(accent))
            draw.text((box[0] + 26, box[1] + 14), item[:72], fill=hex_to_rgb(pal["text_primary"]), font=f_callout)
            y_cur += 72

    inst = brand.get("institution_name", "Postgraduate Medical Education")
    draw.text((panel[0] + 44, panel[3] - 50), inst, fill=hex_to_rgb(pal.get("text_secondary", pal["text_primary"])), font=f_footer)
    if scene.get("citation_tag") and project["clinical"].get("show_on_screen_citations"):
        cit = f"Ref: {scene['citation_tag']}"
        draw.text((max(panel[0] + 44, panel[2] - 420), panel[3] - 50), cit[:40], fill=hex_to_rgb(pal["accent_secondary"]), font=f_footer)

    img.save(base_png)
    try:
        fade_expr = _optional_edge_fade(scene, dur, max_fade=0.35)
        # Single-frame input (no -loop 1) + progress-based zoompan avoids redundant loop decoding & caps smoothly across any fps/duration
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

    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={brand['palette']['background']},"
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


def build_remotion_bundle(remotion_dir: Path, env: dict[str, str]) -> Path | None:
    """Bundle Remotion once per run to avoid re-bundling webpack/esbuild for every scene."""
    npx = which_any("npx", "npx.cmd")
    if not npx or not (remotion_dir / "node_modules" / "@remotion").exists():
        return None
    bundle_dir = Path(tempfile.mkdtemp(prefix="med_edu_remotion_bundle_"))
    res = subprocess.run(
        [npx, "remotion", "bundle", "src/index.ts", "--out-dir", str(bundle_dir), "--log", "error"],
        cwd=str(remotion_dir),
        env=env,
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
    env = os.environ.copy()
    if not has_gpu:
        env["REMOTION_GL"] = "swangle"

    entry = str(bundle_dir) if bundle_dir is not None else "src/index.ts"
    comp_id = "MedicalSceneVertical" if project["video"]["aspect_ratio"] == "9:16" else "MedicalScene"
    props_file = project_dir / "build" / f".remotion_props_{scene['scene_id']}.json"
    props_file.parent.mkdir(parents=True, exist_ok=True)
    props = build_remotion_scene_props(scene, project, brand)
    save_json(props_file, props)

    try:
        if still_only:
            fps = int(project["video"]["fps"])
            mid_frame = max(0, int(round(float(scene["duration_sec"]) * fps * 0.45)))
            cmd = [
                npx, "remotion", "still", entry, comp_id, str(out_path),
                "--props", str(props_file), "--frame", str(mid_frame), "--log", "error",
            ]
        else:
            cmd = [
                npx, "remotion", "render", entry, comp_id, str(out_path),
                "--props", str(props_file), "--log", "error",
            ]
        res = subprocess.run(cmd, cwd=str(remotion_dir), env=env)
        return res.returncode == 0 and out_path.exists()
    finally:
        props_file.unlink(missing_ok=True)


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
    is_vert = project["video"]["aspect_ratio"] == "9:16"
    pw, ph = (540, 960) if is_vert else (960, 540)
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
        # Retry at t=0 for very short clips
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
    parser.add_argument("--allow-unapproved", action="store_true", help="Bypass Gate 2 approval check (for smoke testing only).")
    args = parser.parse_args()

    ffmpeg = which_any("ffmpeg")
    if not args.preview and not ffmpeg:
        print("ERROR: ffmpeg is required for rendering.", file=sys.stderr)
        return 2

    project_dir = Path(args.project_dir).resolve()
    project = load_project(project_dir)
    brand = load_brand_kit(project_dir)
    hw = detect_hardware()
    sb_path = project_dir / "storyboard.json"
    if not sb_path.exists():
        print(f"ERROR: storyboard.json not found in {project_dir}", file=sys.stderr)
        return 2
    sb = load_json(sb_path)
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

    mode = project["video"]["mode"]
    remotion_bundle: Path | None = None
    remotion_dir = SKILL_ROOT / "engine" / "remotion-template"
    selected_scenes = [s for s in scenes if target_ids is None or s["scene_id"] in target_ids]
    if mode == "motion_graphic" and len(selected_scenes) > 1 and (remotion_dir / "node_modules" / "@remotion").exists():
        env = os.environ.copy()
        if not hw["has_gpu"]:
            env["REMOTION_GL"] = "swangle"
        remotion_bundle = build_remotion_bundle(remotion_dir, env)

    try:
        if args.preview:
            previewed = 0
            for sc in scenes:
                sid = sc["scene_id"]
                if target_ids is not None and sid not in target_ids:
                    continue
                prev_rel = sc.get("preview_image") or f"build/previews/{sid}.png"
                prev_abs = project_dir / prev_rel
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

        if not project["gates"].get("storyboard_approved") and not args.allow_unapproved:
            print(
                "BLOCKED (Gate 2): Storyboard has not been approved yet. "
                "Present storyboard_viewer.html to the user and run storyboard_build.py <P> --approve first.",
                file=sys.stderr,
            )
            return 3

        project["stage"] = "rendering"
        save_project(project_dir, project)

        rendered_count = 0
        skipped_ids: list[str] = []

        for sc in scenes:
            sid = sc["scene_id"]
            if target_ids is not None and sid not in target_ids:
                continue

            new_hash = scene_content_hash(sc, project, project_dir)
            chunk_rel = f"build/chunks/{sid}.mp4"
            chunk_abs = project_dir / chunk_rel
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

            print(f"[RENDER] {sid} ({mode}, {sc['duration_sec']}s) ...")
            try:
                if mode == "motion_graphic":
                    if not try_remotion_scene(sc, project, brand, project_dir, chunk_abs, hw["has_gpu"], bundle_dir=remotion_bundle):
                        print(f"  [FALLBACK] {sid}: Remotion runtime not installed; rendering Pillow+FFmpeg motion card.")
                        render_motion_card_fallback(sc, project, brand, chunk_abs, ffmpeg)
                elif mode == "still_image":
                    render_still_image_scene(sc, project, brand, project_dir, chunk_abs, ffmpeg)
                elif mode == "broll_clip":
                    render_broll_scene(sc, project, brand, project_dir, chunk_abs, ffmpeg)
                elif mode == "3d_anatomy":
                    if not try_3d_scene(sc, project, project_dir, chunk_abs):
                        print(f"  [FALLBACK] {sid}: 3D runtime (Blender/Three.js deps) not installed; rendering anatomical card fallback.")
                        render_motion_card_fallback(sc, project, brand, chunk_abs, ffmpeg)
            except Exception as exc:
                sc["render_status"] = "failed"
                sb["scenes"] = scenes
                save_json(sb_path, sb)
                project["scenes"] = scenes
                save_project(project_dir, project)
                print(f"ERROR: Scene {sid} failed to render: {exc}", file=sys.stderr)
                return 1

            sc["content_hash"] = new_hash
            sc["rendered_hash"] = new_hash
            sc["render_status"] = "rendered"
            sc["chunk_path"] = chunk_rel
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
