# Flexible Intake, Clickable Card UI & Adaptive Idea Pitch Guide

## 1. Universal Clickable Card Rules (All User Input Interactions)

Every user prompt across Stages 1, 2, 3, and 6 MUST use the host's interactive multiple-choice card UI (e.g., `ask_question`):
1. **One Requirement per Tab:** Each tab asks **exactly one** focused requirement (never bundle aspect ratio + duration + mode into one question). Send only the missing tabs in a single multi-tab call.
2. **`(Recommended)` Always First:** Prefix the strongest clinical/visual default with `(Recommended)` and place it as the **first** option in every tab.
3. **Write-In / Custom Input Always Last:** Always allow custom overrides at the bottom of every tab:
   - In `ask_question`: rely on the UI's built-in bottom write-in field (do **not** add a duplicate `"Other"` option string).
   - In plain-text fallback hosts without a card UI: list numbered options with `(Recommended)` first and a final `Custom / Other (type override)` option last.

---

## 2. Two-Tier Intake Strategy (Stage 1)

Ask **only missing Tier-1 tabs** and auto-apply Tier-2 defaults (editable anytime via write-in).

### Tier 1 — One-Requirement-Per-Tab Card Templates (Include Only Missing Tabs)

1. **Tab: Video Aspect Ratio** *(skip if specified)*
   - Question: `Which video aspect ratio do you want?`
   - Options:
     - `(Recommended) 16:9 Widescreen — Lectures, YouTube & LMS` *(flip `9:16` to first if user asked for a Short/Reel)*
     - `9:16 Vertical — Shorts, Reels & mobile learning`
     - *(built-in custom write-in last)*

2. **Tab: Target Duration** *(skip if specified or if audio file uploaded)*
   - Question: `What target video duration do you want?`
   - Options:
     - `(Recommended) 2–3 min Explainer — Focused mechanism or diagnostic module`
     - `60 s Short — High-yield clinical pearl`
     - `5–10 min Lecture — Grand rounds, board review, or CME`
     - *(built-in custom write-in last for exact seconds/minutes, e.g. `90 s` or `12 min`)*

3. **Tab: Visual Mode** *(skip if specified; dynamically place best fit for user's topic/assets first with `(Recommended)`)*
   - Question: `Which single visual mode should we lock for this video?`
   - Options:
     - `(Recommended) motion_graphic — Animated clinical pathways, PK/PD curves & guidelines`
     - `3d_anatomy — Interactive 3D organs, surgical landmarks & cutaways`
     - `still_image — Radiology, histology, ECGs, slides & open medical figures`
     - `broll_clip — Clinical/lab footage, POCUS/endoscopy & stock clips`
     - *(built-in custom write-in last)*

4. **Tab: Sound & Narration** *(include only if user requested audio customization or ambiguous silent vs narrated)*
   - Question: `Which sound mode do you want?`
   - Options:
     - `(Recommended) narration_sfx_music — Voice + subtle clinical ambient bed (-14 LUFS)` *(put `narration_only` first for formal lectures or uploaded voiceover)*
     - `narration_only — Clean dry academic voiceover (-14 LUFS)`
     - `silent — Zero audio track (visuals + captions only)`
     - *(built-in custom write-in last, e.g. `narration_only with kokoro TTS`)*

### Tier 2 — Auto-Inferred Smart Defaults (Never Create Extra Tabs Unless Requested)
| Setting | Smart Default Rule |
| :--- | :--- |
| **Specialty** | Inferred from topic/script (`cardiology`, `neurology`, `pharmacology`, `surgery`, `radiology`, `internal_medicine`, etc.) |
| **Brand Kit** | `motion_graphic` → `clinical-dark-studio` (or `academic-journal-light` for guideline/trial tables); `3d_anatomy` / `still_image` / `broll_clip` → `surgical-high-contrast` |
| **FPS** | `30 fps` (`60 fps` only if requested) |
| **Subtitles** | Narrated → `both` (`.srt`/`.vtt` + burned-in); Silent → `burned_in` |
| **3D Engines** | `open_mesh_threejs,procedural_threejs` (add `blender_bpy` if Blender is installed and photoreal CGI requested) |
| **Audience Level** | `postgraduate` (quick override: `residency`, `fellowship`, `undergraduate`, `patient`) |

### Turn-1 Fast-Track
If the user's opening prompt already supplies source content + aspect ratio + duration (or uploaded audio) + visual mode, **skip Stage 1 tabs** and go directly to Stage 2 (Gate 1) with Tier-2 defaults summarized in the 1-line Spec Banner.

---

## 3. Intake Routing Matrix

| User Provides | Pre-Gate-1 Action | Gate 1 Pitch | Workspace Init |
| :--- | :--- | :--- | :--- |
| **Topic only** | Show missing Tier-1 tabs (1 requirement/tab) | **5 compact concepts** (`10` on request) | Init `<P>` *after* Gate 1 pick |
| **Script only** | Infer duration & specialty; show missing Tier-1 tabs | **3–4 visual treatments** preserving exact script | Init `<P>` *after* Gate 1 pick |
| **Audio only** | Skip duration tab; show missing Tier-1 tabs | **3–4 treatments** synced to voice cadence | Init `<P>` + normalize/transcribe *after* Gate 1 pick |
| **Script + Audio** | Show visual mode / aspect tabs only if missing | **3–4 treatments** synced to timestamps | Init `<P>` + lock timing *after* Gate 1 pick |

---

## 4. Standardized Gate 1 Response & Clickable Picker

1. **Output concise context in chat:**
   - **1-Line Spec Banner:** `Spec: <mode> · <aspect> (<fps> fps) · ~<duration> · <sound> · subs:<subtitles> · brand:<brand_kit> · <level>`
   - **5 Compact Numbered Cards** (or **3–4 Treatments** if script/audio provided), each kept to **3 lines**:
     - **`N. Title` *(⭐ Recommended)*** — *Clinical hook / diagnostic dilemma (1 line)*
     - **Visual:** Concrete execution in the single locked visual mode (1 line)
     - **Takeaway:** Core postgraduate learning objective / pearl (1 line)
2. **Immediately open a 1-tab clickable card (`ask_question`):**
   - Question: `Which concept (or treatment) would you like to build into a storyboard?`
   - Options (best fit listed first with `(Recommended)`):
     - `(Recommended) Option 1: <Short Title>`
     - `Option 2: <Short Title>`
     - `Option 3: <Short Title>`
     - `Option 4: <Short Title>`
     - `Option 5: <Short Title>` *(omit if 3–4 script treatments)*
     - `Generate 5 fresh ideas (MORE)`
     - `Expand to 10 concepts` *(topic-only mode)*
   - Built-in write-in last option lets the user type blends (`2 + 4`) or Tier-2 spec overrides (`2, 9:16, silent, academic-journal-light`). **STOP until selected.**
