#!/usr/bin/env python3
"""Audio intake, optional TTS synthesis, and word-level timing extraction (words.json)."""

from __future__ import annotations

import argparse
import base64
import json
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
    detect_phi_warnings,
    escape_ffmpeg_concat_path,
    is_offline_mode,
    load_project,
    probe_media_duration,
    save_json,
    save_project,
    which_any,
)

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


def transcribe_with_whisper(wav_path: Path) -> tuple[str, list[dict[str, Any]]] | None:
    """Use faster-whisper or openai-whisper if installed locally (honors MED_EDU_OFFLINE=1)."""
    offline = is_offline_mode()
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel("base", device="cpu", compute_type="int8", local_files_only=offline)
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
        import whisper  # type: ignore

        model = whisper.load_model("base")
        res = model.transcribe(str(wav_path), word_timestamps=True)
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
            from kokoro import KPipeline  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Offline Kokoro TTS requires 'kokoro', 'soundfile', and 'numpy' packages.") from exc
        pipeline = KPipeline(lang_code="a")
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
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"
        parts = chunk_text_for_tts(text, max_chars=3500)
        wav_parts: list[Path] = []
        try:
            for idx, part_text in enumerate(parts):
                payload = {
                    "contents": [{"parts": [{"text": part_text}]}],
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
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
                    b64 = data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
                except (KeyError, IndexError, TypeError) as exc:
                    raise RuntimeError("Gemini TTS returned no audio payload.") from exc
                raw_pcm = out_wav.with_suffix(f".part{idx}.pcm")
                part_wav = out_wav.with_suffix(f".part{idx}.wav")
                try:
                    raw_pcm.write_bytes(base64.b64decode(b64))
                    subprocess.run(
                        [ffmpeg, "-y", "-v", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(raw_pcm), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(part_wav)],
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

    if project["audio"]["sound_mode"] == "silent" or args.estimate_only:
        if project["audio"]["sound_mode"] == "silent" and (args.audio or args.tts):
            print("Note: project sound_mode is 'silent'; estimating reading timing without audio track.")
        target_dur = float(project["video"]["target_duration_sec"])
        words = estimate_word_timings(script_text, target_dur)
        save_json(words_path, {"source": "estimated", "duration_sec": target_dur, "words": words})
        project["audio"]["words_json"] = "build/words.json"
        project["video"]["measured_duration_sec"] = target_dur
        save_project(project_dir, project)
        print(f"Estimated timing written to {words_path} ({len(words)} words across {target_dur:.2f}s)")
        return 0

    ffmpeg = which_any("ffmpeg", "ffmpeg.exe")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    try:
        if args.audio:
            src = Path(args.audio).resolve()
            if not src.is_file():
                print(f"ERROR: Audio file not found: {src}", file=sys.stderr)
                return 2
            if not ffmpeg:
                print("ERROR: ffmpeg is required to normalize user audio.", file=sys.stderr)
                return 2
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-i", str(src), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
                check=True,
            )
            project["audio"]["tts_provider"] = "user_upload"
            project["intake"]["has_audio"] = True
        elif args.tts:
            if args.tts in {"gemini", "elevenlabs"} and is_offline_mode():
                print(
                    f"ERROR: Cloud TTS provider '{args.tts}' is disabled in offline mode (MED_EDU_OFFLINE=1). "
                    "Use --audio <file>, --tts kokoro, or --estimate-only.",
                    file=sys.stderr,
                )
                return 2
            if not script_text:
                print("ERROR: script.txt is empty; cannot synthesize TTS.", file=sys.stderr)
                return 2
            synthesize_tts(args.tts, script_text, out_wav, voice_id=args.voice)
            project["audio"]["tts_provider"] = args.tts
            project["audio"]["voice_id"] = args.voice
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

    whisper_res = transcribe_with_whisper(out_wav)
    if whisper_res is not None:
        transcript, words = whisper_res
        alignment_mode = "whisper"
        if not script_text and transcript:
            script_path.write_text(transcript + "\n", encoding="utf-8")
            project["intake"]["has_script"] = True
    else:
        words = estimate_word_timings(script_text, measured)
        alignment_mode = "estimated_from_script"

    save_json(words_path, {"source": alignment_mode, "duration_sec": round(measured, 3), "words": words})
    project["audio"]["voice_wav"] = "build/voice.wav"
    project["audio"]["words_json"] = "build/words.json"
    project["video"]["measured_duration_sec"] = round(measured, 3)
    save_project(project_dir, project)

    print(f"Audio ready: {out_wav} (measured duration: {measured:.2f}s, timing: {alignment_mode}, words: {len(words)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
