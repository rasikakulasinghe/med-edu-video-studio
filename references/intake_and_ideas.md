# Stage 1 and 2: questions and ideas

## What to ask

Read the user's message and attachments first. If the topic is missing, ask for it in chat, not on a card. Then ask, in **one** card call, only the questions below that are still open. Reorder the options so that the best fit is first.

| Header | Question | Options (2 to 4) |
| :--- | :--- | :--- |
| `Visuals` | What should the clip show? | 3D anatomy · Charts and pathways · My image or scan · My video footage |
| `Length` | How long? | 15 to 30 s · 30 to 60 s · 1 to 3 min · Under 15 s |
| `Format` | Which format? | Widescreen, silent · Widescreen, narrated · Vertical, silent · Vertical, narrated |
| `References` | What should it be based on? | Files I attach · Guidelines and papers you cite · Both |

Skip `Length` if the user uploaded a voice: the voice sets it. If they choose a narrated format, ask one more question: my own recording, a free offline voice (Kokoro), or a cloud voice (Gemini or ElevenLabs, needs a key).

State the defaults in one line, for example: "I will use 1080p, 30 fps, the dark clinical theme, no music and no subtitles. Tell me if you want something else." Ask about them only if the user's request makes them matter.

| The user wants | Options for `project_init.py` |
| :--- | :--- |
| No sound (default) | `--sound silent` |
| Voice only | `--sound narration_only --tts kokoro\|gemini\|elevenlabs\|user_upload` |
| Voice with music or cues | `--sound narration_sfx_music --bg-music ambient_bed\|custom --sfx none\|subtle_clinical\|custom` |
| Music or cues without a voice | `--sound music_only --bg-music ambient_bed\|custom` |
| Subtitles | `--subtitles soft_srt_vtt` (file for CapCut), `burned_in` or `both`; `--spelling british\|american` to convert |
| Vertical or square | `--aspect 9:16` or `1:1` |
| Other theme | `--brand academic-journal-light\|surgical-high-contrast` |

## Which visuals fit

- **`3d_anatomy`**: where things are and how they relate; views, sections, a beating heart.
- **`motion_graphic`**: numbers over time, loops, bar charts, pathways, decision algorithms, comparison tables.
- **`still_image`**: scans, histology, ECGs, slides and plates with labels.
- **`broll_clip`**: real footage, endoscopy, ultrasound loops.

One clip uses one kind. Suggest two clips if the story needs two.

## Ideas (Gate 1)

One line with the settings, then 3 or 4 concepts:

> **1. Why the right bronchus catches the peanut (Recommended)**
> *Seen:* airway turns from front to back, both angles labelled. *Teaches:* the right main bronchus is wider, shorter and steeper.

If the user gave a script, offer 3 visual treatments of it instead and keep the words. Then ask one question, header `Idea`, with the concept titles as options. "More ideas" can be typed. Combine concepts if asked. **Stop until the user picks.** Pass the pick to `project_init.py --idea "<title>"` (and `--treatment`), which records Gate 1.
