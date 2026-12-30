# Audio, Sound Design & Medical Subtitles Playbook

## 1. Sound, Music & SFX Matrix

| Setting | Options | Behavior & When to Use |
| :--- | :--- | :--- |
| `audio.sound_mode` | `silent` · `narration_only` · `narration_sfx_music` | `silent`: zero audio tracks (`-an`; CapCut voiceover or kiosk, `<= 190 WPM` reading pace). `narration_only`: dry voice normalized via 2-pass `loudnorm` to `-14 LUFS`, `TP -1.5 dB` (`48 kHz` stereo AAC-LC). `narration_sfx_music`: voice-first `-14 LUFS` mix with ducked music/SFX. |
| `audio.background_music` | `none` · `ambient_bed` · `custom` (`--music-file`) | `none` (default for CapCut scoring across clips); `ambient_bed` (low-passed harmonic clinical pad) or `custom` track sidechain-ducked under narration (`sidechaincompress`). |
| `audio.event_sfx` | `none` · `visual_only` · `subtle_clinical` · `custom` (`--sfx-file`) | `visual_only` (default for CapCut SFX); `subtle_clinical` (soft low-passed transition cues on scenes 2+, up to 24 cues) or `custom` user SFX stem. |

## 2. Narration Acquisition, PHI Safety & Timing Rules

1. **Pictures always follow the real voice:** Never time-stretch, speed-ramp, or pitch-shift a clinician's uploaded recording unless explicitly requested. If `build/voice.wav` exceeds total scene duration by `> 0.5 s`, `audio_master.py` emits a truncation warning — extend scene durations to avoid clipping speech.
2. **Audio-first intake (when user uploads audio):** Run `python3 <skill>/scripts/audio_pipeline.py <P> --audio <file>` right after workspace init. Normalizes to `48 kHz` mono `build/voice.wav` (also handed over as a clean CapCut stem), measures exact duration via `ffprobe`, and creates `build/words.json` (Whisper honors `MED_EDU_OFFLINE=1` with `local_files_only=True`).
3. **Defer TTS until after Gate 2 approval (when generating AI voiceover):**
   - During Stage 3 (Gate 2 storyboard review), run `audio_pipeline.py <P> --estimate-only` so clinical wording, dosages, and scene pacing edits **never waste TTS credits**.
   - Once Gate 2 is approved (`storyboard_build.py <P> --approve`), confirm clinical text is **PHI-de-identified** before calling cloud TTS, synthesize via `--tts kokoro|gemini|elevenlabs` (abbreviation-safe sentence chunking for `Dr.`, `vs.`, `Fig.`), and adjust scene durations proportionally if drift `> 1.5 s`:
     - `kokoro` — free offline local neural narrator (no API key; works with `--offline`).
     - `gemini` — requires `GEMINI_API_KEY` env var (default voice: `Charon`; blocked under `MED_EDU_OFFLINE=1`).
     - `elevenlabs` — requires `ELEVENLABS_API_KEY` env var (validated `voice_id`; blocked under `MED_EDU_OFFLINE=1`).

## 3. Glossary-Locked Subtitles (CapCut `.srt` / `.vtt` & Scaled Burned-In `.ass`)

- Supported modes (`subtitles.mode`): `off`, `burned_in`, `soft_srt_vtt`, `both` (`output/subtitles.srt` imports directly onto CapCut's caption track).
- Always run `clinical_glossary.py build <P>` first so `subtitle_engine.py` locks single terms, multi-word clinical phrases (`Terminologia Anatomica`, `PAS stain`), and 2+ letter acronyms (`MI`, `AF`, `CT`, `HFrEF`, `STEMI`, `CYP3A4`) while protecting clinical antonyms (`hypo-`/`hyper-`, `systolic`/`diastolic`, `anterior`/`posterior`, `medial`/`lateral`, `agonist`/`antagonist`, `benign`/`malignant`, `afferent`/`efferent`).
- **Line limits:** max `42 chars/line` (`16:9`), `34 chars/line` (`1:1`), or `28 chars/line` (`9:16`), max `2 lines` per cue.
- **Proportionally scaled safe zones (`720p` / `1080p` / `4K`):** ASS typography and margins scale by `min(w, h) / 1080.0`, keeping burned-in captions above bottom `68 px × scale` (`16:9` & `1:1`) or `280 px × scale` (`9:16`).
