---
name: med-edu-video-studio
description: >-
  Postgraduate medical educational video studio (30 s shorts to 15+ min lectures, 16:9/9:16).
  Accepts script, audio, or topic; locks one visual mode (motion_graphic, still_image,
  broll_clip, or 3d_anatomy via Three.js/Blender); supports silent or -14 LUFS audio and
  glossary-locked subtitles; enforces idea and storyboard approval gates before rendering MP4.
  Use for clinical, anatomical, pharmacological, surgical, or health-science teaching videos.
metadata:
  version: "0.2.0"
---

# Medical Education Video Studio (`med-edu-video-studio` v0.2.0)

Pipeline: **Silent Preflight → Two-Tier Intake → Ideas *(Gate 1)* → Init + Storyboard & Clinical Diff *(Gate 2)* → Audio Lock (if TTS) & Resumable Render → Mastering/QA → Handover.**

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
| `--brands` / `--glossaries [--specialty S]` / `--presets` | List WCAG-checked Brand Kits, specialty glossaries, visual modes, 3D engines & 8 organ presets |

Composable modifiers: `--json` (machine-readable output), `--dry-run` (preview without changes), `--offline` (disable network/cloud APIs via `MED_EDU_OFFLINE=1`).

## Non-Negotiable Rules

1. **Two Hard Stop Gates — Never Skip:**
   - **Gate 1 (Stage 2):** Pitch adaptive ideas/treatments and **STOP** until the user selects one or replies `MORE`.
   - **Gate 2 (Stage 3):** Present compact scene table, Clinical Fact Diff, and `storyboard_viewer.html` (with real preview stills) and **STOP** until explicitly approved. Never run full MP4 render before approval.
