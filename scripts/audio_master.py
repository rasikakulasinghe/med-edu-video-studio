#!/usr/bin/env python3
"""Concatenate scene chunks, apply sound mode (silent / dry / -14 LUFS mix), and burn subtitles."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from common import load_json, load_project, probe_media_duration, save_project, which_any


def main() -> int:
    parser = argparse.ArgumentParser(description="Master final MP4 with audio mix and subtitles.")
    parser.add_argument("project_dir")
    args = parser.parse_args()

    ffmpeg = which_any("ffmpeg")
    if not ffmpeg:
        print("ERROR: ffmpeg is required for mastering.", file=sys.stderr)
        return 2

    project_dir = Path(args.project_dir).resolve()
    project = load_project(project_dir)
    sb_path = project_dir / "storyboard.json"
    scenes = load_json(sb_path).get("scenes", []) if sb_path.exists() else project.get("scenes", [])
    if not scenes:
        print("ERROR: No scenes found.", file=sys.stderr)
        return 2

    # 1. Concatenate rendered scene chunks
    chunks: list[Path] = []
    for sc in scenes:
        chunk = project_dir / "build" / "chunks" / f"{sc['scene_id']}.mp4"
        if not chunk.exists():
            print(f"ERROR: Missing rendered chunk {chunk}. Run render_orchestrator.py first.", file=sys.stderr)
            return 2
        chunks.append(chunk)

    concat_list = project_dir / "build" / "concat_list.txt"
    concat_list.write_text(
        "\n".join(f"file '{c.resolve().as_posix()}'" for c in chunks) + "\n",
        encoding="utf-8",
    )
    video_only = project_dir / "build" / "video_concat.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-an",
            str(video_only),
        ],
        check=True,
    )

    video_dur = probe_media_duration(video_only) or float(project["video"]["target_duration_sec"])
    sound_mode = project["audio"]["sound_mode"]
    sub_mode = project["subtitles"]["mode"]
    ass_path = project_dir / "build" / "captions_burned.ass"
    burn_subs = sub_mode in ("burned_in", "both") and ass_path.exists()

    vf_args: list[str] = []
    if burn_subs:
        # Escape path for ffmpeg ass filter cross-platform
        escaped = ass_path.resolve().as_posix().replace(":", "\\:")
        vf_args = ["-vf", f"ass='{escaped}'"]

    final_mp4 = project_dir / "output" / "final.mp4"
    final_mp4.parent.mkdir(parents=True, exist_ok=True)

    if sound_mode == "silent":
        cmd = [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(video_only),
            *vf_args,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-movflags",
            "+faststart",
            "-an",
            str(final_mp4),
        ]
        subprocess.run(cmd, check=True)
    else:
        voice_wav = project_dir / "build" / "voice.wav"
        if not voice_wav.exists():
            print(f"ERROR: Sound mode is '{sound_mode}' but {voice_wav} does not exist.", file=sys.stderr)
            return 2
        master_wav = project_dir / "build" / "stems" / "master_audio.wav"
        master_wav.parent.mkdir(parents=True, exist_ok=True)
        target_lufs = float(project["audio"].get("target_lufs", -14.0))

        if sound_mode == "narration_only":
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(voice_wav),
                    "-af",
                    f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(master_wav),
                ],
                check=True,
            )
        else:
            # Subtle clinical ambient bed synthesized cleanly via sine harmonics, ducked heavily under voice
            bed_wav = project_dir / "build" / "stems" / "ambient_bed.wav"
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"sine=frequency=110:duration={video_dur:.2f}",
                    "-f",
                    "lavfi",
                    "-i",
                    f"sine=frequency=164.81:duration={video_dur:.2f}",
                    "-filter_complex",
                    "[0:a][1:a]amix=inputs=2:duration=shortest,lowpass=f=320,volume=0.025,afade=t=in:d=1.2,afade=t=out:st="
                    f"{max(0.0, video_dur - 1.5):.2f}:d=1.5[out]",
                    "-map",
                    "[out]",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(bed_wav),
                ],
                check=True,
            )
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(voice_wav),
                    "-i",
                    str(bed_wav),
                    "-filter_complex",
                    "[0:a]aformat=channel_layouts=stereo,asplit=2[v1][v2];"
                    "[1:a][v2]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350[ducked];"
                    f"[v1][ducked]amix=inputs=2:duration=first,loudnorm=I={target_lufs}:TP=-1.5:LRA=9[mix]",
                    "-map",
                    "[mix]",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(master_wav),
                ],
                check=True,
            )

        cmd = [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(video_only),
            "-i",
            str(master_wav),
            *vf_args,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ]
        subprocess.run(cmd, check=True)

    final_dur = probe_media_duration(final_mp4)
    project["stage"] = "mastered"
    project["video"]["measured_duration_sec"] = round(final_dur, 3) if final_dur else project["video"]["measured_duration_sec"]
    save_project(project_dir, project)
    print(f"Mastered final MP4: {final_mp4} (duration={final_dur:.2f}s, sound={sound_mode}, burned_subs={burn_subs})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
