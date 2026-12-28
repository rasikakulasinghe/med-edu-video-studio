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
import urllib.request
from pathlib import Path
from typing import Any

from common import load_project, probe_media_duration, save_json, save_project, which_any


def estimate_word_timings(text: str, total_duration: float) -> list[dict[str, Any]]:
    """Deterministic syllable-weighted word timing fallback when Whisper is unavailable."""
    tokens = re.findall(r"[A-Za-z0-9'’-]+|[.,;:?!]", text)
    words = [t for t in tokens if re.search(r"[A-Za-z0-9]", t)]
    if not words:
        return []
    weights = []
    for w in words:
        syl = max(1, len(re.findall(r"[aeiouyAEIOUY]+", w)))
        weights.append(0.6 + 0.4 * syl)
    total_w = sum(weights)
    usable = max(0.5, total_duration - 0.3)
    cursor = 0.15
    out: list[dict[str, Any]] = []
    for word, wt in zip(words, weights):
        dur = usable * (wt / total_w)
        out.append({"word": word, "start": round(cursor, 3), "end": round(cursor + dur, 3)})
        cursor += dur
    return out


def transcribe_with_whisper(wav_path: Path) -> tuple[str, list[dict[str, Any]]] | None:
    """Use faster-whisper or openai-whisper if installed locally."""
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(wav_path), word_timestamps=True)
        words: list[dict[str, Any]] = []
        texts: list[str] = []
        for seg in segments:
            texts.append(seg.text.strip())
            for w in getattr(seg, "words", []) or []:
                words.append({"word": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)})
        return " ".join(texts).strip(), words
    except Exception:
        pass
    try:
        import whisper  # type: ignore

        model = whisper.load_model("base")
        res = model.transcribe(str(wav_path), word_timestamps=True)
        words = []
        for seg in res.get("segments", []):
            for w in seg.get("words", []):
                words.append({"word": w["word"].strip(), "start": round(w["start"], 3), "end": round(w["end"], 3)})
        return res.get("text", "").strip(), words
    except Exception:
        return None


def synthesize_tts(provider: str, text: str, out_wav: Path, voice_id: str = "") -> None:
    if provider == "kokoro":
        try:
            import soundfile as sf  # type: ignore
            from kokoro import KPipeline  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Offline Kokoro TTS requires 'kokoro' and 'soundfile' packages.") from exc
        pipeline = KPipeline(lang_code="a")
        voice = voice_id or "am_michael"
        chunks = []
        for _, _, audio in pipeline(text, voice=voice):
            chunks.append(audio)
        import numpy as np  # type: ignore

        sf.write(str(out_wav), np.concatenate(chunks), 24000)
        return

    if provider == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is not set.")
        voice = voice_id or "Charon"
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash-preview-tts:generateContent?key={api_key}"
        )
        payload = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        b64 = data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
        raw_pcm = out_wav.with_suffix(".pcm")
        raw_pcm.write_bytes(base64.b64decode(b64))
        ffmpeg = which_any("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("ffmpeg required to wrap Gemini PCM audio into WAV.")
        subprocess.run(
            [ffmpeg, "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(raw_pcm), "-ar", "48000", str(out_wav)],
            check=True,
        )
        raw_pcm.unlink(missing_ok=True)
        return

    if provider == "elevenlabs":
        api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("ELEVENLABS_API_KEY environment variable is not set.")
        voice = voice_id or "21m00Tcm4TlvDq8ikWAM"
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice}"
        payload = {"text": text, "model_id": "eleven_multilingual_v2"}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            method="POST",
        )
        mp3_tmp = out_wav.with_suffix(".mp3")
        with urllib.request.urlopen(req, timeout=120) as resp:
            mp3_tmp.write_bytes(resp.read())
        ffmpeg = which_any("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("ffmpeg required to convert ElevenLabs MP3 to WAV.")
        subprocess.run([ffmpeg, "-y", "-i", str(mp3_tmp), "-ar", "48000", "-ac", "1", str(out_wav)], check=True)
        mp3_tmp.unlink(missing_ok=True)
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
    project = load_project(project_dir)
    script_path = project_dir / "script.txt"
    script_text = script_path.read_text(encoding="utf-8").strip() if script_path.exists() else ""
    out_wav = project_dir / "build" / "voice.wav"
    words_path = project_dir / "build" / "words.json"

    if project["audio"]["sound_mode"] == "silent" or args.estimate_only:
        target_dur = float(project["video"]["target_duration_sec"])
        words = estimate_word_timings(script_text, target_dur)
        save_json(words_path, {"source": "estimated", "duration_sec": target_dur, "words": words})
        project["audio"]["words_json"] = "build/words.json"
        project["video"]["measured_duration_sec"] = target_dur
        save_project(project_dir, project)
        print(f"Estimated timing written to {words_path} ({len(words)} words across {target_dur:.2f}s)")
        return 0

    ffmpeg = which_any("ffmpeg")
    if args.audio:
        src = Path(args.audio).resolve()
        if not src.exists():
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
        if not script_text:
            print("ERROR: script.txt is empty; cannot synthesize TTS.", file=sys.stderr)
            return 2
        synthesize_tts(args.tts, script_text, out_wav, voice_id=args.voice)
        project["audio"]["tts_provider"] = args.tts
        project["audio"]["voice_id"] = args.voice
    else:
        print("ERROR: Provide --audio <file>, --tts <provider>, or --estimate-only.", file=sys.stderr)
        return 2

    measured = probe_media_duration(out_wav)
    if measured is None:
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
