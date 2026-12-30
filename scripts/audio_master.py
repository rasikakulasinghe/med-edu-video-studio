#!/usr/bin/env python3
"""Concatenate scene chunks, apply sound mode (silent / dry / -14 LUFS mix with music & SFX), and burn subtitles."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from common import (
    FONTS_DIR,
    VOICE_MODES,
    delivery_fingerprint,
    escape_ffmpeg_concat_path,
    escape_ffmpeg_filter_path,
    gate_2_blocked,
    load_json,
    load_project,
    probe_media_duration,
    resolve_safe_subpath,
    save_project,
    scene_content_hash,
    subtitle_fingerprint,
    voice_problem,
    which_any,
)

# Speech may run past the last picture by this much (a breath or room tone) before it counts as cut off.
MAX_VOICE_OVERRUN_SEC = 0.25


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
            if in_i <= -70.0:
                raise RuntimeError(f"{in_wav.name} is silent; check the recording or the music file.")
            if -70.0 < in_i < 0.0:
                af = (
                    f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9:linear=true:"
                    f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
                    f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
                    f"offset={stats['target_offset']}"
                )
        except (ValueError, KeyError, json.JSONDecodeError):
            pass

    af_full = f"{af},apad=whole_dur={target_dur:.3f},atrim=0:{target_dur:.3f}"
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", str(in_wav), "-af", af_full, "-ar", "48000", "-ac", "2", str(out_wav)],
        check=True,
    )


def _build_clinical_sfx_bed(
    ffmpeg: str,
    scenes: list[dict[str, Any]],
    video_dur: float,
    out_wav: Path,
) -> Path | None:
    """Synthesize subtle soft clinical highlight tones at scene transitions (scenes 2+)."""
    cues = [float(sc.get("start_sec", 0.0)) for sc in scenes[1:] if 0.05 < float(sc.get("start_sec", 0.0)) < video_dur - 0.1]
    if not cues:
        return None
    # Limit to 24 transition cues to keep filtergraph compact on very long lectures
    cues = cues[:24]
    inputs: list[str] = []
    chains: list[str] = []
    labels: list[str] = []
    for idx, t_sec in enumerate(cues):
        delay_ms = int(round(t_sec * 1000))
        inputs.extend(["-f", "lavfi", "-i", "sine=frequency=587.33:duration=0.14"])
        lbl = f"[s{idx}]"
        chains.append(
            f"[{idx}:a]afade=t=in:d=0.015,afade=t=out:st=0.04:d=0.10,lowpass=f=1800,volume=0.045,"
            f"adelay={delay_ms}|{delay_ms},apad=whole_dur={video_dur:.3f},atrim=0:{video_dur:.3f}{lbl}"
        )
        labels.append(lbl)
    mix_filter = ";".join(chains) + f";{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0[out]"
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", *inputs, "-filter_complex", mix_filter, "-map", "[out]", "-ar", "48000", "-ac", "2", str(out_wav)],
        check=True,
    )
    return out_wav


def _own_file(project_dir: Path, rel: str | None, what: str) -> Path | None:
    """The person's own music or effect file. Leaving it out silently would deliver something they did not ask for."""
    try:
        path = resolve_safe_subpath(project_dir, rel) if rel else None
    except ValueError:
        path = None
    if path is None or not path.is_file():
        print(f"ERROR: the custom {what} file is missing ({rel or 'none set'}).", file=sys.stderr)
        return None
    return path


