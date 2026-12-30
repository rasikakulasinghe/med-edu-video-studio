#!/usr/bin/env python3
"""Resumable, content-hashed scene render orchestrator across all 4 medical video modes."""

from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from common import (
    SKILL_ROOT,
    callout_texts,
    detect_hardware,
    find_browser_binary,
    find_headless_shell,
    gate_2_blocked,
    hex_to_rgb,
    load_brand_kit,
    load_project,
    load_storyboard,
    probe_media_duration,
    resolve_safe_subpath,
    save_json,
    save_project,
    scene_content_hash,
    scene_preview_hash,
    which_any,
)
from overlay import build_frame, caption_band_px, draw_text, has_anchored_callouts, line_height, wrap_px
from storyboard_checks import SCALE_RE, STILL_SPECIALTIES, frame_notes, scene_asset, scene_engines, validate_storyboard

# RGB pictures are converted with the BT.709 matrix that the output is tagged with (FFmpeg defaults to BT.601).
YUV709 = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"


class EngineMissing(RuntimeError):
    """The engine this scene needs is not installed on this machine."""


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


def fade_finished_scene(scene: dict[str, Any], path: Path, ffmpeg: str, fps: int) -> None:
    """Add the requested fades to a scene that Remotion or Three.js has encoded itself."""
    dur = probe_media_duration(path) or float(scene["duration_sec"])
    tmp = path.with_suffix(".fade.mp4")
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", str(path), "-vf", _optional_edge_fade(scene, dur).lstrip(","), *capcut_video_encode_args(fps), "-an", str(tmp)],
        check=True,
    )
    tmp.replace(path)


def _quiet_npm_env(has_gpu: bool) -> dict[str, str]:
    env = os.environ.copy()
    env["NPM_CONFIG_LOGLEVEL"] = "error"
    env["NPM_CONFIG_UPDATE_NOTIFIER"] = "false"
    env["NO_UPDATE_NOTIFIER"] = "1"
    if not has_gpu:
        env["REMOTION_GL"] = "swangle"
    return env


def frame_count(scene: dict[str, Any], project: dict[str, Any]) -> int:
    return max(1, int(round(float(scene["duration_sec"]) * int(project["video"]["fps"]))))


def render_motion_card_fallback(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    out_mp4: Path,
    ffmpeg: str,
) -> None:
    """Plain text card (Pillow + FFmpeg) for a scene whose engine is missing. QA fails it unless it is accepted."""
    from PIL import Image, ImageDraw

    w, h = int(project["video"]["width"]), int(project["video"]["height"])
    fps, dur, frames = int(project["video"]["fps"]), float(scene["duration_sec"]), frame_count(scene, project)
    pal = brand["palette"]
    vertical = h > w
    s = min(w, h) / 1080.0
    px = lambda val: max(1, int(round(val * s)))
    layout = brand.get("layout", {})
    margin = px(int(layout.get("safe_margin_9_16_side_px" if vertical else "safe_margin_16_9_px", 72)))
    top_y = px(int(layout.get("safe_margin_9_16_top_px", 220))) if vertical else margin
    bottom_pad = px(int(layout.get("safe_margin_9_16_bottom_px", 280))) if vertical else px(72)
    bottom_pad = max(bottom_pad, caption_band_px(project, brand))
    rgb = lambda key, alt="text_primary": hex_to_rgb(pal.get(key, pal[alt]))

    img = Image.new("RGB", (w, h), rgb("background"))
    draw = ImageDraw.Draw(img)
    panel = [margin, top_y, w - margin, h - bottom_pad]
    draw.rounded_rectangle(panel, radius=px(24), fill=rgb("surface"), outline=rgb("grid_line", "surface"), width=px(3))
    draw.rectangle([panel[0], panel[1], panel[2], panel[1] + px(10)], fill=rgb("accent_primary"))
    x, inner = panel[0] + px(44), panel[2] - panel[0] - px(88)
    y = panel[1] + px(34)
    chapter = scene.get("chapter") or project["clinical"]["specialty"].replace("_", " ")
    draw_text(draw, (x, y), str(chapter).upper(), rgb("accent_primary"), px(24), True)
    y += line_height(px(24)) + px(8)
    title_size = px(44)
    for line in wrap_px(scene["title"], inner, title_size, True, max_lines=3):
        draw_text(draw, (x, y), line, rgb("text_primary"), title_size, True)
        y += line_height(title_size)
    y += px(12)
    foot = [t for t in (
        f"Source: {scene['citation_tag']}" if scene.get("citation_tag") and project["clinical"].get("show_on_screen_citations") else "",
        "For medical education only" if project["clinical"].get("show_medical_disclaimer", True) else "",
    ) if t]
    foot_top = panel[3] - px(20) - len(foot) * line_height(px(22))
    for line in wrap_px(scene.get("on_screen_text") or scene.get("clinical_teaching_point") or "", inner, px(28), max_lines=5):
        draw_text(draw, (x, y), line, rgb("text_secondary"), px(28))
        y += line_height(px(28))
    y += px(20)
    series = pal.get("data_series") or [pal["accent_primary"]]
    for idx, item in enumerate(callout_texts(scene)):
        lines = wrap_px(item, inner - px(50), px(26), True, max_lines=2)
        bh = len(lines) * line_height(px(26)) + px(20)
        if y + bh > foot_top - px(10):
            print(f"  [WARN] {scene['scene_id']}: the text card has no room for every callout.")
            break
        accent = hex_to_rgb(series[idx % len(series)])
        draw.rounded_rectangle([x, y, x + inner, y + bh], radius=px(10), fill=rgb("surface_alt", "surface"), outline=accent, width=px(2))
        draw.rectangle([x, y + px(8), x + px(8), y + bh - px(8)], fill=accent)
        for i, line in enumerate(lines):
            draw_text(draw, (x + px(26), y + px(10) + i * line_height(px(26))), line, rgb("text_primary"), px(26), True)
        y += bh + px(12)
    for i, text in enumerate(foot):
        line = wrap_px(text, inner, px(22), max_lines=1)[0]
        draw_text(draw, (x, foot_top + i * line_height(px(22))), line, rgb("accent_secondary", "accent_primary") if i == 0 and len(foot) > 1 else rgb("text_secondary"), px(22))

    base_png = out_mp4.with_suffix(".card.png")
    img.save(base_png)
    try:
        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error", "-loop", "1", "-framerate", str(fps), "-i", str(base_png), "-frames:v", str(frames),
                "-vf", f"setsar=1{_optional_edge_fade(scene, dur)},{YUV709}", *capcut_video_encode_args(fps), "-an", str(out_mp4),
            ],
            check=True,
        )
    finally:
        base_png.unlink(missing_ok=True)


