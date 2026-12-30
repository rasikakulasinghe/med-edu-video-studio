#!/usr/bin/env python3
"""Concatenate scene chunks, apply sound mode (silent / dry / -14 LUFS mix), and burn subtitles."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from common import (
    escape_ffmpeg_concat_path,
    load_json,
    load_project,
    probe_media_duration,
    save_project,
    which_any,
)


def two_pass_loudnorm(ffmpeg: str, in_wav: Path, out_wav: Path, target_lufs: float, target_dur: float) -> None:
    """Apply accurate 2-pass EBU R128 loudness normalization with silence padding to target_dur."""
    measure = subprocess.run(
        [
            ffmpeg, "-y", "-i", str(in_wav),
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9:print_format=json",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    af = f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9"
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", measure.stderr, re.DOTALL)
    if match:
        try:
            stats = json.loads(match.group(0))
            in_i = float(stats["input_i"])
            if -70.0 < in_i < 0.0:
                af = (
                    f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9:linear=true:"
                    f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
                    f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
                    f"offset={stats['target_offset']}"
                )
        except (ValueError, KeyError, json.JSONDecodeError):
            pass

    # Pad trailing silence if voice is slightly shorter than video, then trim cleanly to target_dur
    af_full = f"{af},apad=whole_dur={target_dur:.3f},atrim=0:{target_dur:.3f}"
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", str(in_wav), "-af", af_full, "-ar", "48000", "-ac", "2", str(out_wav)],
        check=True,
    )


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

    chunks: list[Path] = []
    for sc in scenes:
        chunk = project_dir / "build" / "chunks" / f"{sc['scene_id']}.mp4"
        if not chunk.exists():
            print(f"ERROR: Missing rendered chunk {chunk}. Run render_orchestrator.py first.", file=sys.stderr)
            return 2
        chunks.append(chunk)

    concat_list = project_dir / "build" / "concat_list.txt"
    concat_list.parent.mkdir(parents=True, exist_ok=True)
    concat_list.write_text(
        "\n".join(f"file '{escape_ffmpeg_concat_path(c)}'" for c in chunks) + "\n",
        encoding="utf-8",
    )

    # Measure total duration from chunks directly without a redundant full-video H.264 re-encode!
    chunk_durs = [probe_media_duration(c) for c in chunks]
    if all(d is not None for d in chunk_durs):
        video_dur = sum(float(d) for d in chunk_durs if d is not None)
    else:
        video_dur = sum(float(sc["duration_sec"]) for sc in scenes)

    sound_mode = project["audio"]["sound_mode"]
    sub_mode = project["subtitles"]["mode"]
    ass_path = project_dir / "build" / "captions_burned.ass"
    burn_subs = sub_mode in ("burned_in", "both") and ass_path.exists()

    vf_args: list[str] = []
    if burn_subs:
        vf_args = ["-vf", f"ass={ass_path.name}"]

    final_mp4 = project_dir / "output" / "final.mp4"
    final_mp4.parent.mkdir(parents=True, exist_ok=True)

    master_wav: Path | None = None
    if sound_mode != "silent":
        voice_wav = project_dir / "build" / "voice.wav"
        if not voice_wav.exists():
            print(f"ERROR: Sound mode is '{sound_mode}' but {voice_wav} does not exist.", file=sys.stderr)
            return 2
        stems_dir = project_dir / "build" / "stems"
        stems_dir.mkdir(parents=True, exist_ok=True)
        master_wav = stems_dir / "master_audio.wav"
        target_lufs = float(project["audio"].get("target_lufs", -14.0))

        if sound_mode == "narration_only":
            two_pass_loudnorm(ffmpeg, voice_wav, master_wav, target_lufs, video_dur)
        else:
            # Subtle clinical ambient bed synthesized cleanly via sine harmonics, ducked under voice
            bed_wav = stems_dir / "ambient_bed.wav"
            pre_norm_wav = stems_dir / "pre_norm_mix.wav"
            fade_d = min(1.2, max(0.1, video_dur / 3.0))
            fade_out_st = max(0.0, video_dur - fade_d)
            subprocess.run(
                [
                    ffmpeg, "-y", "-v", "error",
                    "-f", "lavfi", "-i", f"sine=frequency=110:duration={video_dur:.3f}",
                    "-f", "lavfi", "-i", f"sine=frequency=164.81:duration={video_dur:.3f}",
                    "-filter_complex",
                    f"[0:a][1:a]amix=inputs=2:duration=shortest:normalize=0,lowpass=f=320,volume=0.015,"
                    f"afade=t=in:d={fade_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}[out]",
                    "-map", "[out]", "-ar", "48000", "-ac", "2", str(bed_wav),
                ],
                check=True,
            )
            subprocess.run(
                [
                    ffmpeg, "-y", "-v", "error",
                    "-i", str(voice_wav), "-i", str(bed_wav),
                    "-filter_complex",
                    "[0:a]aformat=channel_layouts=stereo,asplit=2[v1][v2];"
                    "[1:a][v2]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350[ducked];"
                    "[v1][ducked]amix=inputs=2:duration=first:normalize=0[mix]",
                    "-map", "[mix]", "-ar", "48000", "-ac", "2", str(pre_norm_wav),
                ],
                check=True,
            )
            two_pass_loudnorm(ffmpeg, pre_norm_wav, master_wav, target_lufs, video_dur)
            pre_norm_wav.unlink(missing_ok=True)

    # Single-pass final mux: stream-copy video when no burned subtitles (instant, lossless!),
    # falling back to single-pass CapCut-safe H.264 encode if chunks differ or subtitles are burned in.
    fps = int(project["video"]["fps"])
    audio_inputs = ["-i", str(master_wav)] if master_wav is not None else []
    audio_maps = (
        ["-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-profile:a", "aac_low", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-shortest"]
        if master_wav is not None
        else ["-map", "0:v:0", "-an"]
    )
    if burn_subs:
        vf_args = ["-vf", f"setsar=1,ass={ass_path.name},format=yuv420p"]
    else:
        vf_args = ["-vf", "setsar=1,format=yuv420p"]

    used_copy = False
    if not burn_subs:
        copy_cmd = [
            ffmpeg, "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            *audio_inputs,
            *audio_maps,
            "-c:v", "copy",
            "-movflags", "+faststart",
            str(final_mp4),
        ]
        res = subprocess.run(copy_cmd)
        if res.returncode == 0 and final_mp4.exists():
            used_copy = True

    if not used_copy:
        encode_cmd = [
            ffmpeg, "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            *audio_inputs,
            *vf_args,
            *audio_maps,
            "-c:v", "libx264", "-profile:v", "high", "-preset", "fast", "-pix_fmt", "yuv420p", "-crf", "18",
            "-r", str(fps), "-g", str(max(1, fps)),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-movflags", "+faststart",
            str(final_mp4),
        ]
        subprocess.run(encode_cmd, cwd=str(ass_path.parent) if burn_subs else None, check=True)

    final_dur = probe_media_duration(final_mp4)
    project["stage"] = "mastered"
    if final_dur is not None:
        project["video"]["measured_duration_sec"] = round(final_dur, 3)
    save_project(project_dir, project)
    dur_str = f"{final_dur:.2f}s" if final_dur is not None else "unknown"
    print(f"Mastered final MP4: {final_mp4} (duration={dur_str}, sound={sound_mode}, burned_subs={burn_subs}, video_pass={'copy' if used_copy else 'encode'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
