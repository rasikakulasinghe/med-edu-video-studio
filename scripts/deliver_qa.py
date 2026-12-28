#!/usr/bin/env python3
"""Automated Quality Gate for med-edu-video-studio final MP4 delivery."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from common import contrast_ratio, load_brand_kit, load_json, load_project, save_project, which_any


def ffprobe_streams(ffprobe: str, mp4: Path) -> dict[str, Any]:
    res = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def measure_lufs(ffmpeg: str, mp4: Path) -> float | None:
    res = subprocess.run(
        [ffmpeg, "-i", str(mp4), "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    matches = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", res.stderr)
    return float(matches[-1]) if matches else None


def build_contact_sheet(ffmpeg: str, mp4: Path, duration: float, out_jpg: Path, cols: int = 3, rows: int = 2) -> tuple[int, int]:
    from PIL import Image, ImageDraw

    total = cols * rows
    tmp_dir = out_jpg.parent / "_qa_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    thumbs: list[tuple[float, Image.Image]] = []
    black_frames = 0

    for i in range(total):
        t = max(0.2, min(max(0.2, duration - 0.2), duration * (i + 0.5) / total))
        fp = tmp_dir / f"f_{i:02d}.png"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", str(fp)],
            check=True,
        )
        im = Image.open(fp).convert("RGB")
        # Check average luma for black frame detection
        small = im.resize((32, 18))
        pixels = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
        avg_luma = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in pixels) / max(1, len(pixels))
        if avg_luma < 4.0:
            black_frames += 1
        im.thumbnail((480, 480))
        thumbs.append((t, im))
        fp.unlink(missing_ok=True)
    tmp_dir.rmdir()

    if not thumbs:
        return 0, 0
    tw, th = thumbs[0][1].size
    sheet = Image.new("RGB", (cols * tw, rows * (th + 24)), (10, 14, 22))
    draw = ImageDraw.Draw(sheet)
    for idx, (t, im) in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x, y = c * tw, r * (th + 24)
        sheet.paste(im, (x, y + 24))
        draw.text((x + 10, y + 5), f"t = {t:.1f}s", fill=(56, 189, 248))
    sheet.save(out_jpg, quality=90)
    return len(thumbs), black_frames


def main() -> int:
    parser = argparse.ArgumentParser(description="Run final automated QA gate on rendered medical video.")
    parser.add_argument("project_dir")
    args = parser.parse_args()

    ffmpeg = which_any("ffmpeg")
    ffprobe = which_any("ffprobe")
    if not ffmpeg or not ffprobe:
        print("ERROR: ffmpeg and ffprobe are required for QA.", file=sys.stderr)
        return 2

    project_dir = Path(args.project_dir).resolve()
    project = load_project(project_dir)
    brand = load_brand_kit(project_dir)
    final_mp4 = project_dir / "output" / "final.mp4"
    if not final_mp4.exists():
        print(f"FAIL: {final_mp4} does not exist.", file=sys.stderr)
        return 1

    failures: list[str] = []
    warnings: list[str] = []

    info = ffprobe_streams(ffprobe, final_mp4)
    v_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    a_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]

    if not v_streams:
        failures.append("No video stream found in output/final.mp4")
    else:
        vs = v_streams[0]
        exp_w, exp_h = int(project["video"]["width"]), int(project["video"]["height"])
        if int(vs.get("width", 0)) != exp_w or int(vs.get("height", 0)) != exp_h:
            failures.append(f"Resolution mismatch: got {vs.get('width')}x{vs.get('height')}, expected {exp_w}x{exp_h}")

    actual_dur = float(info.get("format", {}).get("duration", 0.0))
    sb_path = project_dir / "storyboard.json"
    scenes = load_json(sb_path).get("scenes", []) if sb_path.exists() else project.get("scenes", [])
    expected_dur = sum(float(s["duration_sec"]) for s in scenes)
    if expected_dur > 0 and abs(actual_dur - expected_dur) > 0.75:
        warnings.append(f"Duration drift: final={actual_dur:.2f}s vs scenes sum={expected_dur:.2f}s")

    sound_mode = project["audio"]["sound_mode"]
    lufs = None
    if sound_mode == "silent":
        if a_streams:
            failures.append("Sound mode is 'silent' but output/final.mp4 contains an audio stream.")
    else:
        if not a_streams:
            failures.append(f"Sound mode is '{sound_mode}' but output/final.mp4 has no audio stream.")
        else:
            lufs = measure_lufs(ffmpeg, final_mp4)
            target_lufs = float(project["audio"].get("target_lufs", -14.0))
            if lufs is not None and abs(lufs - target_lufs) > 2.5:
                warnings.append(f"Audio loudness {lufs:.1f} LUFS deviates from target {target_lufs:.1f} LUFS.")

    sub_mode = project["subtitles"]["mode"]
    if sub_mode in ("soft_srt_vtt", "both"):
        for ext in ("srt", "vtt"):
            sp = project_dir / "output" / f"subtitles.{ext}"
            if not sp.exists() or sp.stat().st_size == 0:
                failures.append(f"Expected subtitle deliverable missing or empty: {sp.name}")

    # WCAG Brand Contrast check
    pal = brand["palette"]
    ratio = contrast_ratio(pal["text_primary"], pal["background"])
    if ratio < 4.5:
        failures.append(f"Brand primary text contrast {ratio}:1 is below WCAG AA 4.5:1")

    # Contact sheet & black frame check
    sheet_path = project_dir / "build" / "contact_sheet_final.jpg"
    sampled, black_frames = build_contact_sheet(ffmpeg, final_mp4, actual_dur, sheet_path)
    if black_frames > 0:
        warnings.append(f"Detected {black_frames}/{sampled} near-black sampled frame(s); visually verify contact sheet.")

    print("=== med-edu-video-studio QA Report ===")
    print(f"  File       : {final_mp4}")
    print(f"  Duration   : {actual_dur:.2f}s (expected {expected_dur:.2f}s)")
    print(f"  Audio      : {sound_mode}" + (f" ({lufs:.1f} LUFS)" if lufs is not None else ""))
    print(f"  Subtitles  : {sub_mode}")
    print(f"  WCAG Text  : {ratio:.2f}:1")
    print(f"  Sheet      : {sheet_path} ({sampled} frames, {black_frames} dark)")

    for w in warnings:
        print(f"  [WARN] {w}")
    for f in failures:
        print(f"  [FAIL] {f}")

    if failures:
        return 1

    project["stage"] = "qa_passed"
    save_project(project_dir, project)
    print("QA RESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
