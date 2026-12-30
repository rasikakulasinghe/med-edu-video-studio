# Stage 1 and 2: questions and ideas

## What to ask

Read the message and the attachments first. If the topic is missing, ask for it in chat, not on a card. Then ask only what is still open, one card at a time, best option first. Say before the first card: "Or say 'you decide' and I will use the recommended settings."

### Card 1: the clip

| Header | Question | Options (2 to 4) |
| :--- | :--- | :--- |
| `Visuals` | What should the clip show? | 3D anatomy · Charts and pathways · My image or scan · My video footage |
| `Length` | How long? | 30 to 60 s · 15 to 30 s · 1 to 3 min · Under 15 s |
| `Shape` | Where will it be shown? | Widescreen for lectures and YouTube · Vertical for phones and reels · Square for posts |
| `Sources` | What should it be based on? | Guidelines and papers you cite · Files I attach · Both |

### Card 2: sound and look

| Header | Question | Options (2 to 4) |
| :--- | :--- | :--- |
| `Sound` | Which sound? | Silent, I add my voice later · My own recording · A computer voice · Soft music only |
| `Subtitles` | Subtitles? | None · As a file for CapCut · Burned into the picture · Both |
| `Theme` | Which colours? | Dark clinical · Light journal · High contrast |
| `Level` | Who is it for? | Postgraduate doctors · Specialists in training · Medical students · Patients |

Skip `Length` if there is a recording: the voice sets it. Recommend the colours that fit: high contrast for a lecture hall, light for print-like slides. For vertical clips recommend burned-in subtitles, because phones are often muted.

### Card 3: only for a computer voice

| Header | Question | Options (2 to 4) |
| :--- | :--- | :--- |
| `Voice` | Which voice? | Free, made on this computer (Kokoro) · Gemini, needs a key · ElevenLabs, needs a key |
| `Music` | Anything under the voice? | Nothing · Soft background music · Soft cues when parts appear · My own music file |

Offer a cloud voice only if `--doctor` shows its key, and say that the text leaves the computer.

## Record who decided

`project_init.py --asked visuals,length,sound` names the settings that the user chose or stated (`visuals`, `length`, `shape`, `quality`, `sound`, `voice`, `music`, `subtitles`, `theme`, `level`, or `all`). Add `--user-delegated` if they said "you decide". Settings that nobody asked about are listed as `Not asked` in the storyboard, so that the user can still change them.

| The user wants | Options for `project_init.py` |
| :--- | :--- |
| No sound (default) | `--sound silent` |
| Voice only | `--sound narration_only --tts kokoro\|gemini\|elevenlabs\|user_upload` |
| Voice with music or cues | `--sound narration_sfx_music --bg-music ambient_bed\|custom --sfx none\|subtle_clinical\|custom` |
| Music or cues without a voice | `--sound music_only --bg-music ambient_bed\|custom` |
| Subtitles | `--subtitles soft_srt_vtt` (file for CapCut), `burned_in` or `both`; `--spelling british\|american` to convert |
| Vertical or square | `--aspect 9:16` or `1:1` |
| Other theme | `--brand academic-journal-light\|surgical-high-contrast` |
| Other level | `--level fellowship\|residency\|undergraduate\|patient` |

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

If the user gave a script, offer 3 visual treatments of it instead and keep the words. Then ask one question, header `Idea`, with the concept titles as options and the teaching point as description. "More ideas" can be typed. Combine concepts if asked. **Stop until the user picks.** Pass the pick to `project_init.py --idea "<title>"` (and `--treatment`), which records Gate 1.
