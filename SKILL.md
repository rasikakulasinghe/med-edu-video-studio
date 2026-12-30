---
name: med-edu-video-studio
description: >-
  Medically accurate video clip & section studio (CapCut-ready MP4 clips/sections, 16:9/9:16/1:1,
  720p/1080p/4K). Builds modular clinical, anatomical, pharmacological, or surgical clips from user
  references (graphics, 3D models, slides, scripts, audio) across still image, 3D anatomy
  (Three.js/Blender), infographic/2D animation, or B-roll; supports silent or -14 LUFS audio and
  glossary-locked subtitles with idea and storyboard approval gates.
metadata:
  version: "0.2.0"
---

# Medical Education Video Studio (`med-edu-video-studio` v0.2.0)

**Goal:** Create **medically accurate, CapCut-ready video clips / sections** using the user's clinical references, ready to be joined and edited in **CapCut**.

Pipeline: **Silent Preflight → Capture & Full Intake → Clip Concepts *(Gate 1)* → Init + Storyboard & Clinical Diff *(Gate 2)* → Audio Lock (if TTS) & Resumable Render → Mastering/QA → CapCut-Ready Handover.**

`<skill>` = this skill directory; `<P>` = separate project workspace (`<workdir>/<slug>/`, **never** inside `<skill>`).

## Skill Operations (Fast-Path — Bypass Stages 1–6)

If the user invokes the skill with an operation parameter (e.g. `--doctor`, `--update`, `--status <P>`), run `python3 <skill>/scripts/skill_ops.py ...` directly and report the result without entering Stage 1–2 intake/ideas:

| Flag | Action |
| :--- | :--- |
| `--doctor` / `--install` / `--version` | Deep env/codec/engine/HW diagnostics; install Node engines; show version & git provenance |
| `--update [--dry-run] [--force]` | Safely check/pull skill updates from GitHub and refresh `node_modules` if `package.json` changed |
| `--status <P>` / `--resume <P>` | Token-efficient project dashboard; resume Gate-2-approved project from checkpoint through QA |
| `--clean <P> [--all] [--dry-run]` / `--qa <P>` | Clear rebuildable `build/` intermediates (preserves `assets/` & `output/`); run structural + pedagogy + `deliver_qa.py` audit |
| `--test [--live-engines]` | Run `evals/workflow_smoke_test.py` end-to-end verification |
| `--brands` / `--glossaries [--specialty S]` / `--presets` | List WCAG-checked Brand Kits, specialty glossaries, visual modes, resolutions, 3D engines & 8 organ presets |

Composable modifiers: `--json` (machine-readable output), `--dry-run` (preview without changes), `--offline` (disable network/cloud APIs via `MED_EDU_OFFLINE=1`).

## Non-Negotiable Rules

1. **Always Produce Modular CapCut-Ready Clips / Sections:** Scope every deliverable as a clean video clip or section for CapCut timeline assembly (constant-frame-rate H.264 `yuv420p` MP4 + `faststart`, `48 kHz` audio or clean silent `-an`, optional `.srt` for CapCut captions, and separate `build/voice.wav` stem if narrated). Omit unrequested end-cards or cross-clip music bleed so clips join cleanly in CapCut.
2. **Two Hard Stop Gates — Never Skip:**
   - **Gate 1 (Stage 2):** Pitch adaptive clip concepts/treatments and **STOP** until selected or `MORE`.
   - **Gate 2 (Stage 3):** Present compact scene table, Clinical Fact Diff, and `storyboard_viewer.html` (with real preview stills) and **STOP** until explicitly approved. Never run full MP4 render before approval.
