#!/usr/bin/env python3
"""Automated Quality Gate for med-edu-video-studio final MP4 delivery."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from common import (
    SILENCE_DB,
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


def build_contact_sheet(ffmpeg: str, mp4: Path, duration: float, out_jpg: Path, cols: int = 3, rows: int = 2) -> tuple[int, int]:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return 0, 0

    total = cols * rows
    tmp_dir = out_jpg.parent / "_qa_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    thumbs: list[tuple[float, Image.Image]] = []
    black_frames = 0

    try:
        safe_dur = max(0.2, duration)
        timestamps = [max(0.0, min(max(0.0, safe_dur - 0.1), safe_dur * (i + 0.5) / total)) for i in range(total)]

        # Fast single-pass extraction via fps filter; falls back to per-timestamp seek for ultra-short clips
        sample_rate = max(0.05, total / safe_dur)
        pattern = str(tmp_dir / "batch_%02d.png")
        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error", "-i", str(mp4),
                "-vf", f"fps={sample_rate:.6f}",
                "-frames:v", str(total), pattern,
            ],
            check=False,
        )
        batch_files = sorted(tmp_dir.glob("batch_*.png"))
        frame_pairs: list[tuple[float, Path]] = []
        if len(batch_files) >= max(2, total - 1):
            for idx, fp in enumerate(batch_files[:total]):
                t = timestamps[min(idx, len(timestamps) - 1)]
                frame_pairs.append((t, fp))
        else:
            for i, t in enumerate(timestamps):
                fp = tmp_dir / f"f_{i:02d}.png"
                subprocess.run(
                    [ffmpeg, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", str(fp)],
                    check=False,
                )
                if not fp.exists():
                    subprocess.run(
                        [ffmpeg, "-y", "-v", "error", "-i", str(mp4), "-frames:v", "1", str(fp)],
                        check=False,
                    )
                if fp.exists():
                    frame_pairs.append((t, fp))

        for t, fp in frame_pairs:
            with Image.open(fp) as raw_im:
                im = raw_im.convert("RGB")
            small = im.resize((32, 18))
            pixels = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
            avg_luma = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in pixels) / max(1, len(pixels))
            if avg_luma < 4.0:
                black_frames += 1
            im.thumbnail((480, 480))
            thumbs.append((t, im))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if not thumbs:
        return 0, 0
    tw, th = thumbs[0][1].size
    sheet = Image.new("RGB", (cols * tw, rows * (th + 26)), (10, 14, 22))
    draw = ImageDraw.Draw(sheet)
    font = load_ttf_font(15, bold=True)
    for idx, (t, im) in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x, y = c * tw, r * (th + 26)
        sheet.paste(im, (x, y + 26))
        draw.text((x + 10, y + 4), f"t = {t:.1f}s", fill=(56, 189, 248), font=font)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg, quality=88)
    return len(thumbs), black_frames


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
    sampled, black_frames = build_contact_sheet(ffmpeg, final_mp4, actual_dur, sheet_path)
    if black_frames > 0:
        warnings.append(f"Detected {black_frames}/{sampled} near-black sampled frame(s); visually verify contact sheet.")

    capcut_summary = "PASS" if not capcut_issues else f"ISSUES ({len(capcut_issues)})"
    print("=== med-edu-video-studio QA Report ===")
    print(f"  File       : {final_mp4}")
    print(f"  CapCut Join: {capcut_summary} ({v_codec} {v_pix}, SAR {v_sar}, {audio_desc})")
    print(f"  Duration   : {actual_dur:.2f}s (expected {expected_dur:.2f}s)")
    print(f"  Audio      : {sound_mode}" + (f" ({lufs:.1f} LUFS)" if lufs is not None else ""))
    print(f"  Subtitles  : {sub_mode}")
    print(f"  WCAG Text  : {ratio:.2f}:1 | Accent: {accent_ratio:.2f}:1")
    print(f"  Sheet      : {sheet_path} ({sampled} frames, {black_frames} dark)")

    for w in warnings:
        print(f"  [WARN] {w}")
    for f in failures:
        print(f"  [FAIL] {f}")

    if failures:
        print("QA RESULT: FAIL")
        return 1

    project["stage"] = "qa_passed"
    save_project(project_dir, project)
    print("QA RESULT: PASS" + (" (with warnings)" if warnings else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
