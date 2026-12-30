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

Pipeline: **Preflight → Intake → Ideas *(Gate 1)* → Text + Image Storyboard *(Gate 2)* → Resumable Render → Audio/Subtitles & QA → Final MP4.**

`<skill>` = this skill directory; `<P>` = separate project workspace (`<workdir>/<slug>/`, **never** inside `<skill>`).

## Skill Operations (Fast-Path — Bypass Stages 1–6)

If the user invokes the skill with an operation parameter (e.g. `--doctor`, `--update`, `--status <P>`), run `python3 <skill>/scripts/skill_ops.py ...` directly and report the result without entering Stage 1–2 intake/ideas:

| Flag | Action |
| :--- | :--- |
| `--doctor` / `--install` / `--version` | Deep env/codec/engine/HW diagnostics; install Node engines; show version & git provenance |
| `--update [--dry-run] [--force]` | Safely check/pull skill updates from GitHub and refresh `node_modules` if `package.json` changed |
| `--status <P>` / `--resume <P>` | Token-efficient project dashboard; resume Gate-2-approved project from checkpoint through QA |
| `--clean <P> [--all] [--dry-run]` / `--qa <P>` | Clear rebuildable `build/` intermediates (preserves `assets/` & `output/`); run structural + `deliver_qa.py` audit |
| `--test [--live-engines]` | Run `evals/workflow_smoke_test.py` end-to-end verification |
| `--brands` / `--glossaries [--specialty S]` / `--presets` | List WCAG-checked Brand Kits, specialty glossaries, visual modes, 3D engines & 8 organ presets |

Composable modifiers: `--json` (machine-readable output), `--dry-run` (preview without changes), `--offline` (disable network/cloud APIs via `MED_EDU_OFFLINE=1`).

## Non-Negotiable Rules

1. **Two Hard Stop Gates — Never Skip:**
   - **Gate 1 (Stage 2):** Pitch adaptive ideas/treatments and **STOP** until the user selects one or replies `MORE`.
   - **Gate 2 (Stage 3):** Present `storyboard.md` + `storyboard_viewer.html` (with real preview stills) and **STOP** until explicitly approved. Never run full MP4 render before approval.
2. **Single Visual Mode per Video:** Lock one mode: `motion_graphic`, `still_image`, `broll_clip`, or `3d_anatomy` (for `3d_anatomy`, combine any of `open_mesh_threejs`, `procedural_threejs`, `blender_bpy`).
3. **User-First Clinical Accuracy:** User-supplied scripts, dosages, and citations are primary ground truth. Only verify/supplement missing claims (PubMed/OpenAlex/guidelines) and log additions in `<P>/clinical_facts.md`. Never fabricate data or anatomy.
4. **Honest Reporting:** Report only executed tool results. Disclose CPU fallbacks or simplified visuals transparently.
5. **Secrets in Env Only:** `GEMINI_API_KEY`, `ELEVENLABS_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `RUNWAY_API_KEY`, `KLING_API_KEY` live only in env vars, never in project files or chat.
6. **Token Hygiene:** Load each reference file at most once per run, only when entering its stage/mode. **Never** read `<P>/storyboard_viewer.html` (contains base64 images), `<P>/build/words.json`, or `<P>/glossary.json` into context — inspect `<P>/storyboard.md` and `<P>/build/contact_sheet_final.jpg` instead.

## On-Demand References (Read Once When Needed)

| Reference | Load When |
| :--- | :--- |
| [references/intake_and_ideas.md](./references/intake_and_ideas.md) | Entering Stage 1–2 (intake matrix & Gate 1 pitch format) |
| [references/clinical_accuracy_protocol.md](./references/clinical_accuracy_protocol.md) | Drafting/verifying clinical claims or terminology |
| [references/branding_and_themes.md](./references/branding_and_themes.md) | Creating/customizing a Brand Kit or checking WCAG/safe zones |
| [references/storyboard_and_review.md](./references/storyboard_and_review.md) | Entering Stage 3 (storyboard schema, previews, Gate 2 loop) |
| [references/audio_and_subtitles.md](./references/audio_and_subtitles.md) | Configuring audio intake, TTS, silent pacing, or subtitles |
| [references/mode_motion_graphic.md](./references/mode_motion_graphic.md) | Mode is `motion_graphic` |
| [references/mode_still_image.md](./references/mode_still_image.md) | Mode is `still_image` |
| [references/mode_broll_clip.md](./references/mode_broll_clip.md) | Mode is `broll_clip` |
| [references/mode_3d_anatomy.md](./references/mode_3d_anatomy.md) | Mode is `3d_anatomy` |
| [references/render_and_qa_gate.md](./references/render_and_qa_gate.md) | Entering Stage 4–5 (resumable renders, fallbacks, QA gate) |

## Stage 0 · Preflight

- Check tools & GPU/CPU once per machine: `python3 <skill>/scripts/skill_ops.py --doctor` (or `bash <skill>/scripts/setup.sh --check` / `setup.ps1 -Check`). Warn before long (>3 min) CPU/Blender renders.
- List brand kits if needed: `python3 <skill>/scripts/skill_ops.py --brands` (presets: `clinical-dark-studio`, `academic-journal-light`, `surgical-high-contrast`; manage via `brand_kit.py new | preview | apply`).

## Stage 1 · Flexible Intake & Init

Read `references/intake_and_ideas.md`. Ask in **one concise message** only for missing inputs: content source (`script+audio` / `script` / `audio` / `topic+duration`), duration (`30s`–`15m+`, auto-locked if audio supplied), visual mode (+ 3D engines if `3d_anatomy`), aspect/fps (`16:9`|`9:16`, `30`|`60`), sound (`silent`|`narration_only`|`narration_sfx_music` + TTS if needed), subtitles (`off`|`burned_in`|`soft_srt_vtt`|`both`), specialty, and brand kit.

```bash
python3 <skill>/scripts/project_init.py <P> --title "<Title>" --mode <mode> \
  --aspect <16:9|9:16> --fps <30|60> --duration <sec> --sound <sound_mode> \
  --subtitles <sub_mode> --specialty <specialty> --brand <brand_kit> \
  [--engines open_mesh_threejs,procedural_threejs]
