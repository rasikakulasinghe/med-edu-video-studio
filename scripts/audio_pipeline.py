#!/usr/bin/env python3
"""Audio intake, optional TTS synthesis, and word-level timing extraction (words.json)."""

from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from common import (
    SILENCE_DB,
    VOICE_MODES,
    audio_peak_db,
    detect_phi_warnings,
    escape_ffmpeg_concat_path,
    gate_2_blocked,
    is_offline_mode,
    load_json,
    load_project,
    narration_fingerprint,
    narration_text,
    probe_media_duration,
    save_json,
    save_project,
    which_any,
)

GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
# Quiet before and after each scene's speech, so words are never cut by the scene change.
LEAD_SEC, TAIL_SEC = 0.2, 0.4
# A scene this much longer than its speech is dead air and is shortened.
MAX_SLACK_SEC = 1.5
_SAFE_VOICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# Common clinical/academic abbreviations that must NOT trigger sentence-boundary splits
_ABBREV_RE = re.compile(
    r"\b(?:Dr|Mr|Mrs|Ms|Prof|Fig|Tab|vs|No|Vol|approx|al|e\.g|i\.e|i\.v|i\.m|p\.o|q\.d|b\.i\.d|t\.i\.d)\.$",
    re.IGNORECASE,
)


def estimate_word_timings(text: str, total_duration: float) -> list[dict[str, Any]]:
    """Deterministic syllable-weighted word timing fallback when Whisper is unavailable."""
    raw_words = [tok.strip(".,;:?!()[]\"'") for tok in text.split()]
    words = [w for w in raw_words if any(ch.isalnum() for ch in w)]
    if not words:
        return []
    weights = []
    for w in words:
        syl = max(1, len(re.findall(r"[aeiouyAEIOUY]+", w)))
        weights.append(0.6 + 0.4 * syl)
    total_w = sum(weights)
    pad = min(0.15, max(0.0, total_duration * 0.04))
    usable = max(0.1, total_duration - 2.0 * pad)
    cursor = pad
    out: list[dict[str, Any]] = []
    for word, wt in zip(words, weights):
        dur = usable * (wt / total_w)
        out.append({"word": word, "start": round(cursor, 3), "end": round(cursor + dur, 3)})
        cursor += dur
    return out


def _split_clinical_sentences(text: str) -> list[str]:
    """Split text into sentences while preserving clinical abbreviations (Dr., vs., Fig., e.g.)."""
    sentences: list[str] = []
    for para in text.splitlines():
        para = para.strip()
        if not para:
            continue
        raw_parts = re.split(r"(?<=[.!?])\s+", para)
        merged: list[str] = []
        for part in raw_parts:
            part = part.strip()
            if not part:
                continue
            if merged and _ABBREV_RE.search(merged[-1]):
                merged[-1] = f"{merged[-1]} {part}"
            else:
                merged.append(part)
        sentences.extend(merged)
    return sentences


