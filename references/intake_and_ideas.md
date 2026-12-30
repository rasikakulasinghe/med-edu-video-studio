# Flexible Intake, Smart Defaults & Adaptive Idea Pitch Guide

## 1. Two-Tier Intake Strategy (Stage 1)

Minimize user friction by asking **only missing Tier-1 essentials** and auto-applying Tier-2 defaults (editable anytime in one line).

### Tier 1 — Ask Only If Missing (Max 3 Questions)
1. **Source Content:** Topic, script, voiceover audio, or clinical slides/images/clips.
2. **Format & Length Preset:**
   - `Short (60s · 9:16)` — Shorts / Reels / TikTok quick pearl
   - `Explainer (2–3 min · 16:9)` — Focused mechanism or diagnostic module *(Recommended default)*
   - `Lecture (5–15 min · 16:9)` — Grand rounds / board review / CME
   *(Auto-skip duration if the user uploaded an audio file.)*
3. **Visual Mode (lock 1 per video):** `motion_graphic` | `still_image` | `broll_clip` | `3d_anatomy`
   - Auto-suggest based on inputs: uploaded CT/MRI/histology/slides → `still_image`; uploaded MP4/POCUS/endoscopy clips → `broll_clip`; surgical/anatomical topic → `3d_anatomy`; pathways/pharmacology/guidelines → `motion_graphic`.

### Tier 2 — Auto-Inferred Smart Defaults (Never Quiz Up Front)
| Setting | Smart Default Rule |
| :--- | :--- |
| **Specialty** | Inferred from topic/script (`cardiology`, `neurology`, `pharmacology`, `surgery`, `radiology`, `internal_medicine`, etc.) |
| **Brand Kit** | `motion_graphic` → `clinical-dark-studio` (or `academic-journal-light` for guideline/trial tables); `3d_anatomy` / `still_image` / `broll_clip` → `surgical-high-contrast` |
| **FPS** | `30 fps` (`60 fps` only if requested) |
| **Sound Mode** | Shorts/explainers → `narration_sfx_music`; lectures or uploaded voiceover → `narration_only`; silent request → `silent` |
| **Subtitles** | Narrated → `both` (`.srt`/`.vtt` + burned-in); Silent → `burned_in` |
| **3D Engines** | `open_mesh_threejs,procedural_threejs` (add `blender_bpy` if Blender is installed and photoreal CGI requested) |
| **Audience Level** | `postgraduate` (quick override: `residency`, `fellowship`, `undergraduate`, `patient`) |

### Turn-1 Fast-Track & Dual Reply Modes
- **Turn-1 Fast-Track:** If the user's opening prompt already supplies source content + format/duration + visual mode, **skip Stage 1 questions** and go directly to Stage 2 (Gate 1) with Tier-2 defaults summarized in the 1-line Spec Banner.
- **Interactive Picker UI:** When the host supports structured multiple-choice questions (e.g. `ask_question`), present missing Tier-1 fields as clickable options with `(Recommended)` listed first.
- **Chat Shorthand:** Always accept `GO` (proceed with all recommended defaults) or inline overrides (e.g. `9:16, 60s, silent, 3d_anatomy`).

---

## 2. Intake Routing Matrix

| User Provides | Pre-Gate-1 Action | Gate 1 Pitch | Workspace Init |
| :--- | :--- | :--- | :--- |
| **Topic only** | Ask missing Tier-1 items (if any) | **5 compact concepts** (`10` on request) | Init `<P>` *after* Gate 1 pick |
| **Script only** | Infer duration & specialty; ask missing Tier-1 | **3–4 visual treatments** preserving exact script | Init `<P>` *after* Gate 1 pick |
| **Audio only** | Note duration will auto-lock to voiceover | **3–4 treatments** synced to voice cadence | Init `<P>` + normalize/transcribe *after* Gate 1 pick |
| **Script + Audio** | Confirm mode (if missing) | **3–4 treatments** synced to timestamps | Init `<P>` + lock timing *after* Gate 1 pick |

---

## 3. Standardized Gate 1 Response Structure

Always format Gate 1 cleanly to prevent walls of text:

1. **1-Line Spec Banner:**
   `Spec: <mode> · <aspect> (<fps> fps) · ~<duration> · <sound> · subs:<subtitles> · brand:<brand_kit> · <level>`
2. **Compact Numbered Cards (5 concepts by default, or 3–4 treatments if script/audio supplied):**
   Mark the strongest pedagogical fit with `⭐ Recommended`. Keep each item to **3 scannable lines**:
   - **`N. Title` *(⭐ Recommended)*** — *Clinical hook / diagnostic dilemma (1 line)*
   - **Visual:** Concrete execution in the single locked visual mode (1 line)
   - **Takeaway:** Core postgraduate learning objective / pearl (1 line)
   *(For script/audio treatments, choose distinct directorial lenses: Mechanism-First Visual Lecture, Clinical Case & Diagnostic Correlation, High-Yield Board Review, or Anatomical/Structural Deep Dive.)*
3. **Standardized Action Footer:**
   > Reply with a number (`1`–`5`), blend (`2 + 4`), override specs in one line (`2, 9:16, silent, academic-journal-light`), `MORE` for 5 fresh ideas, or `10` for an expanded list. **Stopping here until you choose.**
