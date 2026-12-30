# Audio, Sound Design & Medical Subtitles Playbook

## 1. Sound Mode Matrix

| Mode (`audio.sound_mode`) | Behavior | When to Use |
| :--- | :--- | :--- |
| `silent` | Zero audio tracks (`-an`). Scene durations follow postgraduate reading pace (`160–200 WPM` for on-screen text + `1.5–2.5 s` visual absorption buffer per diagram/callout). | Silent kiosk displays, muted mobile LMS embeds, lecturer live voiceover backing. |
| `narration_only` | Master voice track normalized cleanly to `-14 LUFS`, `TP -1.5 dB`, no music or SFX. | Formal grand rounds, academic CME lectures, board-review modules. |
| `narration_sfx_music` | Voice-first mix with restrained low-passed ambient clinical bed ducked aggressively (`sidechaincompress`) under narration and mastered to `-14 LUFS`. | YouTube medical explainers, Reels/Shorts, institutional outreach. |

## 2. Narration Acquisition & Timing Rules

1. **Pictures always follow the real voice:** Never time-stretch, speed-ramp, or pitch-shift a clinician's uploaded recording unless explicitly requested.
2. **Audio-first intake (when user uploads audio):** Run `python3 <skill>/scripts/audio_pipeline.py <P> --audio <file>` right after workspace init. The script normalizes to 48 kHz mono `build/voice.wav`, measures exact duration via `ffprobe`, and creates `build/words.json`.
3. **Defer TTS until after Gate 2 approval (when generating AI voiceover):**
   - During Stage 3 (Gate 2 storyboard review), run `audio_pipeline.py <P> --estimate-only` so the clinician can edit medical wording, dosages, and scene pacing **without wasting TTS credits or regenerating audio**.
   - Once Gate 2 is approved (`storyboard_build.py <P> --approve`), synthesize the approved `script.txt` via `--tts kokoro|gemini|elevenlabs` and adjust scene durations proportionally to measured `voice.wav` if total duration differs by `> 1.5 s`.
   - Supported TTS providers:
     - `kokoro` — free offline local neural narrator (no API key; works with `--offline`).
     - `gemini` — requires `GEMINI_API_KEY` env var (default voice: `Charon`; blocked under `MED_EDU_OFFLINE=1`).
     - `elevenlabs` — requires `ELEVENLABS_API_KEY` env var (blocked under `MED_EDU_OFFLINE=1`).
   - Write TTS-ready scripts: spell out tricky abbreviations if mispronounced, avoid raw em-dashes, and double-check drug/anatomical pronunciation.

## 3. Glossary-Locked Subtitles

- Supported modes (`subtitles.mode`): `off`, `burned_in`, `soft_srt_vtt`, `both`.
- Always run `clinical_glossary.py build <P>` first so `subtitle_engine.py` preserves exact postgraduate spelling (e.g., *pheochromocytoma*, *HFrEF*, *substantia nigra*, *dapagliflozin*).
- **Line limits:** max `42 chars/line` (`16:9`) or `28 chars/line` (`9:16`), max `2 lines` per cue.
- **Safe zones:** keep burned-in captions above bottom `68 px` (`16:9`) or `280 px` (`9:16`) so platform/LMS controls never cover text.