def chunk_text_for_tts(text: str, max_chars: int = 3500) -> list[str]:
    """Split long medical lecture scripts on safe clinical sentence boundaries for TTS API limits."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    sentences = _split_clinical_sentences(text)
    chunks: list[str] = []
    buf: list[str] = []
    buf_len = 0
    for sent in sentences:
        if buf and buf_len + len(sent) + 1 > max_chars:
            chunks.append(" ".join(buf))
            buf = [sent]
            buf_len = len(sent)
        else:
            buf.append(sent)
            buf_len += len(sent) + (1 if buf_len else 0)
    if buf:
        chunks.append(" ".join(buf))
    return chunks


def concat_wavs(wav_parts: list[Path], out_wav: Path, ffmpeg: str) -> None:
    if len(wav_parts) == 1:
        wav_parts[0].replace(out_wav)
        return
    list_file = out_wav.with_suffix(".parts.txt")
    try:
        list_file.write_text(
            "\n".join(f"file '{escape_ffmpeg_concat_path(p)}'" for p in wav_parts) + "\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0",
                "-i", str(list_file), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav),
            ],
            check=True,
        )
    finally:
        list_file.unlink(missing_ok=True)
        for p in wav_parts:
            p.unlink(missing_ok=True)


@functools.lru_cache(maxsize=1)
def _faster_whisper_model(offline: bool) -> Any:
    from faster_whisper import WhisperModel  # type: ignore

    return WhisperModel("base", device="cpu", compute_type="int8", local_files_only=offline)


@functools.lru_cache(maxsize=1)
def _openai_whisper_model() -> Any:
    import whisper  # type: ignore

    return whisper.load_model("base")


@functools.lru_cache(maxsize=1)
def _kokoro_pipeline() -> Any:
    from kokoro import KPipeline  # type: ignore

    return KPipeline(lang_code="a")


def transcribe_with_whisper(wav_path: Path) -> tuple[str, list[dict[str, Any]]] | None:
    """Use faster-whisper or openai-whisper if installed locally (honors MED_EDU_OFFLINE=1)."""
    offline = is_offline_mode()
    try:
        model = _faster_whisper_model(offline)
        segments, _ = model.transcribe(str(wav_path), word_timestamps=True)
        words: list[dict[str, Any]] = []
        texts: list[str] = []
        for seg in segments:
            texts.append(seg.text.strip())
            for w in getattr(seg, "words", []) or []:
                token = w.word.strip()
                if token:
                    words.append({"word": token, "start": round(w.start, 3), "end": round(w.end, 3)})
        return (" ".join(texts).strip(), words) if words else None
    except ImportError:
        pass
    except Exception as exc:
        print(f"Note: faster-whisper unavailable ({exc}); falling back.", file=sys.stderr)

    if offline:
        # openai-whisper has no local_files_only flag and may attempt network download if uncached
        cache_file = Path.home() / ".cache" / "whisper" / "base.pt"
        if not cache_file.exists():
            return None

    try:
        res = _openai_whisper_model().transcribe(str(wav_path), word_timestamps=True)
        words = []
        for seg in res.get("segments", []):
            for w in seg.get("words", []):
                token = w["word"].strip()
                if token:
                    words.append({"word": token, "start": round(w["start"], 3), "end": round(w["end"], 3)})
        return (res.get("text", "").strip(), words) if words else None
    except ImportError:
        return None
    except Exception as exc:
        print(f"Note: openai-whisper unavailable ({exc}); falling back.", file=sys.stderr)
        return None


def synthesize_tts(provider: str, text: str, out_wav: Path, voice_id: str = "") -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = which_any("ffmpeg", "ffmpeg.exe")

    if provider in {"gemini", "elevenlabs"}:
        phi_hits = detect_phi_warnings(text)
        if phi_hits:
            print(
                f"WARNING (PHI Check): Script contains potential PHI pattern(s) ({', '.join(phi_hits)}) "
                f"before sending to external {provider} TTS API — verify de-identification.",
                file=sys.stderr,
            )

    if provider == "kokoro":
        try:
            import numpy as np  # type: ignore
            import soundfile as sf  # type: ignore
            pipeline = _kokoro_pipeline()  # loaded once: it takes several seconds
        except ImportError as exc:
            raise RuntimeError("Offline Kokoro TTS requires 'kokoro', 'soundfile', and 'numpy' packages.") from exc
        voice = voice_id or "am_michael"
        chunks = [audio for _, _, audio in pipeline(text, voice=voice) if audio is not None and len(audio) > 0]
        if not chunks:
            raise RuntimeError("Kokoro TTS produced no audio samples for the supplied script.")
        raw_24k = out_wav.with_suffix(".24k.wav")
        try:
            sf.write(str(raw_24k), np.concatenate(chunks), 24000)
            if ffmpeg:
                subprocess.run(
                    [ffmpeg, "-y", "-v", "error", "-i", str(raw_24k), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
                    check=True,
                )
            else:
                raw_24k.replace(out_wav)
        finally:
            raw_24k.unlink(missing_ok=True)
        return

    if provider == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is not set.")
        if not ffmpeg:
            raise RuntimeError("ffmpeg required to wrap Gemini PCM audio into WAV.")
        voice = voice_id or "Charon"
        if not _SAFE_VOICE_ID_RE.match(voice):
            raise RuntimeError(f"Invalid Gemini voice ID: '{voice}'")
        model = os.environ.get("GEMINI_TTS_MODEL", GEMINI_TTS_MODEL).strip()
        if not re.fullmatch(r"[a-z0-9.-]{1,80}", model):
            raise RuntimeError(f"Invalid GEMINI_TTS_MODEL: '{model}'")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        parts = chunk_text_for_tts(text, max_chars=3500)
        wav_parts: list[Path] = []
        try:
            for idx, part_text in enumerate(parts):
                payload = {
                    "contents": [{"role": "user", "parts": [{"text": part_text}]}],
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {"voiceConfig": {"voice": voice}},
                    },
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=120) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                try:
                    audio = base64.b64decode(data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
                except (KeyError, IndexError, TypeError) as exc:
                    raise RuntimeError("Gemini TTS returned no audio payload.") from exc
                # Current models return a complete WAV file; older ones returned bare 24 kHz samples.
                is_wav = audio[:4] == b"RIFF"
                raw_pcm = out_wav.with_suffix(f".part{idx}.{'raw.wav' if is_wav else 'pcm'}")
                in_fmt = [] if is_wav else ["-f", "s16le", "-ar", "24000", "-ac", "1"]
                part_wav = out_wav.with_suffix(f".part{idx}.wav")
                try:
                    raw_pcm.write_bytes(audio)
                    subprocess.run(
                        [ffmpeg, "-y", "-v", "error", *in_fmt, "-i", str(raw_pcm), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(part_wav)],
                        check=True,
                    )
                finally:
                    raw_pcm.unlink(missing_ok=True)
                wav_parts.append(part_wav)
            concat_wavs(wav_parts, out_wav, ffmpeg)
        except Exception:
            for p in wav_parts:
                p.unlink(missing_ok=True)
            raise
        return

    if provider == "elevenlabs":
        api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("ELEVENLABS_API_KEY environment variable is not set.")
        if not ffmpeg:
            raise RuntimeError("ffmpeg required to convert ElevenLabs MP3 to WAV.")
        voice = voice_id or "21m00Tcm4TlvDq8ikWAM"
        if not _SAFE_VOICE_ID_RE.match(voice):
            raise RuntimeError(f"Invalid ElevenLabs voice ID: '{voice}' (alphanumeric, '-', '_' only).")
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{urllib.parse.quote(voice, safe='')}"
        parts = chunk_text_for_tts(text, max_chars=4000)
        wav_parts = []
        try:
            for idx, part_text in enumerate(parts):
                payload = {"text": part_text, "model_id": "eleven_multilingual_v2"}
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
                    method="POST",
                )
                mp3_tmp = out_wav.with_suffix(f".part{idx}.mp3")
                part_wav = out_wav.with_suffix(f".part{idx}.wav")
                try:
                    with urllib.request.urlopen(req, timeout=120) as resp:
                        mp3_tmp.write_bytes(resp.read())
                    subprocess.run(
                        [ffmpeg, "-y", "-v", "error", "-i", str(mp3_tmp), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(part_wav)],
                        check=True,
                    )
                finally:
                    mp3_tmp.unlink(missing_ok=True)
                wav_parts.append(part_wav)
            concat_wavs(wav_parts, out_wav, ffmpeg)
        except Exception:
            for p in wav_parts:
                p.unlink(missing_ok=True)
            raise
        return

    raise RuntimeError(f"Unsupported TTS provider: {provider}")


def voice_scenes(
    project: dict[str, Any], scenes: list[dict[str, Any]], project_dir: Path, provider: str, voice_id: str, ffmpeg: str
) -> tuple[list[dict[str, Any]], str]:
    """Speak each scene's narration, fit each scene's length to its speech, and lay the speech on the timeline.

    Speech is kept per scene (build/voice_parts), so an edit to one scene only remakes that scene.
    Returns the word timings and how they were measured.
    """
    parts_dir = project_dir / "build" / "voice_parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    fps = int(project["video"]["fps"])
    speech: dict[int, tuple[Path, float]] = {}
    for i, sc in enumerate(scenes):
        text = narration_text(sc)
        if not text:
            continue
        model = os.environ.get("GEMINI_TTS_MODEL", GEMINI_TTS_MODEL) if provider == "gemini" else ""
        key = hashlib.sha256("\0".join([provider, model, voice_id, text]).encode("utf-8")).hexdigest()[:20]
        part = parts_dir / f"{key}.wav"
        if not part.exists():
            tmp = parts_dir / f"{key}.new.wav"
            synthesize_tts(provider, text, tmp, voice_id=voice_id)
            peak = audio_peak_db(tmp)
            if peak is None or peak < SILENCE_DB:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(f"{provider} returned silence for scene {sc['scene_id']}.")
            tmp.replace(part)
            print(f"  [VOICE] {sc['scene_id']}: made")
        else:
            print(f"  [VOICE] {sc['scene_id']}: unchanged, reused")
        length = probe_media_duration(part)
        if not length:
            raise RuntimeError(f"the speech for scene {sc['scene_id']} cannot be read.")
        if len(text.split()) / length > 5.0:
            print(f"WARNING: scene {sc['scene_id']} has {len(text.split())} words in {length:.1f} s of speech; listen for missing words.", file=sys.stderr)
        speech[i] = (part, length)

    cursor = 0.0
    words: list[dict[str, Any]] = []
    source = "estimated_from_script"
    inputs: list[str] = []
    chains: list[str] = []
    for i, sc in enumerate(scenes):
        dur = float(sc["duration_sec"])
        if i in speech:
            part, length = speech[i]
            need = LEAD_SEC + length + TAIL_SEC
            if dur < need or dur > need + MAX_SLACK_SEC:
                dur = need
            sc["voice_sec"] = [LEAD_SEC, round(LEAD_SEC + length, 3)]
        else:
            sc.pop("voice_sec", None)
        frames = max(1, math.ceil(dur * fps - 1e-6))
        dur = round(frames / fps, 4)
        if abs(dur - float(sc["duration_sec"])) > 0.02:
            print(f"  [TIMING] {sc['scene_id']}: {float(sc['duration_sec']):g} s -> {dur:.2f} s to fit the voice")
            sc["duration_sec"] = dur
        dur = float(sc["duration_sec"])
        sc["start_sec"] = round(cursor, 3)
        if i in speech:
            # The words of an unchanged part were already timed; listening again takes longer than making the speech.
            known = part.with_suffix(".json")
            timed = load_json(known) if known.exists() else None
            if timed is None:
                heard = transcribe_with_whisper(part)
                if heard is not None:
                    timed = heard[1]
                    save_json(known, timed)
            if timed is not None:
                source = "whisper"
            else:
                timed = estimate_word_timings(narration_text(sc), length)
            offset = cursor + LEAD_SEC
            words += [{**t, "start": round(t["start"] + offset, 3), "end": round(t["end"] + offset, 3)} for t in timed]
            inputs += ["-i", str(part)]
            ms = int(round(LEAD_SEC * 1000))
            chains.append(f"aresample=48000,adelay={ms}:all=1,apad,atrim=0:{dur:.4f},asetpts=N/SR/TB[c{i}]")
        else:
            inputs += ["-f", "lavfi", "-t", f"{dur:.4f}", "-i", "anullsrc=r=48000:cl=mono"]
            chains.append(f"atrim=0:{dur:.4f},asetpts=N/SR/TB[c{i}]")
        chains[-1] = f"[{i}:a]{chains[-1]}"
        cursor += dur
    graph = ";".join(chains) + ";" + "".join(f"[c{i}]" for i in range(len(scenes))) + f"concat=n={len(scenes)}:v=0:a=1[o]"
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[o]", "-ar", "48000", "-ac", "1",
         "-c:a", "pcm_s16le", str(project_dir / "build" / "voice.wav")],
        check=True,
    )
    return words, source


def write_sentence_times(path: Path, text: str, words: list[dict[str, Any]]) -> int:
    """One line for each sentence with its start and end: short enough to read, unlike words.json. Returns the number of lines."""
    sentences = _split_clinical_sentences(text)
    counts = [len(s.split()) for s in sentences]
    rows, done = [], 0
    for sentence, n in zip(sentences, counts):
        first = min(len(words) - 1, round(done / sum(counts) * len(words)))
        done += n
        last = max(first, round(done / sum(counts) * len(words)) - 1)
        rows.append(f"{words[first]['start']:7.2f} - {words[last]['end']:7.2f}  {sentence}")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return len(rows)


def _word_overlap(a: str, b: str) -> float:
    """Share of the words of a that also appear in b."""
    norm = lambda t: [w for w in re.findall(r"\w+", t.lower()) if len(w) > 2]
    want, have = norm(a), set(norm(b))
    return sum(1 for w in want if w in have) / len(want) if want else 1.0


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest user voiceover, generate TTS, or estimate silent/draft timing.")
    parser.add_argument("project_dir")
    parser.add_argument("--audio", default="", help="Path to user-supplied audio file (mp3/wav/m4a).")
    parser.add_argument("--tts", default="", choices=["", "kokoro", "gemini", "elevenlabs"])
    parser.add_argument("--voice", default="", help="Optional voice ID for TTS.")
    parser.add_argument("--estimate-only", action="store_true", help="Estimate words.json from script.txt without audio.")
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    script_path = project_dir / "script.txt"
    script_text = script_path.read_text(encoding="utf-8").strip() if script_path.exists() else ""
    out_wav = project_dir / "build" / "voice.wav"
    words_path = project_dir / "build" / "words.json"
    sb_path = project_dir / "storyboard.json"
    try:
        sb = load_json(sb_path) if sb_path.exists() else {}
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    scenes: list[dict[str, Any]] = sb.get("scenes", [])
    spoken = "\n".join(t for t in (narration_text(s) for s in scenes if isinstance(s, dict)) if t)

    if (args.audio or args.tts) and not args.estimate_only and project["audio"]["sound_mode"] not in VOICE_MODES:
        # A voice was asked for by name, so it is never dropped without a word.
        new_mode = "narration_sfx_music" if project["audio"]["sound_mode"] == "music_only" else "narration_only"
        print(f"Note: the project was '{project['audio']['sound_mode']}'; its sound is now '{new_mode}', because a voice was given.")
        project["audio"].update(sound_mode=new_mode, target_lufs=-14.0)
    has_voice = project["audio"]["sound_mode"] in VOICE_MODES
    if not has_voice or args.estimate_only:
        target_dur = float(project["video"]["target_duration_sec"])
        words = estimate_word_timings(spoken or script_text, target_dur)
        save_json(words_path, {"source": "estimated", "duration_sec": target_dur, "words": words})
        project["audio"]["words_json"] = "build/words.json"
        project["video"]["measured_duration_sec"] = target_dur
        save_project(project_dir, project)
        print(f"Estimated timing written to {words_path} ({len(words)} words across {target_dur:.2f}s)")
        return 0

    ffmpeg = which_any("ffmpeg", "ffmpeg.exe")
    if not ffmpeg:
        print("ERROR: ffmpeg is required to prepare audio.", file=sys.stderr)
        return 2
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    try:
        if args.audio:
            src = Path(args.audio).resolve()
            if not src.is_file():
                print(f"ERROR: Audio file not found: {src}", file=sys.stderr)
                return 2
            tmp_wav = out_wav.with_suffix(".new.wav")
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-i", str(src), "-vn", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(tmp_wav)],
                check=True,
            )
            peak = audio_peak_db(tmp_wav)
            if peak is None or peak < SILENCE_DB:
                tmp_wav.unlink(missing_ok=True)
                print(f"ERROR: {src.name} is silent (loudest point {peak} dB). Check the recording.", file=sys.stderr)
                return 2
            tmp_wav.replace(out_wav)
            project["audio"].update(tts_provider="user_upload", voice_for=None)
            project["intake"]["has_audio"] = True
            for sc in scenes:
                sc.pop("voice_sec", None)
            transcript = ""
            whisper_res = transcribe_with_whisper(out_wav)
            measured = probe_media_duration(out_wav) or 0.0
            if whisper_res is not None:
                transcript, words = whisper_res
                source = "whisper"
                if not script_text and transcript:
                    script_path.write_text(transcript + "\n", encoding="utf-8")
                    project["intake"]["has_script"] = True
                if spoken and _word_overlap(spoken, transcript) < 0.6:
                    print("WARNING: the recording and the storyboard narration say different things; subtitles follow the storyboard.", file=sys.stderr)
            else:
                words, source = estimate_word_timings(script_text or spoken, measured), "estimated_from_script"
        elif args.tts:
            if args.tts in {"gemini", "elevenlabs"} and is_offline_mode():
                print(
                    f"ERROR: Cloud TTS provider '{args.tts}' is disabled in offline mode (MED_EDU_OFFLINE=1). "
                    "Use --audio <file>, --tts kokoro, or --estimate-only.",
                    file=sys.stderr,
                )
                return 2
            if not spoken:
                print(
                    "ERROR: no scene in storyboard.json has narration. The voice is made from the narration of each scene, "
                    "so that it always says what the subtitles show.",
                    file=sys.stderr,
                )
                return 2
            if gate_2_blocked(project, scenes, project_dir):
                return 3
            words, source = voice_scenes(project, scenes, project_dir, args.tts, args.voice, ffmpeg)
            project["audio"].update(tts_provider=args.tts, voice_id=args.voice, voice_for=narration_fingerprint(scenes))
        else:
            print("ERROR: Provide --audio <file>, --tts <provider>, or --estimate-only.", file=sys.stderr)
            return 2
    except (RuntimeError, urllib.error.URLError, TimeoutError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: Audio preparation failed: {exc}", file=sys.stderr)
        return 2

    measured = probe_media_duration(out_wav)
    if measured is None or measured <= 0:
        print("ERROR: Could not measure duration of build/voice.wav.", file=sys.stderr)
        return 1
    save_json(words_path, {"source": source, "duration_sec": round(measured, 3), "words": words})
    project["audio"]["voice_wav"] = "build/voice.wav"
    project["audio"]["words_json"] = "build/words.json"
    project["video"]["measured_duration_sec"] = round(measured, 3)
    if scenes:
        save_json(sb_path, sb)
        project["scenes"] = scenes
    save_project(project_dir, project)
    if args.audio and scenes:
        total = sum(float(s.get("duration_sec") or 0) for s in scenes)
        if measured > total + 0.25:
            print(f"WARNING: the recording lasts {measured:.2f} s but the scenes last {total:.2f} s; lengthen the scenes before mastering.", file=sys.stderr)
    said = (script_text or spoken or transcript) if args.audio else ""
    if said and words:
        times = project_dir / "build" / "voice_timing.txt"
        n = write_sentence_times(times, said, words)
        exact = "" if source == "whisper" else " (estimated from the text; install faster-whisper for measured times)"
        print(f"Sentence times: {times} ({n} lines){exact}. Fit the scenes to them.")
    elif args.audio and not words:
        print("Note: no speech recognition and no script, so the words are unknown. Ask the user for the text, or install faster-whisper.")
    print(f"Audio ready: {out_wav} (measured duration: {measured:.2f}s, timing: {source}, words: {len(words)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
