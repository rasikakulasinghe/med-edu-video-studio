# Voice, sound and subtitles

| `audio.sound_mode` | Result |
| :--- | :--- |
| `silent` | no audio track, for a voice added in CapCut |
| `narration_only` | voice at -14 LUFS |
| `narration_sfx_music` | voice with music lowered under it and optional cues |
| `music_only` | music or soft cues, no voice, at -20 LUFS |

## Voice

- **Uploaded recording**: `audio_pipeline.py <P> --audio <file>` right after `project_init.py`. The pictures follow the voice; it is never stretched or cut. A silent file is refused. Then read `build/voice_timing.txt`, one line for each sentence with its start and end, and cut the scenes at those times.
- **Generated voice**: only after Gate 2, so that edits cost nothing. Before that, `--estimate-only` gives the timing. Then `--tts kokoro` (free, offline), `gemini` (`GEMINI_API_KEY`) or `elevenlabs` (`ELEVENLABS_API_KEY`). The text spoken is the `narration` of each scene. Scene lengths follow the voice and stay approved. Unchanged scenes are not generated again.
- Listen to drug names, doses and abbreviations, or ask the user to. Write difficult ones as they are spoken ("twenty five milligrams") in `narration` and as they are read in `subtitle_text`.
- Cloud voices receive the text: confirm that it has no patient details.

## Subtitles

`subtitles.mode`: `off`, `soft_srt_vtt` (file for CapCut), `burned_in`, `both`. Run `clinical_glossary.py build <P>` first, then `subtitle_engine.py <P>` after the voice.

- The words are the author's. Only letter case of known terms is corrected. `--spelling british` or `american` converts spelling; the default keeps the author's.
- Numbers stay with their units on one line. At most 2 lines of 42 characters (34 square, 28 vertical).
- Read `build/subtitle_checks.txt`: possible misspellings, mixed spelling, lines that are too fast.
- Sinhala, Tamil, Greek letters and medical symbols use the fonts in `assets/fonts`.