```

If script/notes were supplied, save to `<P>/script.txt` and run:
`python3 <skill>/scripts/clinical_glossary.py build <P> --specialty <specialty>`

## Stage 2 · Adaptive Ideas *(HARD STOP GATE 1)*

Follow `references/intake_and_ideas.md` (and `references/clinical_accuracy_protocol.md` if drafting from a bare topic):
- **No script (topic only):** Pitch **5–10** postgraduate clinical concepts.
- **Script or audio supplied:** Pitch **3–5** visual/pedagogical treatments preserving their exact script.

End with: *"Select an option number (or combine elements / reply `MORE` for fresh ideas), and I will build the text + image storyboard preview."* **STOP and wait.**

## Stage 3 · Script/Audio Lock & Storyboard Preview *(HARD STOP GATE 2)*

Read `references/storyboard_and_review.md`, `references/audio_and_subtitles.md`, and the single `references/mode_<selected_mode>.md`.

1. **Lock Script & Timing:** Finalize `<P>/script.txt` (log supplemental claims in `<P>/clinical_facts.md`), build glossary (`clinical_glossary.py build <P>`), and run:
   `python3 <skill>/scripts/audio_pipeline.py <P> [--audio <file> | --tts kokoro|gemini|elevenlabs | --estimate-only]`
2. **Stage Assets & Plan Scenes:** Fetch/register assets via `asset_fetch.py <P> --source openi|wikimedia|pexels|pixabay|runway|kling|nih3d|register ...` as needed, then write `<P>/storyboard.json`.
3. **Render Preview Stills & Build Gate 2 Artifacts:**
   ```bash
   python3 <skill>/scripts/render_orchestrator.py <P> --preview
   python3 <skill>/scripts/storyboard_build.py <P>
   ```
   Present `<P>/storyboard.md` and `<P>/storyboard_viewer.html` (copy HTML to the conversation artifact directory in Antigravity so it previews interactively).
4. **Iterate Until Approved:** Apply scene edits, regenerate only edited previews (`--preview --scenes S0X`), and re-run `storyboard_build.py <P>`. Once approved, unlock Gate 2 with `storyboard_build.py <P> --approve`. **STOP until approved.**

## Stage 4 · Resumable Scene Render

Read `references/render_and_qa_gate.md`. Run the content-hashed, crash-resumable renderer (automatically skips unchanged rendered chunks and applies CPU fallbacks):

```bash
python3 <skill>/scripts/render_orchestrator.py <P> [--scenes S04] [--force]
```

## Stage 5 · Subtitles, Mastering & QA Gate

```bash
python3 <skill>/scripts/subtitle_engine.py <P>   # .srt, .vtt, burned-in .ass
python3 <skill>/scripts/audio_master.py <P>      # concat, silent / -14 LUFS mix, burn subs -> output/final.mp4
python3 <skill>/scripts/deliver_qa.py <P>        # resolution, sync, -14 ± 2.0 LUFS, WCAG, contact_sheet_final.jpg
```

Visually inspect `<P>/build/contact_sheet_final.jpg` and fix any `FAIL` before delivery.

## Stage 6 · Handover & Single-Scene Iteration

Report verified paths & specs: `<P>/output/final.mp4`, `<P>/output/subtitles.{srt,vtt}` (if enabled), `<P>/clinical_facts.md`, `<P>/assets_license.md`, `<P>/build/contact_sheet_final.jpg`, `<P>/storyboard_viewer.html`, and honest fallback/clinical disclosures. Offer targeted single-scene revisions (`--scenes S0X`).