def stream_signature(path: Path) -> str:
    """Everything that must be equal for two videos to be joined without encoding them again."""
    ffprobe = which_any("ffprobe", "ffprobe.exe")
    if not ffprobe:
        return str(path)
    res = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_data_hash", "md5", "-show_entries",
         "stream=codec_name,profile,level,width,height,pix_fmt,time_base,r_frame_rate,color_range,color_space,extradata_hash", "-of", "csv", str(path)],
        capture_output=True, text=True,
    )
    return res.stdout.strip() or str(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Master final MP4 with audio mix and subtitles.")
    parser.add_argument("project_dir")
    args = parser.parse_args()

    ffmpeg = which_any("ffmpeg", "ffmpeg.exe")
    if not ffmpeg:
        print("ERROR: ffmpeg is required for mastering.", file=sys.stderr)
        return 2

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    sb_path = project_dir / "storyboard.json"
    scenes = load_json(sb_path).get("scenes", []) if sb_path.exists() else project.get("scenes", [])
    if not scenes:
        print("ERROR: No scenes found.", file=sys.stderr)
        return 2

    if gate_2_blocked(project, scenes, project_dir):
        return 3

    chunks: list[Path] = []
    for sc in scenes:
        chunk = project_dir / "build" / "chunks" / f"{sc['scene_id']}.mp4"
        if not chunk.exists():
            print(f"ERROR: Missing rendered chunk {chunk}. Run render_orchestrator.py first.", file=sys.stderr)
            return 2
        if sc.get("rendered_hash") != scene_content_hash(sc, project, project_dir):
            print(f"ERROR: {sc['scene_id']} changed after it was rendered. Run render_orchestrator.py again.", file=sys.stderr)
            return 2
        chunks.append(chunk)

    concat_list = project_dir / "build" / "concat_list.txt"
    concat_list.parent.mkdir(parents=True, exist_ok=True)
    concat_list.write_text(
        "\n".join(f"file '{escape_ffmpeg_concat_path(c)}'" for c in chunks) + "\n",
        encoding="utf-8",
    )

    chunk_durs = [probe_media_duration(c) for c in chunks]
    if all(d is not None for d in chunk_durs):
        video_dur = sum(float(d) for d in chunk_durs if d is not None)
    else:
        video_dur = sum(float(sc["duration_sec"]) for sc in scenes)

    audio_cfg = project.get("audio", {})
    sound_mode = audio_cfg["sound_mode"]
    bg_music = audio_cfg.get("background_music", "ambient_bed" if sound_mode == "narration_sfx_music" else "none")
    event_sfx = audio_cfg.get("event_sfx", "none")
    # Preserve backwards compatibility: if legacy project sets narration_sfx_music with default bg_music=="none" and no explicit SFX, check if delivery_format != capcut_clip
    if sound_mode == "narration_sfx_music" and "background_music" not in audio_cfg:
        bg_music = "ambient_bed"

    sub_mode = project["subtitles"]["mode"]
    ass_path = project_dir / "build" / "captions_burned.ass"
    burn_subs = sub_mode in ("burned_in", "both")
    if sub_mode != "off" and project["subtitles"].get("built_for") != subtitle_fingerprint(project, scenes):
        print("ERROR: the subtitles are missing or older than the storyboard. Run subtitle_engine.py first.", file=sys.stderr)
        return 2
    if burn_subs and not ass_path.exists():
        print(f"ERROR: burned-in subtitles were requested but {ass_path} is missing. Run subtitle_engine.py first.", file=sys.stderr)
        return 2

    final_mp4 = project_dir / "output" / "final.mp4"
    final_mp4.parent.mkdir(parents=True, exist_ok=True)

    master_wav: Path | None = None
    if sound_mode != "silent":
        has_voice = sound_mode in VOICE_MODES
        voice_wav = project_dir / "build" / "voice.wav"
        problem = voice_problem(project, scenes, project_dir)
        if problem:
            print(f"ERROR: {problem}.", file=sys.stderr)
            return 2
        voice_dur = probe_media_duration(voice_wav) if has_voice else None
        if voice_dur is not None and voice_dur > video_dur + MAX_VOICE_OVERRUN_SEC:
            print(
                f"ERROR: the voice lasts {voice_dur:.2f} s but the pictures last {video_dur:.2f} s, so the last "
                f"{voice_dur - video_dur:.2f} s of speech would be cut off. Lengthen the scenes in storyboard.json and render again "
                "(changing only a scene's length keeps the approval).",
                file=sys.stderr,
            )
            return 2

        stems_dir = project_dir / "build" / "stems"
        stems_dir.mkdir(parents=True, exist_ok=True)
        master_wav = stems_dir / "master_audio.wav"
        target_lufs = float(audio_cfg.get("target_lufs", -14.0))

        # Build optional background music stem (custom track or subtle synthesized clinical ambient bed)
        music_bed_wav: Path | None = None
        if bg_music in {"ambient_bed", "custom"}:
            if bg_music == "custom":
                src_music = _own_file(project_dir, audio_cfg.get("custom_music_path"), "music")
                if src_music is None:
                    return 2
                if src_music:
                    music_bed_wav = stems_dir / "custom_music_bed.wav"
                    fade_d = min(1.2, max(0.1, video_dur / 3.0))
                    fade_out_st = max(0.0, video_dur - fade_d)
                    subprocess.run(
                        [
                            ffmpeg, "-y", "-v", "error",
                            "-stream_loop", "-1", "-i", str(src_music),
                            "-t", f"{video_dur:.3f}",
                            "-af", f"volume=0.14,afade=t=in:d={fade_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}",
                            "-ar", "48000", "-ac", "2", str(music_bed_wav),
                        ],
                        check=True,
                    )
            elif bg_music == "ambient_bed":
                music_bed_wav = stems_dir / "ambient_bed.wav"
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
                        "-map", "[out]", "-ar", "48000", "-ac", "2", str(music_bed_wav),
                    ],
                    check=True,
                )

        # Build optional SFX stem (subtle clinical transition cues or user custom SFX track)
        sfx_bed_wav: Path | None = None
        if event_sfx == "subtle_clinical":
            sfx_bed_wav = _build_clinical_sfx_bed(ffmpeg, scenes, video_dur, stems_dir / "clinical_sfx.wav")
        elif event_sfx == "custom":
            src_sfx = _own_file(project_dir, audio_cfg.get("custom_sfx_path"), "sound effect")
            if src_sfx is None:
                return 2
            if src_sfx:
                sfx_bed_wav = stems_dir / "custom_sfx.wav"
                subprocess.run(
                    [
                        ffmpeg, "-y", "-v", "error", "-i", str(src_sfx),
                        "-af", f"volume=0.25,apad=whole_dur={video_dur:.3f},atrim=0:{video_dur:.3f}",
                        "-ar", "48000", "-ac", "2", str(sfx_bed_wav),
                    ],
                    check=True,
                )

        if not has_voice:
            beds = [w for w in (music_bed_wav, sfx_bed_wav) if w is not None]
            if not beds:
                print("ERROR: sound mode is 'music_only' but there is nothing to play: no music is set, and soft cues need a second scene.", file=sys.stderr)
                return 2
            pre = stems_dir / "pre_norm_mix.wav"
            mix = f"amix=inputs={len(beds)}:duration=longest:normalize=0," if len(beds) > 1 else ""
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", *[a for b in beds for a in ("-i", str(b))], "-filter_complex",
                 f"{''.join(f'[{i}:a]' for i in range(len(beds)))}{mix}apad=whole_dur={video_dur:.3f},atrim=0:{video_dur:.3f}[o]",
                 "-map", "[o]", "-ar", "48000", "-ac", "2", str(pre)],
                check=True,
            )
            if music_bed_wav is not None:
                two_pass_loudnorm(ffmpeg, pre, master_wav, target_lufs, video_dur)
                pre.unlink(missing_ok=True)
            else:
                pre.replace(master_wav)  # a few soft cues must stay soft, not be raised to full loudness
        elif music_bed_wav is None and sfx_bed_wav is None:
            two_pass_loudnorm(ffmpeg, voice_wav, master_wav, target_lufs, video_dur)
        else:
            pre_norm_wav = stems_dir / "pre_norm_mix.wav"
            inputs = ["-i", str(voice_wav)]
            fc_parts: list[str] = []
            pad = f"apad=whole_dur={video_dur:.3f}"  # music carries on after the last word
            mix_labels: list[str] = []
            if music_bed_wav is not None:
                m_idx = len(inputs) // 2
                inputs.extend(["-i", str(music_bed_wav)])
                fc_parts.append(f"[0:a]aformat=channel_layouts=stereo,{pad},asplit=2[v1][v2]")
                fc_parts.append(f"[{m_idx}:a][v2]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350[ducked]")
                mix_labels.extend(["[v1]", "[ducked]"])
            else:
                fc_parts.append(f"[0:a]aformat=channel_layouts=stereo,{pad}[v1]")
                mix_labels.append("[v1]")
            if sfx_bed_wav is not None:
                s_idx = len(inputs) // 2
                inputs.extend(["-i", str(sfx_bed_wav)])
                mix_labels.append(f"[{s_idx}:a]")
            fc_parts.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[mix]")
            subprocess.run(
                [
                    ffmpeg, "-y", "-v", "error", *inputs,
                    "-filter_complex", ";".join(fc_parts),
                    "-map", "[mix]", "-ar", "48000", "-ac", "2", str(pre_norm_wav),
                ],
                check=True,
            )
            two_pass_loudnorm(ffmpeg, pre_norm_wav, master_wav, target_lufs, video_dur)
            pre_norm_wav.unlink(missing_ok=True)

    # The video is copied without loss when nothing is burned in and all scenes were encoded alike.
    # Scenes from different encoders (a text card beside a Remotion scene) have different clocks and headers:
    # copying them would give wrong timing, so they are joined as pictures and encoded once.
    fps = int(project["video"]["fps"])
    audio_out = ["-c:a", "aac", "-profile:a", "aac_low", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-shortest"]
    used_copy = False
    if not burn_subs and len({stream_signature(c) for c in chunks}) == 1:
        audio_args = ["-i", str(master_wav), "-map", "0:v:0", "-map", "1:a:0", *audio_out] if master_wav is not None else ["-map", "0:v:0", "-an"]
        res = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list), *audio_args,
             "-c:v", "copy", "-movflags", "+faststart", str(final_mp4)]
        )
        joined = probe_media_duration(final_mp4) if res.returncode == 0 and final_mp4.exists() else None
        used_copy = joined is not None and abs(joined - video_dur) < 0.25

    if not used_copy:
        n = len(chunks)
        graph = "".join(f"[{k}:v:0]setpts=PTS-STARTPTS,setsar=1[p{k}];" for k in range(n))
        graph += "".join(f"[p{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0"
        if burn_subs:
            graph += f",ass={ass_path.name}:fontsdir={escape_ffmpeg_filter_path(FONTS_DIR)}"
        graph += ",format=yuv420p[v]"
        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error", *[a for c in chunks for a in ("-i", str(c))],
                *(["-i", str(master_wav)] if master_wav is not None else []),
                "-filter_complex", graph, "-map", "[v]", *(["-map", f"{n}:a:0", *audio_out] if master_wav is not None else ["-an"]),
                "-c:v", "libx264", "-profile:v", "high", "-preset", "fast", "-pix_fmt", "yuv420p", "-crf", "18",
                "-r", str(fps), "-g", str(max(1, fps)),
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-movflags", "+faststart",
                str(final_mp4),
            ],
            cwd=str(ass_path.parent) if burn_subs else None, check=True,
        )

    final_dur = probe_media_duration(final_mp4)
    project["stage"] = "mastered"
    project["mastered_for"] = delivery_fingerprint(project, scenes, project_dir)
    if final_dur is not None:
        project["video"]["measured_duration_sec"] = round(final_dur, 3)
    save_project(project_dir, project)
    dur_str = f"{final_dur:.2f}s" if final_dur is not None else "unknown"
    print(f"Mastered final MP4: {final_mp4} (duration={dur_str}, sound={sound_mode}, music={bg_music}, sfx={event_sfx}, burned_subs={burn_subs}, video_pass={'copy' if used_copy else 'encode'})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
