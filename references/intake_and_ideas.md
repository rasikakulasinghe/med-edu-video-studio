# CapCut Clip Intake, Clickable Card Templates & Adaptive Idea Pitch Guide

## 1. Core Positioning — Modular CapCut-Ready Medical Clips

Every project produces a **medically accurate video clip or section** built from the user's clinical references, designed to drop straight onto a **CapCut** timeline alongside other sections:
- Clean CFR H.264 `yuv420p` MP4 (`+faststart`), `48 kHz` audio or clean silent `-an`, optional `.srt` captions for CapCut's caption track, and separate `build/voice.wav` stem when narrated.
- No unrequested baked-in end-cards or cross-clip music bleed so clips join seamlessly in CapCut.

---

## 2. Universal Clickable Card Rules (All User Input Interactions)

Every user prompt across Stages 1, 2, 3, and 6 MUST use the host's interactive multiple-choice card UI (e.g., `ask_question`):
1. **One Requirement per Tab:** Each tab asks **exactly one** requirement. Never bundle unrelated settings into a single tab.
2. **Capture Provided, Ask Only Remaining:** Parse the user's message first. Acknowledge captured parameters in 1 short line and open tabs **only for the missing requirements** (if >5 requirements are missing, split cleanly into 2 quick batches of ≤5 tabs).
3. **`(Recommended)` Always First:** Place the best-fit option first and prefix it with `(Recommended)` on every tab.
4. **Custom Write-In Input Always Last:** Always allow custom overrides at the bottom of every tab (`ask_question` provides a built-in write-in field automatically — do **not** duplicate an `"Other"` choice; on plain-text hosts without a card UI, include a final `Custom / Other` option).

---

## 3. Full 9-Requirement Intake Templates (Ask All Missing Tabs)

When the user supplies a simple idea or story without mentioning specs, ask all 9 requirements across two concise multi-tab modals (skipping any tab already answered):

### Batch A — Core Clip & Visual Specs (Up to 5 Tabs)

1. **Tab: Clip Duration** *(skip if specified or if audio uploaded)*
   - Question: `What duration do you want for this video clip / section?`
   - Options:
     - `(Recommended) 15–30 s section — Focused teaching beat for CapCut`
     - `5–15 s micro-clip — Single anatomical reveal or callout shot`
     - `30–60 s segment — Complete mechanism or diagnostic pearl`
     - `1–3 min module — Multi-scene lecture section`
     - *(built-in custom write-in last, e.g. `12 s` or `90 s`)*

2. **Tab: Video Aspect Ratio** *(skip if specified)*
   - Question: `Which video aspect ratio do you want?`
   - Options:
     - `(Recommended) 16:9 Widescreen — YouTube, lectures & LMS` *(flip `9:16` first if user mentions Shorts/Reels/TikTok)*
     - `9:16 Vertical — Shorts, Reels & mobile vertical edits`
     - `1:1 Square — Carousel / clinical social post`
     - *(built-in custom write-in last)*

3. **Tab: Output Resolution** *(skip if specified)*
   - Question: `Which output resolution do you want?`
   - Options:
     - `(Recommended) 1080p Full HD — Standard CapCut timeline quality (1920×1080 / 1080×1920)`
     - `4K UHD — High-detail surgical/3D/radiology master (3840×2160 / 2160×3840)`
     - `720p HD — Fast draft/preview clip (1280×720 / 720×1280)`
     - *(built-in custom write-in last)*