def _compose(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    out_path: Path,
    ffmpeg: str,
    media_input: list[str],
    media_filter: str,
    media_size: tuple[int, int] | None,
    still: bool,
) -> None:
    """Place a picture or clip inside the shared title / label / source frame. One path for previews and final video."""
    fps, frames = int(project["video"]["fps"]), frame_count(scene, project)
    dur = float(scene["duration_sec"])
    tmp = out_path.parent / f".{out_path.stem}.{os.getpid()}"
    base, marks = Path(f"{tmp}.base.png"), Path(f"{tmp}.marks.png")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        mx, my, mw, mh = media_region(scene, project, brand, base, marks, media_size)
        use_marks = marks.exists() and has_anchored_callouts(scene)
        inputs = ["-loop", "1", "-framerate", str(fps), "-i", str(base), *media_input]
        graph = f"[1:v]{media_filter.format(w=mw, h=mh)}[m];[0:v][m]overlay=x={mx}+({mw}-w)/2:y={my}+({mh}-h)/2:eof_action=repeat:format=gbrp"
        if use_marks:
            inputs += ["-loop", "1", "-framerate", str(fps), "-i", str(marks)]
            graph += "[a];[a][2:v]overlay=format=gbrp"
        if still:
            scale = "scale='min(1280,iw)':'-2'" if int(project["video"]["width"]) >= int(project["video"]["height"]) else "scale='min(720,iw)':'-2'"
            args = ["-filter_complex", f"{graph},{scale},format=rgb24[o]", "-map", "[o]", "-frames:v", "1"]
        else:
            args = [
                "-filter_complex", f"{graph},setsar=1{_optional_edge_fade(scene, dur)},{YUV709}[o]", "-map", "[o]",
                "-frames:v", str(frames), *capcut_video_encode_args(fps), "-an",
            ]
        subprocess.run([ffmpeg, "-y", "-v", "error", *inputs, *args, str(out_path)], check=True)
    finally:
        base.unlink(missing_ok=True)
        marks.unlink(missing_ok=True)


