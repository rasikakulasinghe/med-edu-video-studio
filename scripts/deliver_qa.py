#!/usr/bin/env python3
"""Automated Quality Gate for med-edu-video-studio final MP4 delivery."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from anatomy_library import is_reviewed, load_model
from common import (
    SILENCE_DB,
    TTS_PROVIDERS,
    VOICE_MODES,
    approval_problem,
    audio_peak_db,
    contrast_ratio,
    delivery_fingerprint,
    load_brand_kit,
    load_json,
    load_project,
    load_ttf_font,
    probe_media_duration,
    save_project,
    subtitle_fingerprint,
    unresolved_markers,
    voice_problem,
    which_any,
)
from storyboard_checks import validate_storyboard


def ffprobe_streams(ffprobe: str, mp4: Path) -> dict[str, Any]:
    res = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def parse_fps(stream: dict[str, Any]) -> float | None:
    raw = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or ""
    if "/" in raw:
        num, den = raw.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d > 0 else None
        except ValueError:
            return None
    try:
        return float(raw)
    except ValueError:
        return None


def measure_lufs(ffmpeg: str, mp4: Path) -> float | None:
    res = subprocess.run(
        [ffmpeg, "-i", str(mp4), "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    matches = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", res.stderr)
    return float(matches[-1]) if matches else None


def sample_times(scenes: list[dict[str, Any]], duration: float, least: int = 6) -> list[tuple[str, float]]:
    """(name, second) of the frames to look at: every scene is in the sheet, late enough that its labels have arrived."""
    per = max(1, math.ceil(least / max(1, len(scenes))))
    out: list[tuple[str, float]] = []
    start = 0.0
    for sc in scenes:
        length = float(sc["duration_sec"])
        for i in range(per):
            at = start + length * (0.8 if per == 1 else 0.15 + 0.7 * i / (per - 1))
            out.append((str(sc["scene_id"]), round(max(0.0, min(at, duration - 0.1)), 2)))
        start += length
    return out


def build_contact_sheet(ffmpeg: str, mp4: Path, frames: list[tuple[str, float]], out_jpg: Path) -> tuple[int, list[str]]:
    """Save one picture with a frame for every entry. Returns the number of frames and the names of the near-black ones."""
    try:
        from PIL import Image, ImageDraw, ImageStat
    except ImportError:
        return 0, []

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    small = len(frames) > 24
    cols = 3 if len(frames) <= 12 else 4 if not small else 6

    def grab(item: tuple[int, tuple[str, float]]) -> Any:
        i, (_, t) = item
        fp = Path(tmp) / f"f_{i:03d}.png"
        subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", str(fp)], check=False)
        if not fp.exists():
            return None
        with Image.open(fp) as raw:
            im = raw.convert("RGB")
        im.thumbnail((320, 320) if small else (480, 480))
        return im

    with tempfile.TemporaryDirectory(prefix="med_edu_qa_") as tmp, ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:
        pictures = list(pool.map(grab, enumerate(frames)))
    thumbs = [(name, t, im) for (name, t), im in zip(frames, pictures) if im is not None]
    if not thumbs:
        return 0, []
    dark = [f"{name} ({t:.1f} s)" for name, t, im in thumbs if ImageStat.Stat(im.convert("L")).mean[0] < 4.0]
    tw, th = thumbs[0][2].size
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * (th + 26)), (10, 14, 22))
    draw = ImageDraw.Draw(sheet)
    font = load_ttf_font(15, bold=True)
    for idx, (name, t, im) in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x, y = c * tw, r * (th + 26)
        sheet.paste(im, (x, y + 26))
        draw.text((x + 10, y + 4), f"{name}   t = {t:.1f}s", fill=(56, 189, 248), font=font)
    sheet.save(out_jpg, quality=88)
    return len(thumbs), dark


def write_credits(project: dict[str, Any], scenes: list[dict[str, Any]], project_dir: Path) -> Path:
    """output/credits.md: everything that has to go with the clip when it is published, in one file."""
    lines = [f"# Sources and credits: {project['title']}", "", "For medical education only.", "", "## Sources by scene", ""]
    lines += [f"- {s['scene_id']} {s['title']}: {s.get('citation_tag') or 'no source given'}" for s in scenes]
    models: dict[str, list[str]] = {}
    for s in scenes:
        if s.get("anatomy_model") and load_model(s["anatomy_model"]):
            models.setdefault(s["anatomy_model"], []).append(s["scene_id"])
    if models:
        lines += ["", "## 3D models", ""]
        for name, where in models.items():
            info = load_model(name)
            review = info["review"]
            state = f"reviewed by {review['reviewer']} on {review['date']}" if is_reviewed(info) else "NOT YET REVIEWED by a clinician"
            lines.append(f"- {info['title']} ({', '.join(where)}): {info['credit']}. {info['source']['url']}. {info['licence']['url']}. {state}.")
    drawn = [s["scene_id"] for s in scenes if s.get("anatomy_preset") and project["video"]["mode"] == "3d_anatomy"]
    if drawn:
        lines += ["", f"Schematic model, not to scale: {', '.join(drawn)}."]
    removed = [f"{s['scene_id']} ({', '.join(map(str, s['hide_structures']))})" for s in scenes if s.get("hide_structures")]
    if removed:
        lines += ["", f"Structures left out of the picture: {'; '.join(removed)}."]
    cards = [s["scene_id"] for s in scenes if s.get("fallback_used")]
    if cards:
        lines += ["", f"Plain text card instead of the planned picture: {', '.join(cards)}."]
    log = project_dir / "assets_license.md"
    used = [str(s.get("asset_path")) for s in scenes if s.get("asset_path")]
    rows = [ln for ln in log.read_text(encoding="utf-8").splitlines() if ln.startswith("| `")] if log.exists() else []
    rows = [ln for ln in rows if any(f"`{u}`" in ln for u in used)]
    if rows:
        lines += ["", "## Images, footage and models from files", "", "| Scene | File | From | Licence | Credit |", "| :--- | :--- | :--- | :--- | :--- |", *rows]
    unlisted = [u for u in dict.fromkeys(used) if not any(f"`{u}`" in ln for ln in rows)]
    if unlisted:
        lines += ["", f"No licence recorded for: {', '.join(unlisted)}."]
    if project["audio"].get("sound_mode") in VOICE_MODES and project["audio"].get("tts_provider") in TTS_PROVIDERS:
        lines += ["", f"Voice: computer generated ({project['audio']['tts_provider']})."]
    path = project_dir / "output" / "credits.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run final automated QA gate on rendered medical video.")
    parser.add_argument("project_dir")
    args = parser.parse_args()

    ffmpeg = which_any("ffmpeg", "ffmpeg.exe")
    ffprobe = which_any("ffprobe", "ffprobe.exe")
    if not ffmpeg or not ffprobe:
        print("ERROR: ffmpeg and ffprobe are required for QA.", file=sys.stderr)
        return 2

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
        brand = load_brand_kit(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    final_mp4 = project_dir / "output" / "final.mp4"
    if not final_mp4.exists():
        print(f"FAIL: {final_mp4} does not exist.", file=sys.stderr)
        return 1

    failures: list[str] = []
    warnings: list[str] = []

    info = ffprobe_streams(ffprobe, final_mp4)
    v_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    a_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]

    def _parse_rate_str(raw: str) -> float | None:
        if not raw:
            return None
        if "/" in raw:
            n, d = raw.split("/", 1)
            try:
                den = float(d)
                return float(n) / den if den > 0 else None
            except ValueError:
                return None
        try:
            return float(raw)
        except ValueError:
            return None

    capcut_issues: list[str] = []
    v_codec = "none"
    v_pix = "none"
    v_sar = "1:1"
    if not v_streams:
        failures.append("No video stream found in output/final.mp4")
    else:
        vs = v_streams[0]
        exp_w, exp_h = int(project["video"]["width"]), int(project["video"]["height"])
        if int(vs.get("width", 0)) != exp_w or int(vs.get("height", 0)) != exp_h:
            failures.append(f"Resolution mismatch: got {vs.get('width')}x{vs.get('height')}, expected {exp_w}x{exp_h}")
        exp_fps = int(project["video"]["fps"])
        actual_fps = parse_fps(vs)
        if actual_fps is not None and abs(actual_fps - exp_fps) > 1.0:
            warnings.append(f"FPS drift: final={actual_fps:.2f} vs expected={exp_fps}")

        # CapCut timeline joinability invariants: H.264, yuv420p, SAR 1:1, CFR
        v_codec = str(vs.get("codec_name") or "").lower()
        v_pix = str(vs.get("pix_fmt") or "").lower()
        v_sar = str(vs.get("sample_aspect_ratio") or "1:1")
        if v_codec != "h264":
            msg = f"CapCut compatibility: video codec is '{v_codec}', expected 'h264'."
            failures.append(msg)
            capcut_issues.append(msg)
        if v_pix != "yuv420p":
            msg = f"CapCut compatibility: pixel format is '{v_pix}', expected 'yuv420p'."
            failures.append(msg)
            capcut_issues.append(msg)
        if v_sar not in {"1:1", "N/A", ""}:
            msg = f"CapCut compatibility: non-square SAR '{v_sar}' (expected 1:1 for clean timeline joins)."
            failures.append(msg)
            capcut_issues.append(msg)
        avg_r = _parse_rate_str(str(vs.get("avg_frame_rate") or ""))
        r_r = _parse_rate_str(str(vs.get("r_frame_rate") or ""))
        if avg_r is not None and r_r is not None and abs(avg_r - r_r) > 0.5:
            msg = f"CapCut compatibility: variable frame rate detected (avg={avg_r:.2f} vs r={r_r:.2f}); CFR required."
            warnings.append(msg)
            capcut_issues.append(msg)

    raw_dur = info.get("format", {}).get("duration", 0.0)
    try:
        actual_dur = float(raw_dur)
    except (ValueError, TypeError):
        actual_dur = 0.0

    sb_path = project_dir / "storyboard.json"
    scenes = load_json(sb_path).get("scenes", []) if sb_path.exists() else project.get("scenes", [])
    sb_errors, sb_warnings = validate_storyboard(project, scenes, project_dir)
    if sb_errors:
        for err in sb_errors:
            print(f"  [FAIL] {err}")
        print("QA RESULT: FAIL")
        return 1
    warnings.extend(sb_warnings)
    expected_dur = sum(float(s["duration_sec"]) for s in scenes)
    drift = abs(actual_dur - expected_dur)
    if drift > 0.4:
        (failures if drift > 1.0 else warnings).append(f"Duration drift: final={actual_dur:.2f}s vs scenes sum={expected_dur:.2f}s")

    approval = approval_problem(project, scenes, project_dir)
    if approval:
        failures.append(f"The storyboard is not approved as it stands: {approval}.")
    if project.get("mastered_for") != delivery_fingerprint(project, scenes, project_dir):
        failures.append("final.mp4 is older than the storyboard, voice, subtitles or sound settings. Run skill_ops.py --resume.")
    cards = [str(s.get("scene_id")) for s in scenes if s.get("fallback_used") and not s.get("accept_fallback")]
    if cards:
        failures.append(
            f"{', '.join(cards)}: plain text card instead of the planned picture. Install or fix the engine and render again, "
            "or render with --accept-fallback if the user agreed to cards."
        )
    accepted = [str(s.get("scene_id")) for s in scenes if s.get("fallback_used") and s.get("accept_fallback")]
    if accepted:
        warnings.append(f"{', '.join(accepted)}: plain text card, accepted by the user. Say so when delivering.")
    for name, count in unresolved_markers(project_dir).items():
        failures.append(f"{name} still has {count} TODO / TBD / UNVERIFIED marker(s). Check the facts or remove the claims.")

    sound_mode = project["audio"]["sound_mode"]
    lufs = None
    audio_desc = "silent"
    if sound_mode == "silent":
        if a_streams:
            failures.append("Sound mode is 'silent' but output/final.mp4 contains an audio stream.")
    else:
        if not a_streams:
            failures.append(f"Sound mode is '{sound_mode}' but output/final.mp4 has no audio stream.")
            audio_desc = "missing audio"
        else:
            a_st = a_streams[0]
            a_codec = str(a_st.get("codec_name") or "").lower()
            a_sr = str(a_st.get("sample_rate") or "?")
            a_ch = int(a_st.get("channels") or 0)
            ch_label = "stereo" if a_ch == 2 else (f"{a_ch}ch")
            audio_desc = f"{a_sr}Hz {ch_label} {a_codec.upper()}"
            if a_codec != "aac":
                msg = f"CapCut compatibility: audio codec is '{a_codec}', expected 'aac'."
                failures.append(msg)
                capcut_issues.append(msg)
            if a_sr != "48000" or a_ch != 2:
                warnings.append(f"CapCut audio recommendation: got {a_sr}Hz/{a_ch}ch, prefer 48000Hz stereo AAC.")
            lufs = measure_lufs(ffmpeg, final_mp4)
            target_lufs = float(project["audio"].get("target_lufs", -14.0))
            peak = audio_peak_db(final_mp4)
            cues_only = sound_mode == "music_only" and project["audio"].get("background_music", "none") == "none"
            if peak is None or peak < SILENCE_DB:
                failures.append(f"Sound mode is '{sound_mode}' but the audio track is silent.")
            elif lufs is not None and not cues_only and abs(lufs - target_lufs) > 2.0:
                (failures if abs(lufs - target_lufs) > 6.0 else warnings).append(
                    f"Audio loudness {lufs:.1f} LUFS is off the target of {target_lufs:.1f} ± 2.0 LUFS."
                )
        if sound_mode in VOICE_MODES:
            problem = voice_problem(project, scenes, project_dir)
            if problem:
                failures.append(problem[0].upper() + problem[1:] + ".")
            voice_dur = probe_media_duration(project_dir / "build" / "voice.wav")
            if voice_dur is not None and voice_dur > actual_dur + 0.25:
                failures.append(f"The last {voice_dur - actual_dur:.1f} s of the voice are cut off (voice {voice_dur:.1f} s, video {actual_dur:.1f} s).")

    sub_mode = project["subtitles"]["mode"]
    if sub_mode in ("soft_srt_vtt", "both"):
        for ext in ("srt", "vtt"):
            sp = project_dir / "output" / f"subtitles.{ext}"
            if not sp.exists() or sp.stat().st_size == 0:
                failures.append(f"Expected subtitle deliverable missing or empty: {sp.name}")
    if sub_mode in ("burned_in", "both"):
        ass_p = project_dir / "build" / "captions_burned.ass"
        if not ass_p.exists() or ass_p.stat().st_size == 0:
            failures.append("Burned-in subtitles requested but build/captions_burned.ass is missing or empty.")

    pal = brand["palette"]
    ratio = contrast_ratio(pal["text_primary"], pal["background"])
    if ratio < 4.5:
        failures.append(f"Brand primary text contrast {ratio}:1 is below WCAG AA 4.5:1")
    accent_ratio = contrast_ratio(pal.get("accent_primary", "#38BDF8"), pal["background"])
    if accent_ratio < 3.0:
        warnings.append(f"Brand accent contrast {accent_ratio}:1 is below WCAG AA graphical minimum 3.0:1")

    if sub_mode != "off":
        if project["subtitles"].get("built_for") != subtitle_fingerprint(project, scenes):
            failures.append("The subtitles are older than the storyboard. Run subtitle_engine.py and audio_master.py again.")
        checks_path = project_dir / "build" / "subtitle_checks.txt"
        if checks_path.exists():
            lines = checks_path.read_text(encoding="utf-8").splitlines()
            warnings.extend(f"Subtitles: {ln}" for ln in lines[:8])
            if len(lines) > 8:
                warnings.append(f"Subtitles: {len(lines) - 8} more check(s) in build/subtitle_checks.txt.")

    sheet_path = project_dir / "build" / "contact_sheet_final.jpg"
    sampled, dark = build_contact_sheet(ffmpeg, final_mp4, sample_times(scenes, actual_dur), sheet_path)
    if dark:
        warnings.append(f"Almost black: {', '.join(dark)}. Look at the contact sheet.")
    for sc in scenes:
        if sc.get("unpointed_labels"):
            warnings.append(f"{sc['scene_id']}: no pointer for {', '.join(sc['unpointed_labels'])}. Check that the label is still true.")

    capcut_summary = "PASS" if not capcut_issues else f"ISSUES ({len(capcut_issues)})"
    print("=== med-edu-video-studio QA Report ===")
    print(f"  File       : {final_mp4}")
    print(f"  CapCut Join: {capcut_summary} ({v_codec} {v_pix}, SAR {v_sar}, {audio_desc})")
    print(f"  Duration   : {actual_dur:.2f}s (expected {expected_dur:.2f}s)")
    print(f"  Audio      : {sound_mode}" + (f" ({lufs:.1f} LUFS)" if lufs is not None else ""))
    print(f"  Subtitles  : {sub_mode}")
    print(f"  WCAG Text  : {ratio:.2f}:1 | Accent: {accent_ratio:.2f}:1")
    print(f"  Sheet      : {sheet_path} ({sampled} frames of {len(scenes)} scenes, {len(dark)} dark)")

    for w in warnings:
        print(f"  [WARN] {w}")
    for f in failures:
        print(f"  [FAIL] {f}")

    if failures:
        print("QA RESULT: FAIL")
        return 1

    project["stage"] = "qa_passed"
    save_project(project_dir, project)
    print(f"  Credits    : {write_credits(project, scenes, project_dir)}")
    print("QA RESULT: PASS" + (" (with warnings)" if warnings else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