4. **Tab: Scene Type / Visual Mode** *(skip if specified; dynamically put best fit for user's idea/references first with `(Recommended)`)*
   - Question: `Which scene type should we use for this clip?`
   - Options:
     - `(Recommended) 3D Anatomy Animation — Interactive 3D organs, cutaways & meshes (3d_anatomy)`
     - `Infographic / Motion Graphic — Clinical pathways, PK/PD curves & data callouts (motion_graphic)`
     - `2D Medical Animation — Animated diagrams, schematic flows & kinetic labels (motion_graphic)`
     - `Still Image — Radiology, histology, ECGs, or slides with Ken Burns motion (still_image)`
     - `Clinical B-Roll Clip — Normalized video footage, POCUS/endoscopy, or stock clips (broll_clip)`
     - *(built-in custom write-in last)*

5. **Tab: Colour Theme & Style** *(skip if specified)*
   - Question: `Which colour theme and visual style should we apply?`
   - Options:
     - `(Recommended) Clinical Dark Studio — Slate-navy background, cyan/amber highlights` *(put `Surgical High-Contrast` first for 3D/radiology, or `Academic Journal Light` first for guideline tables)*
     - `Surgical High-Contrast — Deep charcoal, vivid cyan/yellow anatomical leader lines`
     - `Academic Journal Light — Clean NEJM/Lancet off-white, colorblind-safe Okabe-Ito palette`
     - *(built-in custom write-in last for custom hex colours, channel style, or brand kit ID)*

### Batch B — Audio, Event Animation/SFX & Reference Attachments (Up to 4 Tabs)

6. **Tab: Voiceover** *(skip if specified or if audio uploaded)*
   - Question: `Do you want a voiceover in this clip?`
   - Options:
     - `(Recommended) None / Silent — I will record or add voiceover in CapCut`
     - `User-supplied voiceover — I will attach/provide an audio file (MP3/WAV/M4A)`
     - `AI TTS (Kokoro) — Free offline local medical narration (generated after storyboard approval)`
     - `AI TTS (Gemini / ElevenLabs) — Cloud voiceover (requires API key; generated after approval)`
     - *(built-in custom write-in last)*

7. **Tab: Background Music** *(skip if specified)*
   - Question: `Do you want background music mixed into this clip?`
   - Options:
     - `(Recommended) None / Off — I will score background music across clips in CapCut`
     - `Subtle clinical ambient bed — Soft low-passed pad ducked under voice (-14 LUFS)`
     - `User-supplied music track — I will attach a background audio file`
     - *(built-in custom write-in last)*

8. **Tab: Event Animation & Action Sounds (SFX)** *(skip if specified)*
   - Question: `How should event animations and action sounds be handled?`
   - Options:
     - `(Recommended) Visual event animations only — Animated reveals/callouts with silent SFX track for CapCut`
     - `Visual event animations + subtle clinical SFX — Soft reveal/highlight cues synced to events`
     - `Minimal motion / clean cut — Static or slow camera framing with no action SFX`
     - *(built-in custom write-in last)*

9. **Tab: Reference Attachments (Graphics, 3D Models, Clips, Notes)** *(skip if user already attached references or explicitly said none)*
   - Question: `Do you have reference files to attach for medical accuracy?`
   - Options:
     - `(Recommended) Yes — Graphics, diagrams, slides, or radiology/histology images`
     - `Yes — 3D anatomy model files (.glb / .gltf / .obj)`
     - `Yes — Reference video clips, clinical notes, or guideline PDFs`
     - `No attachments — Use verified open medical repositories (NIH Open-i, Wikimedia, BodyParts3D) & built-in presets`
     - *(built-in custom write-in last to paste file paths, URLs, or PMIDs/guidelines)*

*Sound-mode mapping for `project_init.py`:*
- No voiceover + no music/SFX → `--sound silent --bg-music none --sfx none|visual_only`
- Voiceover + no music → `--sound narration_only --bg-music none`
- Voiceover + ambient bed / SFX → `--sound narration_sfx_music --bg-music ambient_bed`
- Subtitles default: `off` when user adds captions in CapCut (unless user asks for `soft_srt_vtt` for CapCut SRT import, `burned_in`, or `both`).

---

## 4. Standardized Gate 1 Response & Clickable Picker

1. **Output concise context in chat:**
   - **1-Line Spec Banner:** `Clip Spec: <scene_style> (<mode>) · <aspect> <resolution> (<fps> fps) · ~<duration> · voice:<voice> · music:<bg_music> · sfx:<sfx> · theme:<brand_kit> · refs:<count>`
   - **5 Compact Numbered Clip Concepts** (or **3–4 Visual Treatments** if script/audio supplied), each kept to **3 lines**:
     - **`N. Title` *(⭐ Recommended)*** — *Focused clinical visual hook / beat (1 line)*
     - **Visual & Reference Plan:** Concrete execution in the locked scene type using user references (1 line)
     - **Clinical Takeaway:** Accurate medical point this clip delivers on the CapCut timeline (1 line)
2. **Immediately open a 1-tab clickable card (`ask_question`):**
   - Question: `Which clip concept (or treatment) should we storyboard?`
   - Options (best fit first with `(Recommended)`):
     - `(Recommended) Option 1: <Short Title>`
     - `Option 2: <Short Title>`
     - `Option 3: <Short Title>`
     - `Option 4: <Short Title>`
     - `Option 5: <Short Title>` *(omit if 3–4 script treatments)*
     - `Generate 5 fresh clip ideas (MORE)`
     - `Expand to 10 clip concepts` *(idea-only mode)*
   - Built-in write-in last option lets the user blend concepts (`2 + 4`) or override any requirement. **STOP until selected.**