def media_region(
    scene: dict[str, Any], project: dict[str, Any], brand: dict[str, Any], base: Path, marks: Path | None,
    media_size: tuple[int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Draw the frame and return where the picture goes. With "frame": false the picture fills the video."""
    if scene.get("frame") is False:
        from PIL import Image

        w, h = int(project["video"]["width"]), int(project["video"]["height"])
        Image.new("RGB", (w, h), hex_to_rgb(brand["palette"]["background"])).save(base)
        return (0, 0, w, h)
    return build_frame(scene, project, brand, base, marks, media_size).media


def _load_picture(path: Path) -> Any:
    """Open an image upright and in 8-bit RGB; 16-bit scans are scaled to their own range instead of clipping."""
    from PIL import Image, ImageOps

    with Image.open(path) as raw:
        im = ImageOps.exif_transpose(raw)
        if im.mode.startswith("I") or im.mode == "F":
            im = im.convert("F")
            lo, hi = im.getextrema()
            im = im.point(lambda v: (v - lo) * (255.0 / max(1e-6, hi - lo)))
            return im.convert("L").convert("RGB")
        if im.mode in {"RGBA", "LA", "P"}:
            im = im.convert("RGBA")
            flat = Image.new("RGB", im.size, (255, 255, 255))
            flat.paste(im, mask=im.split()[3])
            return flat
        return im.convert("RGB")


def still_motion(scene: dict[str, Any], project: dict[str, Any]) -> str:
    """'static', 'gentle' (ends exactly at the full picture) or 'focus' (the author asked to zoom in on a point)."""
    if has_anchored_callouts(scene) or scene.get("motion") == "static":
        return "static"
    if scene.get("focus"):
        return "focus"
    if scene.get("motion") == "gentle_zoom":
        return "gentle"
    return "static" if project["clinical"].get("specialty") in STILL_SPECIALTIES else "gentle"


def render_still_image_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_path: Path,
    ffmpeg: str,
    still: bool = False,
) -> None:
    """Show the whole image. Nothing is ever cropped, unless the author sets a focus point to zoom in on."""
    src = scene_asset(scene, project_dir)
    if src is None or not src.is_file():
        raise FileNotFoundError(f"image not found: {scene.get('asset_path')}")
    from PIL import Image

    picture = _load_picture(src)
    media_png = out_path.parent / f".{out_path.stem}.{os.getpid()}.media.png"
    probe = out_path.parent / f".{out_path.stem}.{os.getpid()}.probe.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _, _, mw, mh = media_region(scene, project, brand, probe, None)
        k = min(mw / picture.width, mh / picture.height)
        fw, fh = max(2, int(picture.width * k) // 2 * 2), max(2, int(picture.height * k) // 2 * 2)
        motion = "static" if still else still_motion(scene, project)
        frames, fps = frame_count(scene, project), int(project["video"]["fps"])
        if motion == "static":
            picture.resize((fw, fh), Image.LANCZOS).save(media_png)
            media_input, media_filter = ["-i", str(media_png)], "null"
        else:
            over = 2 if max(fw, fh) <= 2000 else 1  # zoompan moves in whole pixels; oversampling hides the steps
            step = max(1, frames - 1)
            if motion == "gentle":
                begin = 0.94
                canvas = Image.new("RGB", (round(fw / begin) * over, round(fh / begin) * over), hex_to_rgb(brand["palette"]["background"]))
                big = picture.resize((fw * over, fh * over), Image.LANCZOS)
                canvas.paste(big, ((canvas.width - big.width) // 2, (canvas.height - big.height) // 2))
                end, x, y = 1 / begin, "iw/2-iw/zoom/2", "ih/2-ih/zoom/2"
            else:
                canvas = picture.resize((fw * over, fh * over), Image.LANCZOS)
                end = float(scene.get("focus_zoom") or 1.4)
                cx, cy = scene["focus"]
                x, y = f"clip({cx}*iw-iw/zoom/2,0,iw-iw/zoom)", f"clip({cy}*ih-ih/zoom/2,0,ih-ih/zoom)"
            canvas.save(media_png)
            media_input = ["-i", str(media_png)]
            media_filter = f"zoompan=z='1+{end - 1:.6f}*min(1,on/{step})':x='{x}':y='{y}':d={frames}:s={fw}x{fh}:fps={fps}"
        _compose(scene, project, brand, out_path, ffmpeg, media_input, media_filter, picture.size, still)
    finally:
        media_png.unlink(missing_ok=True)
        probe.unlink(missing_ok=True)


def _video_size(path: Path) -> tuple[int, int] | None:
    ffprobe = which_any("ffprobe", "ffprobe.exe")
    if not ffprobe:
        return None
    res = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
        capture_output=True, text=True,
    )
    try:
        w, h = res.stdout.strip().split("x")[:2]
        return int(w), int(h)
    except ValueError:
        return None


def render_broll_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_path: Path,
    ffmpeg: str,
    still: bool = False,
) -> None:
    """Show the whole clip inside the frame. A clip shorter than its scene holds its last frame, unless loop_clip is set."""
    src = scene_asset(scene, project_dir)
    if src is None or not src.is_file():
        raise FileNotFoundError(f"clip not found: {scene.get('asset_path')}")
    fps, dur = int(project["video"]["fps"]), float(scene["duration_sec"])
    if scene.get("fit") == "cover":
        fit = "scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    else:
        fit = "scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    media_filter = f"{fit},setsar=1,fps={fps},format=gbrp"
    if still:
        length = probe_media_duration(src) or 0.0
        media_input = ["-ss", f"{min(length, dur) * 0.25:.2f}", "-i", str(src)]
    elif scene.get("loop_clip"):
        media_input = ["-stream_loop", "-1", "-i", str(src)]
    else:
        media_input = ["-i", str(src)]
        media_filter += f",tpad=stop_mode=clone:stop_duration={dur:.3f}"
    _compose(scene, project, brand, out_path, ffmpeg, media_input, media_filter, _video_size(src), still)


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
        "callouts": callout_texts(scene),
        "graphic": scene.get("graphic"),
        "disclaimer": "For medical education only" if project["clinical"].get("show_medical_disclaimer", True) else "",
        "captionBand": caption_band_px(project, brand),
        "secondaryText": pal.get("text_secondary", pal["text_primary"]),
        "alertColor": pal.get("clinical_alert", "#F87171"),
        "positiveColor": pal.get("clinical_positive", "#34D399"),
        "series": pal.get("data_series") or [pal["accent_primary"], pal["accent_secondary"]],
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


def _tail(text: str, lines: int = 6) -> str:
    out = " | ".join([ln.strip()[:900] for ln in (text or "").strip().splitlines() if ln.strip()][-lines:])
    return out if len(out) <= 1000 else "..." + out[-1000:]


def render_remotion_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_path: Path,
    has_gpu: bool,
    still_only: bool = False,
    bundle_dir: Path | None = None,
) -> None:
    remotion_dir = SKILL_ROOT / "engine" / "remotion-template"
    npx = which_any("npx", "npx.cmd")
    if not npx or not (remotion_dir / "node_modules" / "@remotion").exists():
        raise EngineMissing("Remotion is not installed (run skill_ops.py --install)")
    props_file = project_dir / "build" / f".remotion_props_{scene['scene_id']}.json"
    save_json(props_file, build_remotion_scene_props(scene, project, brand))
    entry = str(bundle_dir) if bundle_dir is not None else "src/index.ts"
    comp_id = _remotion_comp_id(project["video"]["aspect_ratio"])
    kind = ["still"] if still_only else ["render"]
    cmd = [npx, "--quiet", "remotion", *kind, entry, comp_id, str(out_path), "--props", str(props_file), "--log", "error"]
    if still_only:
        # Late enough that every animated label and curve has arrived.
        cmd += ["--frame", str(max(0, int(frame_count(scene, project) * 0.92) - 1))]
    else:
        # Remotion's defaults give full-range colour (yuvj420p), which editors show wrongly and QA refuses.
        cmd += ["--color-space", "bt709", "--pixel-format", "yuv420p", "--jpeg-quality", "97", "--crf", "17", "--muted",
                "--gop", str(int(project["video"]["fps"]))]
    if not (remotion_dir / "node_modules" / ".remotion" / "chrome-headless-shell").exists() and find_headless_shell():
        cmd += ["--browser-executable", str(find_headless_shell())]  # no download, which a closed network would refuse
    out_path.unlink(missing_ok=True)
    try:
        res = subprocess.run(cmd, cwd=str(remotion_dir), env=_quiet_npm_env(has_gpu), capture_output=True, text=True)
    finally:
        props_file.unlink(missing_ok=True)
    if res.returncode != 0 or not out_path.exists():
        raise RuntimeError(f"Remotion is installed but failed: {_tail(res.stderr or res.stdout)}")


def pick_3d_engine(scene: dict[str, Any], project: dict[str, Any]) -> str:
    """Name the engine that will draw this scene, or raise EngineMissing."""
    engines = scene_engines(scene, project) or ["open_mesh_threejs"]
    three_dir = SKILL_ROOT / "engine" / "threejs-anatomy"
    three_ready = bool(which_any("node", "node.exe")) and (three_dir / "node_modules").exists()
    wants_three = any(e != "blender_bpy" for e in engines)
    # Blender has no built-in organs, so a preset scene always goes to Three.js when that is allowed.
    blender_can = bool(scene.get("asset_path") or scene.get("custom_scene_script"))
    if "blender_bpy" in engines and which_any("blender", "blender.exe") and (blender_can or not wants_three):
        return "blender"
    if wants_three and three_ready:
        return "threejs"
    if wants_three:
        raise EngineMissing("the 3D engine is not installed (run skill_ops.py --install)")
    raise EngineMissing("Blender is not installed")


def _has_gpu_env(has_gpu: bool) -> dict[str, str]:
    env = os.environ.copy()
    if has_gpu:
        env.setdefault("MED_EDU_GL", "gpu")
    browser = find_browser_binary() or find_headless_shell()
    if browser:
        env.setdefault("MED_EDU_BROWSER", browser)  # used when Playwright's own browser is not installed
    return env


_METRES = {"nm": 1e-9, "um": 1e-6, "mm": 1e-3, "cm": 1e-2, "m": 1.0}


def threejs_job(
    scene: dict[str, Any], project: dict[str, Any], brand: dict[str, Any], project_dir: Path, out_path: Path, still: bool
) -> dict[str, Any]:
    """Lay out the title, labels and source for a 3D scene; the engine fills the picture area and draws the pointers."""
    job: dict[str, Any] = {"scene_id": scene["scene_id"], "out_path": str(out_path), "still": still, "seconds": 1 if still else scene["duration_sec"]}
    if scene.get("frame") is not False:
        png = project_dir / "build" / f".frame_{scene['scene_id']}_{os.getpid()}.png"
        schematic, notes = frame_notes(scene, project, project_dir)
        layout = build_frame(scene, project, brand, png, schematic=schematic, model_notes=notes)
        x, y, w, h = layout.media
        job.update(frame_png=str(png), media={"x": x, "y": y, "w": w, "h": h}, boxes=layout.boxes)
    match = SCALE_RE.match(str(scene.get("scale_bar") or ""))
    if match:
        unit = match.group(2).replace("µ", "u").replace("μ", "u")
        value = float(match.group(1)) * _METRES[unit] / _METRES[scene.get("model_units") or "mm"]
        job["scale_bar"] = {"text": str(scene["scale_bar"]).strip(), "value": value}
    return job


def render_threejs_batch(
    jobs: list[dict[str, Any]], project_dir: Path, has_gpu: bool, on_result: Callable[[dict[str, Any]], None]
) -> None:
    """Render several scenes in one browser session, or two sessions side by side when the machine has room.

    on_result gets {"scene_id", "seconds", "unpointed" or "error"} for each scene as soon as it is ready, in the calling thread.
    """
    node_bin = which_any("node", "node.exe")
    script = SKILL_ROOT / "engine" / "threejs-anatomy" / "render_3d.mjs"
    lanes = 2 if len([j for j in jobs if not j.get("still")]) >= 2 and (os.cpu_count() or 2) >= 4 else 1
    groups: list[list[dict[str, Any]]] = [[] for _ in range(lanes)]
    for job in sorted(jobs, key=lambda j: -float(j.get("seconds") or 1)):  # longest first, so that both sessions end together
        min(groups, key=lambda g: sum(float(j.get("seconds") or 1) for j in g)).append(job)
    procs: list[subprocess.Popen[str]] = []
    manifests: list[Path] = []
    results: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def read(proc: subprocess.Popen[str], group: list[dict[str, Any]]) -> None:
        errs: list[str] = []
        drain = threading.Thread(target=lambda: errs.append(proc.stderr.read() if proc.stderr else ""), daemon=True)
        drain.start()
        left = {j["scene_id"] for j in group}
        for line in proc.stdout or ():
            try:
                row = json.loads(line)
                left.discard(row["scene_id"])
            except (ValueError, KeyError, TypeError):
                continue
            results.put(row)
        proc.wait()
        drain.join()
        for sid in sorted(left):
            results.put({"scene_id": sid, "error": _tail("".join(errs)) or f"the 3D engine stopped with code {proc.returncode}"})
        results.put(None)

    try:
        for i, group in enumerate(groups):
            manifest = project_dir / "build" / f".threejs_batch_{os.getpid()}_{i}.json"
            save_json(manifest, {"jobs": group})
            manifests.append(manifest)
            proc = subprocess.Popen(
                [str(node_bin), str(script), "--project", str(project_dir), "--batch", str(manifest)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=_has_gpu_env(has_gpu),
            )
            procs.append(proc)
            threading.Thread(target=read, args=(proc, group), daemon=True).start()
        running = len(procs)
        while running:
            row = results.get()
            if row is None:
                running -= 1
            else:
                on_result(row)
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
        for m in manifests:
            m.unlink(missing_ok=True)
        for j in jobs:
            if j.get("frame_png"):
                Path(j["frame_png"]).unlink(missing_ok=True)
            for half in Path(j["out_path"]).parent.glob(f"{Path(j['out_path']).stem}.part-*"):
                half.unlink(missing_ok=True)


def render_blender_scene(
    scene: dict[str, Any], project: dict[str, Any], brand: dict[str, Any], project_dir: Path, out_path: Path, ffmpeg: str, still: bool
) -> None:
    """Render frames in Blender at the size of the picture area, then add the shared title, labels and source."""
    blender = which_any("blender", "blender.exe")
    script = SKILL_ROOT / "engine" / "blender-anatomy" / "render_anatomy.py"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="med_edu_blender_") as tmp:
        _, _, mw, mh = media_region(scene, project, brand, Path(tmp) / "probe.png", None)
        cmd = [
            str(blender), "-b", "--python-exit-code", "1", "-P", str(script), "--",
            "--project", str(project_dir), "--scene", scene["scene_id"], "--frames-dir", tmp,
            "--width", str(mw), "--height", str(mh),
        ]
        if still:
            cmd.append("--still")
        res = subprocess.run(cmd, capture_output=True, text=True)
        frames = sorted(Path(tmp).glob("f_*.png"))
        if res.returncode != 0 or not frames:
            reasons = [ln for ln in (res.stdout + "\n" + res.stderr).splitlines() if "Error" in ln]
            raise RuntimeError(f"Blender failed: {_tail(chr(10).join(reasons) or res.stderr or res.stdout, 3)}")
        fps = int(project["video"]["fps"])
        first = int(frames[0].stem.split("_")[1])
        media = ["-framerate", str(fps), "-start_number", str(first), "-i", str(Path(tmp) / "f_%05d.png")]
        _compose(scene, project, brand, out_path, ffmpeg, media, "format=gbrp", (mw, mh), still)


def render_scene(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    project_dir: Path,
    out_path: Path,
    hw: dict[str, Any],
    still: bool = False,
    bundle_dir: Path | None = None,
) -> str:
    """Draw one scene with its real engine and return the engine's name. Raises EngineMissing or RuntimeError."""
    ffmpeg = hw["ffmpeg"]
    mode = project["video"]["mode"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if mode != "motion_graphic" and not ffmpeg:
        raise EngineMissing("FFmpeg is not installed")
    if mode == "still_image":
        render_still_image_scene(scene, project, brand, project_dir, out_path, ffmpeg, still)
        return "still_image"
    if mode == "broll_clip":
        render_broll_scene(scene, project, brand, project_dir, out_path, ffmpeg, still)
        return "broll_keyframe" if still else "broll_clip"
    if mode == "motion_graphic":
        render_remotion_scene(scene, project, brand, project_dir, out_path, hw["has_gpu"], still, bundle_dir)
        return "remotion_still" if still else "remotion"
    engine = pick_3d_engine(scene, project)
    if engine == "blender":
        render_blender_scene(scene, project, brand, project_dir, out_path, ffmpeg, still)
    else:
        raise RuntimeError("Three.js scenes are drawn together by render_threejs_batch")
    return "3d_viewport_still" if still else engine


def main() -> int:
    parser = argparse.ArgumentParser(description="Resumable scene-level render orchestrator.")
    parser.add_argument("project_dir")
    parser.add_argument("--scenes", default="", help="Comma-separated scene IDs to render (e.g., S02,S04).")
    parser.add_argument("--preview", action="store_true", help="Render per-scene preview stills (build/previews/SXX.png) for Gate 2 review.")
    parser.add_argument("--force", action="store_true", help="Re-render even if content hash matches cached chunk.")
    parser.add_argument("--workers", type=int, default=0, help="Max parallel workers for independent FFmpeg scenes (0=auto).")
    parser.add_argument(
        "--accept-fallback", action="store_true",
        help="The user agreed to plain text cards for scenes whose engine is missing or failing. Without it, QA fails those scenes.",
    )
    parser.add_argument("--allow-unapproved", action="store_true", help="Bypass Gate 2 approval check (for smoke testing only).")
    args = parser.parse_args()

    hw = detect_hardware()
    ffmpeg = hw["ffmpeg"]
    if not args.preview and not ffmpeg:
        print("ERROR: ffmpeg is required for rendering.", file=sys.stderr)
        return 2

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
        brand = load_brand_kit(project_dir)
        sb_path = project_dir / "storyboard.json"
        sb = load_storyboard(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    scenes: list[dict[str, Any]] = sb.get("scenes", [])
    # Gate 2 comes first, before any check that reads media, bundles or renders.
    if not args.preview and not args.allow_unapproved and scenes and gate_2_blocked(project, scenes, project_dir):
        return 3
    errors, warnings = validate_storyboard(project, scenes, project_dir)
    if errors:
        print(f"ERROR: storyboard.json has {len(errors)} problem(s) to fix:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 2
    if warnings:
        print(f"[NOTE] {len(warnings)} storyboard warning(s); storyboard_build.py lists them.")

    known_ids = {s["scene_id"] for s in scenes}
    target_ids = {s.strip() for s in args.scenes.split(",") if s.strip()} if args.scenes else None
    if target_ids is not None and target_ids - known_ids:
        unknown = ", ".join(sorted(target_ids - known_ids))
        print(f"ERROR: Unknown scene ID(s): {unknown}. Available: {', '.join(sorted(known_ids))}", file=sys.stderr)
        return 2
    selected = [s for s in scenes if target_ids is None or s["scene_id"] in target_ids]
    mode = project["video"]["mode"]

    def _save() -> None:
        sb["scenes"] = scenes
        save_json(sb_path, sb)
        project["scenes"] = scenes
        save_project(project_dir, project)

    # What to draw: (scene, output path, path relative to the project, content hash)
    jobs: list[tuple[dict[str, Any], Path, str, str]] = []
    skipped_ids: list[str] = []
    for sc in selected:
        sid = sc["scene_id"]
        new_hash = (scene_preview_hash if args.preview else scene_content_hash)(sc, project, project_dir)
        rel = (sc.get("preview_image") or f"build/previews/{sid}.png") if args.preview else f"build/chunks/{sid}.mp4"
        try:
            out_abs = resolve_safe_subpath(project_dir, rel)
        except ValueError as exc:
            print(f"ERROR: Scene {sid} has unsafe preview_image: {exc}", file=sys.stderr)
            return 2
        if args.preview:
            fresh = not args.force and out_abs.exists() and sc.get("preview_hash") == new_hash
        else:
            fresh = (
                not args.force and out_abs.exists()
                and sc.get("rendered_hash") == new_hash and sc.get("render_status") == "rendered"
                and (not sc.get("fallback_used") or sc.get("accept_fallback"))
            )
        if fresh:
            skipped_ids.append(sid)
        else:
            jobs.append((sc, out_abs, str(out_abs.relative_to(project_dir)), new_hash))

    if jobs:
        # Forget the old picture first: a render that is stopped halfway must not leave a scene marked as finished.
        for sc, *_ in jobs:
            if args.preview:
                sc["preview_hash"] = None
            else:
                sc.update(rendered_hash=None, render_status="pending")
        if not args.preview:
            project["stage"] = "rendering"
            total = sum(float(sc["duration_sec"]) for sc, *_ in jobs)
            print(f"[RENDER] {len(jobs)} scene(s), {total:g} s of video. If this is stopped, run it again: finished scenes are kept.", flush=True)
        _save()

    remotion_dir = SKILL_ROOT / "engine" / "remotion-template"
    bundle: Path | None = None
    problems: dict[str, str] = {}
    failed: list[str] = []
    started, ready_sec = time.monotonic(), 0.0
    todo_sec = sum(float(sc["duration_sec"]) for sc, *_ in jobs) or 1.0
    Job = tuple[dict[str, Any], Path, str, str]

    def _progress(sc: dict[str, Any]) -> str:
        """'2 of 6, about 3 min left' from the video seconds that are ready."""
        nonlocal ready_sec
        ready_sec += float(sc["duration_sec"])
        count = finished + len(failed)
        left = (time.monotonic() - started) * (todo_sec - ready_sec) / ready_sec
        more = "" if count >= len(jobs) else f", about {max(1, round(left / 60))} min left" if left >= 45 else ", under a minute left"
        return f"{count} of {len(jobs)}{more}"

    finished = 0

    def _one(job: Job) -> tuple[str, str | None]:
        """Return (engine, why a plain card was used instead)."""
        sc, out_abs, _, _ = job
        try:
            engine = render_scene(sc, project, brand, project_dir, out_abs, hw, args.preview, bundle)
            if engine == "remotion" and sc.get("fade_edges") and ffmpeg:
                fade_finished_scene(sc, out_abs, ffmpeg, int(project["video"]["fps"]))
            return engine, None
        except EngineMissing as exc:
            return _card(job, str(exc))
        except RuntimeError as exc:
            if not args.accept_fallback:
                raise
            return _card(job, str(exc))

    def _card(job: Job, reason: str) -> tuple[str, str]:
        sc, out_abs, _, _ = job
        out_abs.parent.mkdir(parents=True, exist_ok=True)
        if args.preview:
            from storyboard_build import render_fallback_preview_still

            render_fallback_preview_still(sc, project, brand, out_abs, project_dir)
            return "pillow_preview", reason
        render_motion_card_fallback(sc, project, brand, out_abs, ffmpeg)
        return "text_card", reason

    def _finish(job: Job, result: tuple[str, str | None], unpointed: list[str] | None = None) -> None:
        nonlocal finished
        sc, _, rel, new_hash = job
        sid, (engine, reason) = sc["scene_id"], result
        if reason:
            problems[sid] = reason
        if unpointed:
            sc["unpointed_labels"] = unpointed
            print(f"  [WARN] {sid}: no pointer for {', '.join(unpointed)} (cut away, out of view, or not in the model).")
        else:
            sc.pop("unpointed_labels", None)
        finished += 1
        if args.preview:
            # A planning card is not a preview of the scene, so it never counts as one.
            sc.update(preview_image=rel, preview_hash=None if reason else new_hash, preview_note=reason)
            if not reason and sc.get("render_status", "pending") == "pending":
                sc["render_status"] = "previewed"
            said = f"[PREVIEW] {sid} -> {rel} ({engine})"
        else:
            sc.update(
                content_hash=new_hash, rendered_hash=new_hash, render_status="rendered", chunk_path=rel,
                render_engine=engine, fallback_used=bool(reason), accept_fallback=bool(reason and args.accept_fallback),
            )
            said = f"[RENDER] {sid} ready ({_progress(sc)})"
        _save()  # before it is announced: a scene that is called ready must survive a stop
        print(said, flush=True)

    def _fail(job: Job, exc: BaseException | str) -> None:
        sc = job[0]
        failed.append(sc["scene_id"])
        if not args.preview:
            sc["render_status"] = "failed"
            _progress(sc)
        _save()
        print(f"ERROR: Scene {sc['scene_id']} failed to render: {exc}", file=sys.stderr, flush=True)

    try:
        if mode == "motion_graphic" and len(jobs) > 1:
            bundle = build_remotion_bundle(remotion_dir, _quiet_npm_env(hw["has_gpu"]))
        three: dict[str, Job] = {}
        if mode == "3d_anatomy":
            batch = []
            for job in jobs:
                sc = job[0]
                try:
                    if pick_3d_engine(sc, project) == "threejs":
                        batch.append(threejs_job(sc, project, brand, project_dir, job[1], args.preview))
                        three[sc["scene_id"]] = job
                except EngineMissing:
                    pass  # reported below, for this scene alone
                except ValueError as exc:
                    three[sc["scene_id"]] = job
                    _fail(job, exc)

            def _drawn(row: dict[str, Any]) -> None:
                job = three[row["scene_id"]]
                sc, out_abs, _, _ = job
                try:
                    if row.get("error"):
                        if not args.accept_fallback:
                            raise RuntimeError(row["error"])
                        return _finish(job, _card(job, row["error"]))
                    if sc.get("fade_edges") and not args.preview:
                        fade_finished_scene(sc, out_abs, ffmpeg, int(project["video"]["fps"]))
                    _finish(job, ("3d_viewport_still" if args.preview else "threejs", None), row.get("unpointed"))
                except Exception as exc:  # one bad scene must not lose the others
                    _fail(job, exc)

            if batch:
                render_threejs_batch(batch, project_dir, hw["has_gpu"], _drawn)

        max_workers = args.workers if args.workers > 0 else min(4, max(1, hw["cpu_count"] // 2))
        workers = max_workers if mode in {"still_image", "broll_clip"} else 1
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_one, job): job for job in jobs if job[0]["scene_id"] not in three}
            for fut in as_completed(futures):
                try:
                    _finish(futures[fut], fut.result())
                except Exception as exc:  # one bad scene must not lose the others
                    _fail(futures[fut], exc)
    finally:
        if bundle is not None:
            shutil.rmtree(bundle, ignore_errors=True)

    if problems:
        what = "planning cards" if args.preview else "plain text cards"
        print(f"\n[FALLBACK] {len(problems)} scene(s) are {what}, not real pictures:")
        for sid, reason in sorted(problems.items()):
            print(f"  {sid}: {reason}")
        if not args.preview and not args.accept_fallback:
            print("  QA will fail these scenes. Fix the engine and render again, or, if the user agrees to cards, add --accept-fallback.")
    if failed:
        print(f"{len(failed)} scene(s) failed: {', '.join(sorted(failed))}", file=sys.stderr)
        return 1
    if args.preview:
        kept = f", {len(skipped_ids)} unchanged and kept" if skipped_ids else ""
        print(f"Preview generation complete: {len(jobs)} scene still(s) written{kept}.")
        return 0
    if skipped_ids:
        shown = ", ".join(skipped_ids[:8]) + (f" ... (+{len(skipped_ids) - 8})" if len(skipped_ids) > 8 else "")
        print(f"[SKIP] {len(skipped_ids)} unchanged scene(s): {shown}")
    if all(s.get("render_status") == "rendered" for s in scenes):
        project["stage"] = "rendered"
    save_project(project_dir, project)
    print(f"Render complete: {len(jobs)} rendered, {len(skipped_ids)} cached/skipped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