2. **Single Visual Mode per Video:** Lock one mode: `motion_graphic`, `still_image`, `broll_clip`, or `3d_anatomy` (for `3d_anatomy`, combine any of `open_mesh_threejs`, `procedural_threejs`, `blender_bpy`).
3. **User-First Clinical Accuracy:** User-supplied scripts, dosages, and citations are primary ground truth. Only verify/supplement missing claims (PubMed/OpenAlex/guidelines) and log additions in `<P>/clinical_facts.md`. Never fabricate data or anatomy.
4. **Honest Reporting:** Report only executed tool results. Disclose CPU fallbacks or simplified visuals transparently.
5. **Secrets in Env Only:** `GEMINI_API_KEY`, `ELEVENLABS_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `RUNWAY_API_KEY`, `KLING_API_KEY` live only in env vars, never in project files or chat.
6. **Token Hygiene:** Load each reference file at most once per run, only when entering its stage/mode. **Never** read `<P>/storyboard_viewer.html` (contains base64 images), `<P>/build/words.json`, or `<P>/glossary.json` into context — inspect `<P>/storyboard.md`, `skill_ops.py --status <P>`, and `<P>/build/contact_sheet_final.jpg` instead.
7. **Clickable Multiple-Choice Cards for All User Input:** For **every** user input step (Stage 1 intake, Gate 1 pick, Gate 2 approval/edits, Stage 6 next action, or any choice), use the host's interactive multiple-choice card UI (e.g., `ask_question`):
   - **One requirement per tab** (e.g., Tab 1: Visual Mode; Tab 2: Video Aspect Ratio `16:9` vs `9:16`; Tab 3: Target Duration — never bundle unrelated parameters into one tab; skip tabs already specified).
   - **Always list `(Recommended)` first** on every tab.
   - **Always allow custom write-in input as the last option** (use the UI's built-in write-in field in `ask_question` without adding a duplicate `"Other"` option; in plain-text fallback hosts without cards, append a final custom write-in option).

## On-Demand References (Read Once When Needed)

| Reference | Load When |
| :--- | :--- |
| [references/intake_and_ideas.md](./references/intake_and_ideas.md) | Entering Stage 1–2 (two-tier intake, one-requirement-per-tab cards, Gate 1 picker) |
| [references/clinical_accuracy_protocol.md](./references/clinical_accuracy_protocol.md) | Drafting/verifying clinical claims or terminology |
| [references/branding_and_themes.md](./references/branding_and_themes.md) | Creating/customizing a Brand Kit or checking WCAG/safe zones |
| [references/storyboard_and_review.md](./references/storyboard_and_review.md) | Entering Stage 3 (4-beat arc, density/WPM guardrails, Gate 2 card & picker) |
| [references/audio_and_subtitles.md](./references/audio_and_subtitles.md) | Configuring audio intake, post-Gate-2 TTS, silent pacing, or subtitles |
| [references/mode_motion_graphic.md](./references/mode_motion_graphic.md) | Mode is `motion_graphic` |
| [references/mode_still_image.md](./references/mode_still_image.md) | Mode is `still_image` |
| [references/mode_broll_clip.md](./references/mode_broll_clip.md) | Mode is `broll_clip` |
| [references/mode_3d_anatomy.md](./references/mode_3d_anatomy.md) | Mode is `3d_anatomy` |
| [references/render_and_qa_gate.md](./references/render_and_qa_gate.md) | Entering Stage 4–5 (resumable renders, fallbacks, QA gate) |

## Stage 0 · Silent Preflight

Run `python3 <skill>/scripts/skill_ops.py --doctor --json` silently once per machine. Surface a 1-line warning **only** if a required tool is missing or CPU fallback affects a heavy (>3 min) Blender/3D request.

## Stage 1 · Two-Tier Smart Intake *(Skip to Stage 2 if Complete)*

Read `references/intake_and_ideas.md`. Auto-infer Tier-2 defaults (specialty, mode-matched brand kit, `30 fps`, sound/subtitle pairing, 3D engines, `postgraduate` level) and **do not quiz the user on them**.
- Ask **only missing Tier-1 items** using clickable multiple-choice cards (**one requirement per tab**: e.g., Visual Mode tab, Aspect Ratio `16:9`/`9:16` tab, Duration tab unless audio uploaded), putting `(Recommended)` first and allowing custom write-in overrides last.
- **Turn-1 Fast-Track:** If the user's opening prompt already provides topic/script/audio + aspect/duration + visual mode, skip Stage 1 tabs and go **directly to Stage 2**.

## Stage 2 · Adaptive Ideas *(HARD STOP GATE 1)*

Lead with a 1-line Spec Banner (`Mode · Format · Duration · Sound · Subtitles · Brand · Level`). Present **5 compact numbered concepts** by default (or **3–4 treatments** if script/audio supplied) in chat, then immediately open a **1-tab clickable card** listing the options with `(Recommended)` first, plus `MORE` / `10` choices and custom write-in last (for blends like `2 + 4` or spec overrides). **STOP and wait.**

## Stage 3 · Init, Script/Facts & Storyboard Preview *(HARD STOP GATE 2)*

Read `references/storyboard_and_review.md`, `references/audio_and_subtitles.md`, and the single `references/mode_<selected_mode>.md`.

1. **Initialize Workspace (after Gate 1 selection):**
   ```bash
   python3 <skill>/scripts/project_init.py <P> --title "<Title>" --mode <mode> \
     --aspect <16:9|9:16> --fps <30|60> --duration <sec> --sound <sound_mode> \
     --subtitles <sub_mode> --specialty <specialty> --brand <brand_kit> \
     [--level postgraduate] [--engines open_mesh_threejs,procedural_threejs]
   ```
2. **Lock Script, Facts & Draft Timing:** Write `<P>/script.txt` (log supplemental claims in `<P>/clinical_facts.md`), build glossary (`clinical_glossary.py build <P> --specialty <specialty>`), and run `audio_pipeline.py <P>`:
   - User audio uploaded → `--audio <file>` (locks exact real duration immediately).
   - Silent OR TTS planned → `--estimate-only` (**defer TTS synthesis until after Gate 2 approval** so medical script edits never waste TTS credits).
3. **Stage Assets & Plan Scenes:** Fetch/register assets via `asset_fetch.py`, then write `<P>/storyboard.json` following the 4-beat clinical arc and density/pacing targets (`130–165 WPM`, `<= 18` on-screen words, `<= 4` callouts/scene).
4. **Preview & Present Gate 2 Card:**
   ```bash
   python3 <skill>/scripts/render_orchestrator.py <P> --preview
   python3 <skill>/scripts/storyboard_build.py <P>
   ```
   Present the **Gate 2 Review Card** (summary strip with pacing/density check, compact scene table, Clinical Fact Diff separating user vs supplemental claims, `storyboard_viewer.html` copied to artifacts), then immediately open a **1-tab clickable card** with `(Recommended) Approve storyboard & start rendering` first, edit/regenerate choices, and custom write-in last for scene edits (`S02: 6s`, `swap S02 S03`, `brand: ...`).
5. **Iterate Until Approved:** Apply scene/global edits, regenerate edited previews (`--preview --scenes S0X`), re-run `storyboard_build.py <P>`. On explicit approval, unlock Gate 2 via `storyboard_build.py <P> --approve`. **STOP until approved.**

## Stage 4 · Post-Gate-2 Audio Lock (if TTS) & Resumable Render

Read `references/render_and_qa_gate.md`.
- If TTS was deferred in Stage 3: run `python3 <skill>/scripts/audio_pipeline.py <P> --tts kokoro|gemini|elevenlabs` and sync scene durations proportionally to measured `voice.wav` if total duration differs by `> 1.5 s`.
- Render incrementally (skips unchanged `rendered_hash` chunks): `python3 <skill>/scripts/render_orchestrator.py <P> [--scenes S04] [--force]`.

## Stage 5 · Subtitles, Mastering & QA Gate

```bash
python3 <skill>/scripts/subtitle_engine.py <P>   # .srt, .vtt, burned-in .ass
python3 <skill>/scripts/audio_master.py <P>      # concat, silent / -14 LUFS mix, burn subs -> output/final.mp4
python3 <skill>/scripts/deliver_qa.py <P>        # resolution, sync, -14 ± 2.0 LUFS, WCAG, contact_sheet_final.jpg
```

Visually inspect `<P>/build/contact_sheet_final.jpg` and fix any `FAIL` before delivery. Keep progress updates concise (no raw FFmpeg logs unless debugging errors).

## Stage 6 · Handover & Rapid Iteration

Present a compact **Deliverables Table** (`final.mp4`, `subtitles.{srt,vtt}`, `clinical_facts.md`, `assets_license.md`, `contact_sheet_final.jpg`, `storyboard_viewer.html`, plus specs/LUFS/WCAG status) and **Honest Disclosures**, then offer a **1-tab clickable next-action card** (`(Recommended) Done`, `Revise scene(s)`, `Export alternate aspect`, `Clean build intermediates`, plus custom write-in last).
