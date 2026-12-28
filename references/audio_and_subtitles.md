# Audio, Sound Design & Medical Subtitles Playbook

## 1. Sound Mode Matrix

| Mode (`audio.sound_mode`) | Behavior | When to Use |
| :--- | :--- | :--- |
| `silent` | Zero audio tracks (`-an`). Scene durations follow postgraduate reading pace (`160–200 WPM` for on-screen text + `1.5–2.5 s` visual absorption buffer per diagram/callout). | Silent kiosk displays, muted mobile LMS embeds, lecturer live voiceover backing. |
| `narration_only` | Master voice track normalized cleanly to `-14 LUFS`, `TP -1.5 dB`, no music or SFX. | Formal grand rounds, academic CME lectures, board-review modules. |
| `narration_sfx_music` | Voice-first mix with restrained low-passed ambient clinical bed ducked aggressively (`sidechaincompress`) under narration and mastered to `-14 LUFS`. | YouTube medical explainers, Reels/Shorts, institutional outreach. |

## 2. Narration Acquisition & Timing Rules

1. **Pictures always follow the real voice:** Never time-stretch, speed-ramp, or pitch-shift a clinician's uploaded recording unless explicitly requested.
2. **Audio-first intake:** Run `python3 <skill>/scripts/audio_pipeline.py <P> --audio <file>`. The script normalizes to 48 kHz mono `build/voice.wav`, measures exact duration via `ffprobe`, and creates `build/words.json`.
3. **TTS fallback (when script is given without audio):**
   - `kokoro` — free offline local neural narrator (no API key).
   - `gemini` — requires `GEMINI_API_KEY` env var (default voice: `Charon`).
   - `elevenlabs` — requires `ELEVENLABS_API_KEY` env var.
   - Write TTS-ready scripts: spell out tricky abbreviations if mispronounced, avoid raw em-dashes, and double-check drug/anatomical pronunciation.

## 3. Glossary-Locked Subtitles

- Supported modes (`subtitles.mode`): `off`, `burned_in`, `soft_srt_vtt`, `both`.
- Always run `clinical_glossary.py build <P>` first so `subtitle_engine.py` preserves exact postgraduate spelling (e.g., *pheochromocytoma*, *HFrEF*, *substantia nigra*, *dapagliflozin*).
- **Line limits:** max `42 chars/line` (`16:9`) or `28 chars/line` (`9:16`), max `2 lines` per cue.
- **Safe zones:** keep burned-in captions above bottom `68 px` (`16:9`) or `280 px` (`9:16`) so platform/LMS controls never cover text.
