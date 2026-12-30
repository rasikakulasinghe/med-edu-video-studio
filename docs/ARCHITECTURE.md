# Architecture Guide: `med-edu-video-studio` (`v0.4.0`)

For developers who maintain or extend the skill.

1. [Principles](#1-principles)
2. [Files](#2-files)
3. [Keeping the token cost low](#3-keeping-the-token-cost-low)
4. [Project folder and stages](#4-project-folder-and-stages)
5. [Fingerprints: what is out of date, and what was approved](#5-fingerprints)
6. [Scripts](#6-scripts)
7. [Engines](#7-engines)
8. [Sound and subtitles](#8-sound-and-subtitles)
9. [Quality check](#9-quality-check)
10. [Extending](#10-extending)
11. [Tests and release](#11-tests-and-release)

## 1. Principles

1. **Nothing medical is guessed.** Missing information is an error with a clear message, never a default picture or a replaced word.
2. **Fail early.** `storyboard_checks.py` finds problems in seconds, before any engine starts.
3. **Never deliver silently degraded output.** A text card in place of a planned picture fails QA unless the user accepted it.
4. **Approval is enforced in code**, for the exact content.
5. **Small core.** Python standard library, Pillow and FFmpeg. Node.js and Blender are optional.
6. **The skill folder is read-only.** All work happens in the project folder.
7. **Clips join.** Every scene is H.264, `yuv420p`, BT.709, constant frame rate, square pixels.

## 2. Files

```text
SKILL.md                    what the agent reads first; host question limits, gates, stages
references/                 one file per stage or kind of visual, read when needed
scripts/common.py           files, paths, fingerprints, approval, fonts, contrast
scripts/storyboard_checks.py  every storyboard rule (errors and warnings)
scripts/anatomy_library.py  names, sources and clinical review of the real models
scripts/overlay.py          frame, labels, pointers, sources and scale bar drawn over a picture
scripts/project_init.py … deliver_qa.py   one command per step
scripts/skill_ops.py        doctor, install, update, status, resume, clean, qa, test
engine/remotion-template/   motion graphics: MedicalScene.tsx (layout), Graphic.tsx (charts)
engine/threejs-anatomy/     sdf.mjs (solid shapes), presets.mjs (organs), section.mjs (cut faces of real models), viewer.mjs (camera, labels), render_3d.mjs (browser and FFmpeg)
engine/blender-anatomy/     render_anatomy.py
assets/anatomy/             real models with source, licence, changes, names and review
tools/build_anatomy_library.py  makes the real models from the original downloads
assets/fonts/               Noto Sans with Sinhala, Tamil, symbols (SIL OFL)
templates/                  project_schema.json, brands, glossaries, storyboard_viewer.html
evals/                      tests and trigger prompts
```

## 3. Keeping the token cost low

- `SKILL.md` stays under 8 000 characters (tested). A project reads the intake, storyboard, accuracy and render files plus one `mode_*.md`.
- The agent never reads `storyboard_viewer.html`, `build/words.json` or `glossary.json`; scripts print short summaries.
- Checks come before previews, and previews before renders, so that errors are found with little output.

## 4. Project folder and stages

```text
<P>/project.json            settings, stage, gates
<P>/storyboard.json         the scenes: the one source of the spoken and shown words
<P>/clinical_facts.md       facts and sources        <P>/assets_license.md   licences
<P>/brand.json  glossary.json  script.txt  storyboard.md  storyboard_viewer.html  storyboard_sheet_N.jpg
<P>/assets/  scenes/        registered files, own 3D scripts
<P>/build/                  previews/, voice_parts/, chunks/, voice.wav, voice_timing.txt, words.json, subtitle_checks.txt, contact sheet
<P>/output/                 final.mp4, subtitles.srt, subtitles.vtt, credits.md
```

`initialized`, `storyboard_ready`, `storyboard_approved`, `rendering`, `rendered`, `mastered`, `qa_passed`. The stage is information for people. Whether a step may run is decided from fingerprints. Files are written to a temporary name and then moved, so that a stopped run leaves no half file. Each scene is recorded as soon as it is finished, so a stopped render continues where it was.

`project.json` → `decisions` says for each setting who decided it: `user`, `delegated` or `default`. The list of settings is `SETTINGS` in `common.py`; those left at `default` are shown as `Not asked` at Gate 2.

## 5. Fingerprints

All in `common.py`.

| Fingerprint | Covers | Used by |
| :--- | :--- | :--- |
| `scene_content_hash` | every scene field except bookkeeping, the shared video settings, the brand, and the content of the picture, model, its companions and own script | rendering: a scene with the same hash is reused |
| `scene_preview_hash` | the content that a preview shows | keeps previews of unchanged scenes; Gate 2 refuses a scene without a current one |
| `scene_approval_hash` | the same content without timing that follows the voice | Gate 2: `approved_scenes` in `project.json` |
| `narration_fingerprint` | the spoken text of each scene | detects a voice made for older words |
| `subtitle_fingerprint` | subtitle text, timing and settings | detects old subtitles |
| `delivery_fingerprint` | everything in the finished video | QA: detects an old `final.mp4` |

A new scene field is covered automatically, because the hash takes all fields and leaves out only the listed bookkeeping ones.

## 6. Scripts

Exit codes: `0` done, `1` a step or check failed, `2` wrong input or missing program, `3` stopped at an approval gate.

| Script | Contract |
| :--- | :--- |
| `project_init.py` | makes the project; `--idea` records Gate 1; refuses to overwrite a project |
| `asset_fetch.py` | registers files (STL becomes OBJ, companions come along) or fetches open, stock and generated media over HTTPS with size limits; takes only public domain, CC0 and CC BY unless `--accept-licence`; writes the licence log |
| `clinical_glossary.py` | term list; corrects only letter case; `--spelling` converts British and American forms; lists doubtful words |
| `storyboard_build.py` | validates, writes the review files and picture sheets, `--approve` records Gate 2; it needs a recorded idea and a real, current preview of each scene |
| `render_orchestrator.py` | `--preview` stills or full scenes, one engine per scene, several workers for pictures and clips, one browser for all Three.js scenes |
| `audio_pipeline.py` | recording or voice for each scene; fits scene lengths to the speech; keeps the parts of unchanged scenes |
| `subtitle_engine.py` | SRT, VTT and ASS from the approved words |
| `audio_master.py` | joins scenes, mixes sound, burns subtitles |
| `deliver_qa.py` | section 9 |

Safety: paths stay inside the project; IDs and colours are checked against fixed patterns; the viewer escapes all text; the 3D server listens only on `127.0.0.1` with a random token for each run; keys come from the environment and go in headers; `MED_EDU_OFFLINE=1` stops network use. Files in `<P>/scenes/` are programs and run as such, so use only your own.

## 7. Engines

### Axes, for both 3D engines

+x is the patient's left, +y up, +z front. A model is centred and fitted to a bounding-box diagonal of 2, unless `preserve_scale` or `scale_factor` is set. In the anterior view the patient's left is on the right of the picture. `model_rotation` uses these axes in Blender too.

### Three.js (`open_mesh_threejs`, `procedural_threejs`)

`render_orchestrator.threejs_job()` lays out the frame with `overlay.py` and passes the picture area, the label boxes and the scale bar. `viewer.mjs` loads the model or organ, fits the camera, draws the section from the camera side, and projects label anchors. A hidden pass with one colour for each part tells whether an anchor is visible (solid line) or covered (dashed line). A label whose structure has no visible or covered pixel gets no pointer and is reported (`unpointed_labels`). `render_3d.mjs` streams the frames to FFmpeg, prints one JSON line per finished scene, goes on after a scene that failed, and stops when its parent stops. `MED_EDU_GL=gpu` uses the graphics card; otherwise the browser draws in software. `MED_EDU_BROWSER` names the browser to use when Playwright's own is not installed.

Organs are solid shapes described by distance functions (`sdf.mjs`) and turned into surfaces, so that a section shows walls and cavities.

Real models are surfaces, some inside others. `section.mjs` cuts them with the plane, works out what is solid from the nesting, and draws the cut faces. A picture that is the same as the one before is not drawn again.

### Remotion (`motion_graphic`)

`MedicalScene.tsx` lays out title, text, labels and sources, and shrinks text a little to fit; if it still does not fit, the render stops with an error. `Graphic.tsx` draws the types listed in `GRAPHIC_TYPES`. The project is bundled once for all scenes.

### Blender (`blender_bpy`)

Draws a real model or an own script, never an invented shape. Frames are PNG files that FFmpeg encodes, because Blender 5 has no FFmpeg output in every build. Tested with 4.5 and 5.2. Labels have no pointer lines.

### Still images and footage

FFmpeg with a frame drawn by `overlay.py`. Pictures are fitted, not cropped, and zoom only on request (`gentle_zoom`, `focus`).

## 8. Sound and subtitles

- Speech is made for each scene, placed 0.2 s after the scene starts, and the scene is lengthened to hold it. It is never cut or stretched.
- Two-pass loudness: -14 LUFS with a voice, -20 LUFS for `music_only`. Music is lowered under speech.
- Whisper gives word times if installed; otherwise they are estimated inside each scene's speech.
- Subtitles without burning in keep the video stream untouched. Libass runs inside `build/` so that special characters in the path do no harm, with the bundled fonts.

## 9. Quality check

`deliver_qa.py` fails for: a missing or changed approval; a video, voice or subtitle file that is older than its content; text cards that were not accepted; `TODO`, `TBD` or `UNVERIFIED`; wrong codec, size, frame rate, length or pixel shape; silent, cut-off or missing sound; loudness far from the target; missing subtitle files; unreadable text contrast. It warns about smaller things and writes `build/contact_sheet_final.jpg`, which has every scene. On a pass it writes `output/credits.md`.

## 10. Extending

**A real model.** `assets/anatomy/<name>/` holds `model.glb` (millimetres, one mesh for each structure) and `model.json` (source, licence, changes, names, landmarks, usual section, review). Both are written by `tools/build_anatomy_library.py` from the original downloads, so every correction is on record and can be repeated: add a function for the organ and run `python3 tools/build_anatomy_library.py --sources <folder> --only <name>`. It needs numpy, scipy and fast-simplification; the skill itself does not. Only public domain, CC0 and CC BY sources are accepted. Compare names with an atlas, because sources contain errors. A review belongs to one exact file (SHA-256) and lapses when it changes.

**A schematic organ.** Add a builder to `presets.mjs` and to `PRESETS`: solids with a name and colour, and `landmarks` for places that are not a part of their own. Add the name to `ORGAN_PRESETS` in `storyboard_checks.py` and to `anatomy_preset` in the schema. List its structures in `references/mode_3d_anatomy.md`: a live test draws a label to every name in that list. Check all six views and a section against an anatomy atlas, and have a clinician look at them.

**A chart type.** Add it to `GRAPHIC_TYPES` and `check_graphic()` in `storyboard_checks.py`, draw it in `Graphic.tsx`, describe it in `references/mode_motion_graphic.md`, and add an example to `GRAPHICS` in `evals/audit_regression_test.py`.

**A 3D scene of your own.** `<P>/scenes/S01.mjs` with `buildCustomScene`, or `<P>/scenes/S01.py` with `build_scene`; see `references/mode_3d_anatomy.md`.

**A voice.** Add a branch to `synthesize_tts()`, the name to `--tts` in `audio_pipeline.py` and `project_init.py` and to `tts_provider` in the schema, and the key to `API_KEY_VARS` in `skill_ops.py`, `setup.sh` and `setup.ps1`. Raise an error for an empty or cut-off answer.

**A media source.** Add a function to `asset_fetch.py` that uses `download_url()` and `append_license_log()`.

**A glossary or theme.** Add `templates/glossaries/<specialty>.json` or `templates/brands/<id>.json`. No code is needed. Check contrast with `brand_kit.py preview`.

**A kind of visual.** Add the mode to the schema, `validate_project_basic()`, `project_init.py`, a check in `storyboard_checks.py`, a branch in `render_scene()`, and a `references/mode_<name>.md`.

## 11. Tests and release

```bash
python3 scripts/skill_ops.py --test --quiet           # both suites, without the engines that are not installed
python3 scripts/skill_ops.py --test --live-engines    # also needs Remotion, Three.js and Blender
```

- `evals/workflow_smoke_test.py`: whole projects from start to QA.
- `evals/audit_regression_test.py`: one check for each problem found in the audit; `--live` draws every label of every organ and real model, and every chart; `--only <text>` runs some.
- `evals/trigger_evals.json`: prompts that should and should not start the skill.

Not tested automatically: paid services, graphics cards, Windows and macOS, CapCut, and the medicine.

Before a release: run both suites with live engines, set the same version in `VERSION`, `SKILL.md`, `CHANGELOG.md`, `README.md`, `docs/` and the engine `package.json` files, commit no `node_modules`, projects or keys, then tag it.
