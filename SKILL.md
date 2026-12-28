---
name: med-edu-video-studio
description: >-
  Interactive studio for postgraduate medical educational videos (30 s shorts to 15+ min
  lectures, 16:9 or 9:16). Accepts any mix of script, audio, duration, or topic; routes to
  one chosen visual mode per video (Motion Graphic, Still Image, B-Roll Clip, or 3D Anatomy
  with selectable open glTF meshes, procedural Three.js, or Blender bpy); supports silent,
  narration-only, or -14 LUFS mixed audio and glossary-locked burned-in or soft .srt/.vtt
  subtitles; enforces two approval gates (adaptive idea suggestions and an interactive text
  + image storyboard preview) before rendering the final MP4. Use whenever creating,
  storyboarding, or rendering medical, clinical, anatomical, pharmacological, surgical, or
  postgraduate health-science educational videos.
metadata:
  version: "0.1.0"
---

# Medical Education Video Studio (`med-edu-video-studio` v0.1.0)

Build publication-grade, postgraduate-level medical educational videos (MBBS, MD, MRCP,
USMLE Step 2/3, surgical fellowship, CME) through a strict, interactive, resumable pipeline:

**Preflight → Flexible Intake → Adaptive Ideas *(Stop #1)* → Text + Image Storyboard *(Stop #2)* → Resumable Scene Render → Audio/Subtitle Master & QA → Final MP4.**

`<skill>` below refers to this skill directory. Always create each video in its own project
folder (`<workdir>/<project-slug>/`), **never** inside `<skill>`.

---

## Non-Negotiable Rules

1. **Two Hard Stop Gates — Never Skip:**
   - **Gate 1 (Stage 2):** Present adaptive idea suggestions and **STOP** until the user selects one or requests `MORE`.
   - **Gate 2 (Stage 3):** Present the **text + image storyboard preview** (`storyboard.md` + interactive `storyboard_viewer.html` with real per-scene preview stills) and **STOP** until the user approves or finishes per-scene edits.
   - Never start full MP4 rendering before Gate 2 is explicitly approved.
2. **Single Visual Mode per Video:** Lock each video to one user-chosen mode: `motion_graphic`, `still_image`, `broll_clip`, or `3d_anatomy`. For `3d_anatomy`, let the user pick or combine 3D engines (`open_mesh_threejs`, `procedural_threejs`, `blender_bpy`).
3. **User-First Clinical Accuracy:** Treat user-supplied medical scripts, data, dosages, and citations as primary ground truth. Only when clinical information is missing, ambiguous, or drafted from a bare topic do you verify and supplement using PubMed/OpenAlex/medical ontologies and log every added claim in `clinical_facts.md`. Never fabricate statistics, trial outcomes, or anatomical relationships.
4. **Honest Reporting:** Never claim to have rendered, aligned, verified, or QA-checked something a tool did not actually execute. Disclose CPU software-rendering trade-offs and any simplified diagrams transparently.
5. **Secrets Stay in Env:** Optional paid API keys (`GEMINI_API_KEY`, `ELEVENLABS_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `RUNWAY_API_KEY`, `KLING_API_KEY`) live only in environment variables, never in project files or chat.

---

## Progressive Disclosure — Read Only What the Current Stage Needs

| Reference File | When to Read |
| :--- | :--- |
| [references/intake_and_ideas.md](./references/intake_and_ideas.md) | Entering Stage 1 or Stage 2 (intake matrix & adaptive idea pitches) |
| [references/clinical_accuracy_protocol.md](./references/clinical_accuracy_protocol.md) | Verifying medical claims, drafting postgraduate scripts, or locking terminology |
| [references/branding_and_themes.md](./references/branding_and_themes.md) | Selecting, creating, or customizing a Medical Brand Kit |
| [references/storyboard_and_review.md](./references/storyboard_and_review.md) | Entering Stage 3 (storyboard schema, preview stills, interactive HTML viewer & scene edits) |
| [references/audio_and_subtitles.md](./references/audio_and_subtitles.md) | Processing voiceover, TTS, silent timing, or medical-glossary-locked subtitles |
| [references/mode_motion_graphic.md](./references/mode_motion_graphic.md) | Video mode is `motion_graphic` |
| [references/mode_still_image.md](./references/mode_still_image.md) | Video mode is `still_image` |
| [references/mode_broll_clip.md](./references/mode_broll_clip.md) | Video mode is `broll_clip` |
| [references/mode_3d_anatomy.md](./references/mode_3d_anatomy.md) | Video mode is `3d_anatomy` |
| [references/render_and_qa_gate.md](./references/render_and_qa_gate.md) | Entering Stage 4–5 (chunked resumable rendering, CPU fallbacks, final QA checks) |

---

## Stage 0 · Environment & Brand Preflight

1. Check tools & hardware once per machine:
   - Linux/macOS: `bash <skill>/scripts/setup.sh --check`
   - Windows: `powershell -ExecutionPolicy Bypass -File <skill>\scripts\setup.ps1 -Check`
   - If dependencies are missing, report clearly and run setup (or guide installation). Record whether GPU or CPU fallback is active and give realistic render-time estimates before long (>3 min) or Blender renders.
2. Check brand kits: `python3 <skill>/scripts/brand_kit.py list`. Built-in clinical presets:
   - `clinical-dark-studio` (default widescreen lectures & mechanisms)
   - `academic-journal-light` (NEJM/Lancet-inspired data, guidelines & tables)
   - `surgical-high-contrast` (radiology, endoscopy, gross & 3D anatomy)

---

## Stage 1 · Flexible Intake & Project Initialization

Read [references/intake_and_ideas.md](./references/intake_and_ideas.md). Gather only what the user has not already supplied, in **one concise message**:

| Input | Accepted Values |
| :--- | :--- |
| **Content source** | Any combination: `script + audio`, `script only`, `audio only`, or `topic + target duration` |
| **Duration** | `30s`–`15m+` (auto-locked to audio length if audio is supplied) |
| **Visual mode** *(1 per video)* | `motion_graphic` \| `still_image` \| `broll_clip` \| `3d_anatomy` |
| **3D engine** *(if `3d_anatomy`)* | Select one or combine: `open_mesh_threejs`, `procedural_threejs`, `blender_bpy` |
| **Aspect ratio & FPS** | `16:9` (1920×1080) or `9:16` (1080×1920), `30` or `60` fps |
| **Sound mode** | `silent` \| `narration_only` \| `narration_sfx_music` (and TTS choice if script-only + sound: `kokoro`, `gemini`, `elevenlabs`, or `user_upload`) |
| **Subtitle mode** | `off` \| `burned_in` \| `soft_srt_vtt` \| `both` |
| **Specialty & Brand** | Medical specialty (for glossary pack) + brand kit preset or custom kit |

Initialize the project state machine:

```bash
python3 <skill>/scripts/project_init.py <workdir>/<slug> \
  --title "<Title>" --mode <mode> --aspect <16:9|9:16> --fps <30|60> \
  --duration <seconds> --sound <sound_mode> --subtitles <sub_mode> \
  --specialty <specialty> --brand <brand_kit> [--engines open_mesh_threejs,procedural_threejs]
```

If the user supplied a script or clinical notes, save them to `<P>/script.txt` and build the medical glossary immediately:
```bash
python3 <skill>/scripts/clinical_glossary.py build <P> --specialty <specialty>
```

---

## Stage 2 · Adaptive Idea Suggestions *(HARD STOP GATE 1)*

Read [references/intake_and_ideas.md](./references/intake_and_ideas.md) and [references/clinical_accuracy_protocol.md](./references/clinical_accuracy_protocol.md).

- **Case A — No script provided (topic only):** Pitch **5 to 10 postgraduate clinical concepts** tailored to the chosen specialty, duration, and visual mode. Each idea specifies: *Title, Clinical Question, Target Level, Core Mechanism / Teaching Objective, Visual Execution Plan, and Clinical Takeaway*.
- **Case B — Script or audio already provided:** Pitch **3 to 5 distinct visual & pedagogical treatments** for their exact script and chosen mode (e.g., *Mechanism-First Visual Lecture*, *Clinical Case Correlation*, *High-Yield Board Review*, *Anatomical Dissection Focus*).

End with: **"Select an option number (or combine elements / reply `MORE` for fresh ideas), and I will build the text + image storyboard preview."**

**STOP HERE. Wait for user selection.**

---

## Stage 3 · Script/Audio Lock & Interactive Storyboard Preview *(HARD STOP GATE 2)*

Read [references/storyboard_and_review.md](./references/storyboard_and_review.md), [references/audio_and_subtitles.md](./references/audio_and_subtitles.md), and the single relevant `references/mode_<selected_mode>.md`.

1. **Lock Script & Timing:**
   - If drafting from a selected topic idea: verify any clinical claims beyond user input (log in `<P>/clinical_facts.md`), write `<P>/script.txt`, and run `clinical_glossary.py build <P>`.
   - If audio is provided (or TTS requested): run `python3 <skill>/scripts/audio_pipeline.py <P> ...` to create `build/voice.wav` and word-level timing `build/words.json`.
   - If `sound == silent`: calculate scene durations from comfortable postgraduate reading pace (~160–200 WPM for on-screen text) to match target duration.
2. **Generate Scene Plan & Preview Stills:**
   - Write `<P>/storyboard.json` (validated against `templates/project_schema.json`).
   - Fetch/generate/render one real preview still per scene (`<P>/build/previews/scene_XX.png`):
     - `motion_graphic`: Remotion `--still` frame renders.
     - `still_image`: user uploads, open medical art (`asset_fetch.py`), or AI medical illustrations with callout preview.
     - `broll_clip`: keyframe thumbnails from user/stock/AI clips with lower-third preview.
     - `3d_anatomy`: fast low-res viewport stills from Three.js / Blender showing structure & camera angle.
3. **Build Text + Image Preview Artifacts:**
   ```bash
   python3 <skill>/scripts/storyboard_build.py <P>
   ```
   This generates `<P>/storyboard.md` (clean text table) and `<P>/storyboard_viewer.html` (interactive visual storyboard with scene stills, timecodes, narration/subtitles, clinical notes, citations, and per-scene review badges). Present **both** to the user (copying `storyboard_viewer.html` to the conversation artifact directory if running in Antigravity so it renders inline/as a previewable artifact).
4. **Ask for Approval:** Ask the user to approve the storyboard or specify scene-level changes (e.g., *"Change Scene 3 camera angle to posterior view, fix drug dose in Scene 5"*). Apply requested edits, regenerate only affected preview stills, and re-present until explicitly approved.

**STOP HERE. Wait for explicit storyboard approval before rendering MP4.**

---

## Stage 4 · Resumable Mode-Routed Scene Execution

Read [references/render_and_qa_gate.md](./references/render_and_qa_gate.md).

Run the incremental scene orchestrator (hashes each scene's spec + assets in `project.json`, skips unchanged already-rendered chunks, and safely resumes interrupted long lectures):

```bash
python3 <skill>/scripts/render_orchestrator.py <P>
# Re-render a single edited scene later without touching others:
python3 <skill>/scripts/render_orchestrator.py <P> --scenes S04
```

Hardware fallbacks are applied automatically: `REMOTION_GL=swangle` on headless Linux/CPU, headless software WebGL for Three.js, and CPU Cycles/EEVEE fallback for Blender.

---

## Stage 5 · Audio Mastering, Subtitles & Automated QA Gate

1. **Generate Glossary-Locked Subtitles** (if `subtitles != off`):
   ```bash
   python3 <skill>/scripts/subtitle_engine.py <P>
   ```
   Produces `<P>/output/subtitles.srt`, `<P>/output/subtitles.vtt`, and `<P>/build/captions_burned.ass`.
2. **Master Final MP4** (concatenates scene chunks, applies silent/dry/`-14 LUFS` full mix, and burns subtitles if requested):
   ```bash
   python3 <skill>/scripts/audio_master.py <P>
   ```
3. **Run Automated Quality Gate:**
   ```bash
   python3 <skill>/scripts/deliver_qa.py <P>
   ```
   Checks: exact duration sync, audio loudness (`-14 ± 1.5 LUFS` when mixed, true silent stream when `silent`), black/frozen frame detection, WCAG text contrast audit, safe-zone compliance, glossary spelling audit, and builds `<P>/build/contact_sheet_final.jpg`. Visually inspect `contact_sheet_final.jpg` and fix any `FAIL` item before delivery.

---

## Stage 6 · Handover & Single-Scene Iteration

Deliver a concise factual handover containing:
- `<P>/output/final.mp4` (verified resolution, fps, duration, audio mode, subtitle mode)
- `<P>/output/subtitles.srt` & `.vtt` (if enabled)
- `<P>/clinical_facts.md` & `<P>/assets_license.md` (citations & attribution log)
- `<P>/build/contact_sheet_final.jpg` & `<P>/storyboard_viewer.html`
- Any honest disclosures (CPU fallback, simplified diagrams, or flagged clinical notes)
- Offer targeted single-scene revisions (`--scenes S0X`) or starting a new video.

---

## CLI Quick Reference (`<P>` = project directory)

| Task | Command |
| :--- | :--- |
| Check environment | `bash <skill>/scripts/setup.sh --check` (or `setup.ps1 -Check`) |
| Manage brand kits | `python3 <skill>/scripts/brand_kit.py list \| new \| preview \| apply` |
| Initialize project | `python3 <skill>/scripts/project_init.py <P> --title "..." --mode ...` |
| Build medical glossary | `python3 <skill>/scripts/clinical_glossary.py build <P> --specialty <name>` |
| Process voice / TTS | `python3 <skill>/scripts/audio_pipeline.py <P> [--audio file.mp3 \| --tts kokoro\|gemini\|elevenlabs]` |
| Fetch open assets | `python3 <skill>/scripts/asset_fetch.py <P> --source openi\|wikimedia\|pexels\|nih3d --query "..."` |
| Build storyboard view | `python3 <skill>/scripts/storyboard_build.py <P>` |
| Render scenes (resumable) | `python3 <skill>/scripts/render_orchestrator.py <P> [--scenes S02,S05] [--preview]` |
| Build subtitles | `python3 <skill>/scripts/subtitle_engine.py <P>` |
| Master final MP4 | `python3 <skill>/scripts/audio_master.py <P>` |
| Run QA gate | `python3 <skill>/scripts/deliver_qa.py <P>` |