3. **Single Scene Type / Visual Mode per Clip:** Lock one engine mode: `motion_graphic` (infographic / 2D animation), `still_image`, `broll_clip`, or `3d_anatomy` (combine `open_mesh_threejs`, `procedural_threejs`, `blender_bpy`).
4. **User References & Clinical Accuracy First:** User-attached references (graphics, 3D models, slides, scripts, dosages, guidelines) are primary ground truth. Only verify/supplement missing claims (PubMed/OpenAlex/guidelines) and log additions in `<P>/clinical_facts.md`. Never fabricate data or anatomy.
5. **Honest Reporting, PHI Safety & Secrets in Env Only:** Report only executed results and disclose CPU/simplified/schematic fallbacks transparently. API keys (`GEMINI_API_KEY`, `ELEVENLABS_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `RUNWAY_API_KEY`, `KLING_API_KEY`) live only in env vars. Confirm clinical text/scans are PHI-de-identified before calling any cloud TTS/video API.
6. **Token Hygiene:** Load each reference file at most once per run, only when entering its stage/mode. **Never** read `<P>/storyboard_viewer.html` (base64 images), `<P>/build/words.json`, or `<P>/glossary.json` into context — inspect `<P>/storyboard.md`, `skill_ops.py --status <P> --compact`, and `<P>/build/contact_sheet_final.jpg`.
7. **Clickable Multiple-Choice Cards for All User Input:** For **every** user input step (Stage 1 intake, Gate 1 pick, Gate 2 approval/edits, Stage 6 next action, or any choice), use the host's interactive multiple-choice card UI (e.g., `ask_question`):
   - **One requirement per tab** (e.g., separate tabs for Duration, Aspect Ratio `16:9`/`9:16`/`1:1`, Resolution, Scene Type, etc.; never bundle unrelated parameters into one tab).
   - **Always list `(Recommended)` first** on every tab.
   - **Always allow custom write-in input as the last option** (rely on `ask_question`'s built-in bottom write-in field without adding a duplicate `"Other"` option; in plain-text fallback hosts without cards, append a final custom write-in option).

## On-Demand References (Read Once When Needed)

| Reference | Load When |
| :--- | :--- |
| [references/intake_and_ideas.md](./references/intake_and_ideas.md) | Entering Stage 1–2 (9-requirement capture-and-ask card templates & Gate 1 picker) |
| [references/clinical_accuracy_protocol.md](./references/clinical_accuracy_protocol.md) | Drafting/verifying clinical claims or terminology |
| [references/branding_and_themes.md](./references/branding_and_themes.md) | Creating/customizing a Brand Kit or checking WCAG/safe zones |
| [references/storyboard_and_review.md](./references/storyboard_and_review.md) | Entering Stage 3 (clip arc, density/WPM guardrails, Gate 2 card & picker) |
| [references/audio_and_subtitles.md](./references/audio_and_subtitles.md) | Configuring audio intake, CapCut stems, post-Gate-2 TTS, silent pacing, or subtitles |
| [references/mode_motion_graphic.md](./references/mode_motion_graphic.md) | Mode is `motion_graphic` (infographic / 2D animation) |
| [references/mode_still_image.md](./references/mode_still_image.md) | Mode is `still_image` |
| [references/mode_broll_clip.md](./references/mode_broll_clip.md) | Mode is `broll_clip` |
| [references/mode_3d_anatomy.md](./references/mode_3d_anatomy.md) | Mode is `3d_anatomy` |
| [references/render_and_qa_gate.md](./references/render_and_qa_gate.md) | Entering Stage 4–5 (resumable renders, fallbacks, QA gate) |

## Stage 0 · Silent Preflight

Run `python3 <skill>/scripts/skill_ops.py --doctor --compact --json` silently once per machine. Surface a 1-line warning **only** if a required tool is missing or CPU fallback affects a heavy (>3 min) Blender/3D or 4K request.

## Stage 1 · Capture Provided & Ask Remaining Requirements *(Skip Only if All 9 Given)*

Read `references/intake_and_ideas.md`. Parse the user's message and capture every parameter already specified. For **all missing requirements**, ask using clickable multiple-choice cards (**one requirement per tab**, `(Recommended)` first, custom write-in last; split into at most 2 concise batches of ≤5 tabs when >5 requirements are missing):
1. **Duration** (clip/section length; skip if audio uploaded)
2. **Aspect Ratio** (`16:9`, `9:16`, `1:1`)
3. **Resolution** (`1080p`, `4K`, `720p`)
4. **Scene Type / Visual Mode** (still image, 3D anatomy animation, infographic, 2D animation, clinical B-roll)
5. **Colour Theme & Style** (clinical dark, academic light, surgical high-contrast, or custom)
6. **Voiceover** (none/silent for CapCut, user audio, or AI TTS)
7. **Background Music** (none for CapCut, subtle clinical ambient bed, or custom track)
8. **Event Animation & Action Sounds (SFX)** (visual event animations only, visual + subtle clinical SFX, or minimal/no SFX)
9. **Reference Attachments** (user graphics, slides, radiology/histology, 3D `.glb`/`.gltf`/`.obj` models, clips, or guidelines — or open medical repos/built-in presets)

## Stage 2 · Adaptive Clip Concepts *(HARD STOP GATE 1)*

Lead with a 1-line Spec Banner (`Clip/Section · Scene Type (Mode) · Aspect · Res · Duration · Voice/Music/SFX · Theme · Refs`). Present **5 compact numbered clip concepts** (or **3–4 visual treatments** if script/audio supplied) in chat, then immediately open a **1-tab clickable card** with `(Recommended)` first, `MORE` / `10` choices, and custom write-in last. **STOP and wait.**

## Stage 3 · Init, References & Storyboard Preview *(HARD STOP GATE 2)*

Read `references/storyboard_and_review.md`, `references/audio_and_subtitles.md`, and the single `references/mode_<selected_mode>.md`.

1. **Initialize Clip Workspace (after Gate 1 selection):**
   ```bash
   python3 <skill>/scripts/project_init.py <P> --title "<Clip Title>" --mode <mode> \
     --scene-style "<scene_type>" --aspect <16:9|9:16|1:1> --resolution <720p|1080p|4k> \
     --fps <30|60> --duration <sec> --sound <sound_mode> --bg-music <none|ambient_bed|custom> \
     --sfx <none|visual_only|subtle_clinical|custom> --subtitles <sub_mode> \
     --specialty <specialty> --brand <brand_kit> [--reference-file <path>] [--music-file <path>] [--sfx-file <path>] [--engines ...]
   ```
2. **Stage User References, Script & Draft Timing:** Register attached graphics/3D models/clips via `asset_fetch.py --source register` (or `--reference-file`), finalize `<P>/script.txt` + `<P>/clinical_facts.md`, build glossary (`clinical_glossary.py build <P>`), and run `audio_pipeline.py <P>` (`--audio <file>` if uploaded, or `--estimate-only` for silent/deferred TTS).
3. **Plan Clip Scenes & Preview Gate 2:** Write `<P>/storyboard.json` anchored to user references and pacing/density targets (`130–165 WPM`, `<= 18` on-screen words, `<= 4` callouts/scene). Run `render_orchestrator.py <P> --preview` and `storyboard_build.py <P>`. Present the **Gate 2 Review Card** (summary strip, compact scene table, Clinical Fact Diff, `storyboard_viewer.html` copied to artifacts) and immediately open a **1-tab clickable approval card** (`(Recommended) Approve storyboard & start rendering` first, edit/regenerate choices, custom write-in last).
4. **Iterate Until Approved:** Re-render edited previews (`--preview --scenes S0X`), rebuild storyboard, and unlock Gate 2 via `storyboard_build.py <P> --approve`. **STOP until approved.**

## Stage 4 · Post-Gate-2 Audio Lock (if TTS) & Resumable Render

Read `references/render_and_qa_gate.md`. If TTS was deferred, run `audio_pipeline.py <P> --tts kokoro|gemini|elevenlabs` and sync durations if drift `> 1.5 s`. Render incrementally: `python3 <skill>/scripts/render_orchestrator.py <P> [--scenes S04] [--force]`.

## Stage 5 · Subtitles, Mastering & QA Gate

```bash
python3 <skill>/scripts/subtitle_engine.py <P>   # CapCut-compatible .srt, .vtt, burned-in .ass
python3 <skill>/scripts/audio_master.py <P>      # CFR H.264 MP4 + silent / -14 LUFS mix -> output/final.mp4
python3 <skill>/scripts/deliver_qa.py <P>        # resolution, sync, -14 ± 2.0 LUFS, WCAG, contact_sheet_final.jpg
```

Visually inspect `<P>/build/contact_sheet_final.jpg` and fix any `FAIL` before delivery.

## Stage 6 · CapCut-Ready Handover & Rapid Iteration

Present a compact **Deliverables Table** (`output/final.mp4`, `output/subtitles.srt` for CapCut caption track, `build/voice.wav` stem if narrated, `clinical_facts.md`, `assets_license.md`, `contact_sheet_final.jpg`, specs/LUFS/WCAG) and **Honest Disclosures**, then open a **1-tab clickable next-action card** (`(Recommended) Done — ready for CapCut`, `Create next clip/section`, `Revise scene(s)`, `Clean build intermediates`, plus custom write-in last).
