# Changelog

All notable changes to `med-edu-video-studio` are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [v0.4.0] — 2026-12-30

Fewer surprises: the app asks before each decision, and nothing on screen is cut, lost or mislabelled in silence. Projects made with v0.3.0 are drawn and approved once more.

### Asking and approving
- **Question cards** for every setting, in two short cards with a recommended choice, and a third for a computer voice. "You decide" skips them. The project records who decided what, and the storyboard lists settings that nobody asked about.
- **Gate 1 is enforced:** a storyboard cannot be approved without a recorded idea (`--idea`).
- **Gate 2 needs real previews** of the present version of every scene. `--without-previews` is for the user's explicit yes.
- **`storyboard_sheet_1.jpg`** shows all previews together, for a phone and for fewer tokens. The review page has "Approve all scenes", shows spoken and on-screen words apart, and its copied notes no longer say "APPROVED" for scenes nobody looked at.
- **`output/credits.md`** lists sources, licences, and what is schematic or not reviewed.
- Defaults are now the documented ones: silent and without subtitles. A recording that you give is used instead of being dropped.

### Documentation
- All guides follow the new steps. The user guide lists the less common options, and what to do when an update is refused after a model was signed off.

### Fixed: pictures
- Text was cut with "…" when it did not fit. Now the check says what to shorten.
- `on_screen_text` was never drawn in 3D, image and footage clips. It now appears under the title.
- In vertical and square 3D clips, pointers ran across other labels. Labels are sorted and pointers go around them.
- A label whose structure was cut away or out of view stood there without a word. It is now reported at preview, approval and QA; a label on a hidden structure is an error.
- A section plane in front of or behind the model left it whole, or removed it, without a word. It is now an error that gives the usable range.
- Captions break into lines of similar length instead of leaving one word for the last one.
- Charts: values outside the axis and bars that did not start at 0 are refused; long legends, large numbers and the text on arrows wrap instead of leaving the picture.

### Fixed: working
- A stopped or failed batch lost every finished 3D scene, and scenes replaced with `--force` could stay marked as finished. Each scene is now recorded when it is ready, with the time left.
- Consent to a plain text card no longer carries over to a changed scene.
- Unchanged previews, voice parts, word timings and voice models are reused.
- Downloads: only public domain, CC0 and CC BY without asking; files with the same name are not overwritten; STL models no longer share one material file; DICOM, HEIC, PDF, PowerPoint and SVG files get a useful message.
- Wrong types in `storyboard.json` give a clear message instead of a Python error. A misspelt field whose words would be missing from the clip is an error.
- The same warning about several scenes is said once, and only by the storyboard and the quality check.
- Motion graphics use an installed browser when their own cannot be downloaded, and `--install` adds one when there is none.

## [v0.3.0] — 2026-12-30

Real anatomical models, every problem of the deep audit fixed, and rewritten guides.

### Real anatomical models
- **Five models from human bodies:** heart, left kidney, liver with biliary tree, lungs and brain, with more than 500 named structures. All are CC BY 4.0; source, licence and every change are recorded in `assets/anatomy`.
- **New scene fields:** `anatomy_model`, `hide_structures`, `see_through_structures`. Sections show true cut faces, and the scale bar works without `model_units`.
- **`scripts/anatomy_library.py`** lists and finds structure names, and records a clinician's review. A clip says that a model is not reviewed until then.
- **Errors in the sources corrected**, among them exchanged left and right sides, a misnamed coronary branch and liver segment VII.
- **Fixed:** in a batch, labels of the previous 3D scene could stay on the next one.

### Fixed after the deep audit
Projects made with an earlier version need one new approval, and the quality check is stricter.

- **Approval:** it now belongs to the exact words, pictures and labels. A later change reopens it, no voice is made before it, and `UNVERIFIED` blocks it.
- **Words:** the glossary no longer replaces words (it could turn one medical term into another). It corrects letter case, lists doubtful words, and converts British or American spelling on request.
- **Voice:** made for each scene from the approved narration. Scenes are lengthened to fit, so speech is not cut off. Silent or cut-off speech is an error. `music_only` is new.
- **3D anatomy:** the organ is never guessed. Eight organs were redrawn as solid models with chambers, valves, walls and vessels, true views, filled sections, a heart that beats in phase, and labels that point to the structure. The scale bar is measured. `pulse` is refused for organs that do not beat.
- **Blender:** draws only a real model, uses the same axes as Three.js (this changes `model_rotation`), and works with 4.5 and 5.x.
- **Motion graphics:** charts, loops, bar charts, pathways, algorithms and tables. Text that does not fit stops the render.
- **Pictures and clips:** no cropping, no compulsory zoom, labels and sources are drawn, short clips hold their last frame.
- **Joining:** motion graphics are written in the colour format that editors expect, with one keyframe a second; scenes from different engines are joined with correct timing; `fade_edges` works with every engine.
- **Quality check:** fails for text cards that were not accepted, out-of-date parts, silent sound and wrong length.
- **Fonts:** Noto Sans is bundled, including Sinhala, Tamil and medical symbols.
- **Claude and Antigravity:** question cards keep to the limits of both apps, install folders are given for both, and `SKILL.md` is about half as long.
- **Tests:** `evals/audit_regression_test.py` has a check for each problem.

### Added
- **3D Anatomical Accuracy Controls, `.obj`/`.mtl` Loader & Custom Scene Hooks (`engine/threejs-anatomy/`, `engine/blender-anatomy/`, `templates/project_schema.json`, `references/mode_3d_anatomy.md`):**
  - Made 3D cutaway planes and pulsatile scaling strictly **opt-in** per scene (`cutaway: {enabled, axis, start, end, target_meshes}` and `motion: "orbit"|"static"|"pulse"|"turntable"`) so imported real anatomical meshes are never blindly sliced or rhythmically deformed.
  - Added anatomical camera viewpoints (`camera.view`: `anterior`, `posterior`, `left_lateral`, `right_lateral`, `superior`, `inferior`, `oblique`), `model_rotation` `[rx, ry, rz]`, `preserve_scale`/`scale_factor`, on-screen `scale_bar`, clinical `callouts` HUD, `citation_tag`, and an explicit `SCHEMATIC 3D MODEL (NOT DIAGNOSTIC MESH)` disclosure badge for procedural presets.
  - Added Three.js `OBJLoader` + `MTLLoader` support, automatic companion staging (`.bin`, `.mtl`, textures) for `.gltf`/`.obj` in `asset_fetch.py`, upgraded schematic organ geometry (chambers, aortic branches, biliary/portal triad, Circle of Willis, renal pyramids/calyces, 3R/2L lung lobes), and per-scene custom code hooks (`<P>/scenes/<SXX>.mjs` for Three.js and `<P>/scenes/<SXX>.py` for Blender).
- **Music/SFX Mixing, Multi-Word Glossary Lock & Token-Efficient CLI Modes (`scripts/audio_master.py`, `scripts/project_init.py`, `scripts/clinical_glossary.py`, `scripts/skill_ops.py`):**
  - Wired `background_music` (`none`/`ambient_bed`/`custom` via `--music-file`) and `event_sfx` (`none`/`visual_only`/`subtle_clinical`/`custom` via `--sfx-file`) in `audio_master.py`, plus explicit narration-truncation warnings when `voice.wav` exceeds total scene duration.
  - Added multi-word clinical phrase locking (`Terminologia Anatomica`, `PAS stain`), 2-letter clinical acronym extraction (`MI`, `AF`, `CT`), expanded anatomical/clinical antonym protection (`systolic`/`diastolic`, `anterior`/`posterior`, `medial`/`lateral`, `agonist`/`antagonist`, `benign`/`malignant`), and abbreviation-safe TTS sentence chunking (`Dr.`, `vs.`, `Fig.`).
  - Added `--compact` token-efficient JSON output for `--doctor`, `--status`, and `--glossaries` (used by Stage 0 silent preflight) and `--quiet` concise summary output for `--test`.
- **Unified Skill Operation CLI & Fast-Path Parameters (`scripts/skill_ops.py`, `SKILL.md`):** Added cross-platform skill operation flags that bypass Stages 1–6:
  - **Maintenance & Diagnostics:** `--doctor` (deep codec/libass/engine/Python/font/hardware/disk/API-key diagnostics with OS remediation), `--update` (safe git fast-forward updater with dirty-tree guard, `--force` autostash, conditional `npm install`, and non-git GitHub version check), `--install`, `--version`, `--help`.
  - **Project Lifecycle:** `--status <P>` (token-efficient stage/gate/scene-freshness dashboard), `--resume <P>` (Gate-2-enforced checkpoint continuation through QA), `--clean <P>` (safe intermediate build cleaner preserving assets, scripts & output), `--qa <P>` (pre-render structural/WCAG/pedagogy/clinical audit + `deliver_qa.py` wrapper).
  - **Verification & Catalogs:** `--test` (`--live-engines`), `--brands`, `--glossaries` (`--specialty`), `--presets`.
  - **Composable Modifiers & Offline Guard:** `--json`, `--dry-run`, `--offline` (propagating `MED_EDU_OFFLINE=1` enforced by `asset_fetch.py` and `audio_pipeline.py`), `--force`, `--all`.
- **CapCut-Ready Medical Clip Studio & Full 9-Requirement Intake (`SKILL.md`, `references/intake_and_ideas.md`, `scripts/project_init.py`, `templates/project_schema.json`, `scripts/common.py`, `scripts/skill_ops.py`):**
  - **Modular CapCut-Ready Clip Goal:** Positioned every output as a medically accurate video clip/section grounded in user references, ready to assemble on a CapCut timeline (clean CFR H.264 High `yuv420p` BT.709 `SAR 1:1` 1s-GOP `+faststart` MP4, `48 kHz` stereo AAC-LC audio or clean silent track, optional CapCut `.srt` captions, and separate `build/voice.wav` stem).
  - **Clean CapCut Join Seams & Automated Verification (`scripts/render_orchestrator.py`, `scripts/audio_master.py`, `scripts/deliver_qa.py`, `engine/threejs-anatomy/render_3d.mjs`, `engine/blender-anatomy/render_anatomy.py`):** Removed forced dip-to-black edge fades by default (opt-in via `scene.fade_edges: true`) so clips join cleanly in CapCut without black flashes, unified CapCut-safe encoding across all 4 engines, and added automated `CapCut Join: PASS` verification (H.264, `yuv420p`, `SAR 1:1`, CFR, `48 kHz` stereo AAC) in `deliver_qa.py`.
  - **Capture-Provided & Ask-Remaining 9-Requirement Intake:** Captures any parameters mentioned in the user's prompt and asks all remaining specs via one-requirement-per-tab clickable cards (`(Recommended)` first, custom write-in last): Duration, Aspect Ratio (`16:9`/`9:16`/`1:1`), Resolution (`720p`/`1080p`/`4K`), Scene Type, Colour Theme & Style, Voiceover, Background Music, Event Animation & Action Sounds (SFX), and Reference Attachments.
  - **CLI & Schema Support:** Added `--resolution` (`720p`/`1080p`/`4k`), `1:1` square aspect ratio, `--scene-style`, `--bg-music`, `--sfx`, and repeatable `--reference-file` staging (`assets/references/`) to `project_init.py`, `project_schema.json`, `common.py`, and `skill_ops.py --presets`.
- **Streamlined Interactive Workflow & Pedagogical Quality Linter (`SKILL.md`, `references/`, `scripts/common.py`, `scripts/storyboard_build.py`, `scripts/project_init.py`):**
  - **Optimized Stage Order:** Silent `--doctor --compact --json` preflight, deferred workspace `project_init.py` until after Gate 1 selection (with optional `--level` audience flag), and deferred AI TTS synthesis until after Gate 2 approval so clinical edits never waste TTS calls.
  - **Clickable Multiple-Choice Card UX (`SKILL.md`, `references/intake_and_ideas.md`, `references/storyboard_and_review.md`):** Mandated interactive multiple-choice cards (`ask_question`) for all user input steps (Stage 1 9-requirement intake, Gate 1 pick, Gate 2 approval/edits, Stage 6 next action) with **one requirement per tab**, **`(Recommended)` always first**, and **custom write-in input always last**, paired with 1-line Spec Banners, 5 compact Gate 1 clip concepts, and Gate 2 Clinical Fact Diffs.
  - **Automated Pacing & Slide-Density Guardrails (`lint_storyboard_pedagogy`):** Automatically flags rushed (`> 165 WPM`) or slow (`< 95 WPM`) narrated scenes, overly dense silent scenes (`> 190 WPM`), cluttered slides (`> 18` on-screen words or `> 4` callouts) in `storyboard.md`, `storyboard_build.py` stdout, and `skill_ops.py --qa`.

### Fixed
- **Security Hardening (`templates/storyboard_viewer.html`, `engine/threejs-anatomy/render_3d.mjs`, `scripts/common.py`, `scripts/asset_fetch.py`, `scripts/audio_pipeline.py`, `scripts/storyboard_build.py`, `scripts/render_orchestrator.py`):**
  - Eliminated DOM XSS in `storyboard_viewer.html` by replacing inline `onclick`/`oninput` interpolation with `data-*` delegated event listeners and strict `data:image/` URI validation.
  - Hardened `render_3d.mjs`'s ephemeral localhost server with a per-run 128-bit random URL token (`403` on missing token), `fs.realpathSync()` symlink traversal containment, and safe `decodeURIComponent` error handling (`400`).
  - Added strict workspace path containment (`resolve_safe_subpath`) for `preview_image`/`chunk_path`, strict brand-kit ID allowlisting (`find_brand_kit`), palette hex sanitization before FFmpeg filters (`normalize_hex_color`), `https://`-only + byte-cap enforcement in `asset_fetch.py`, ElevenLabs `voice_id` validation, `MED_EDU_OFFLINE=1` enforcement inside Whisper loading, and heuristic PHI de-identification warnings before cloud uploads.
- **Performance & Rendering Optimizations (`scripts/render_orchestrator.py`, `engine/threejs-anatomy/render_3d.mjs`, `scripts/deliver_qa.py`):**
  - Deferred Remotion bundling until after Gate 2 approval and cache filtering (eliminating wasted bundles on blocked/cached runs), silenced noisy `npm notice` spam, batched multi-scene Three.js renders into a single Chromium session (and removed redundant 64 MB base64 mesh encoding), added bounded parallel workers (`--workers`) for independent `still_image`/`broll_clip` chunks, and switched `deliver_qa.py` contact sheets to single-pass FFmpeg frame extraction.
- **Scaling, Audio/QA & Edge-Case Fixes (`engine/remotion-template/`, `scripts/subtitle_engine.py`, `scripts/storyboard_build.py`, `scripts/skill_ops.py`, `scripts/deliver_qa.py`, `scripts/setup.sh`, `scripts/setup.ps1`):**
  - Added proportional resolution scaling across `720p`, `1080p`, `4K`, and `1:1` square formats (including `MedicalSceneSquare`, `720×720` previews, scaled Pillow cards, and scaled ASS captions).
  - Fixed `skill_ops.py --clean` to remove `concat_list.txt`, fixed `--resume` to detect missing `build/voice.wav` and stale subtitles/master after narration-only edits, added detached-HEAD guard to `--update`, added Windows standard-path Chrome/Edge detection, fixed `deliver_qa.py` to display actual probed audio format in `CapCut Join`, prevented duplicate reference/asset filename overwrites (`unique_dest_path`), configured UTF-8 stdio for Windows Unicode output, and added required Pillow (`PIL`) checks to `setup.sh`/`setup.ps1`.
- **Windows Subprocess Resolution (`scripts/render_orchestrator.py`):** Resolved `npx`/`npx.cmd`, `node`/`node.exe`, and `blender`/`blender.exe` paths via `which_any()` before passing them to `subprocess.run()`, fixing `FileNotFoundError: [WinError 2]` during Remotion bundling/rendering and 3D dispatch on Windows.
- **Three.js ES Module Import Map (`engine/threejs-anatomy/anatomy_viewer.html`):** Added an inline `<script type="importmap">` mapping `"three"` and `"three/addons/"` to local `node_modules/three/` paths so `GLTFLoader` resolves bare module specifiers cleanly without external CDN access.
- **Three.js Local HTTP Server, Browser Fallback & Clean Exit (`engine/threejs-anatomy/render_3d.mjs`):** Served `anatomy_viewer.html`, `node_modules/`, and staged project meshes over an ephemeral `127.0.0.1` HTTP server (avoiding `file://` ES module/CORS restrictions), added automatic Playwright launch fallback to system `channel: "chrome"` and `channel: "msedge"` when Playwright's pinned `chromium_headless_shell` binary is absent, and bounded `browser.close()` with a 5 s timeout + `server.closeAllConnections()` so Node exits reliably on Windows after heavy WebGL renders.

## [v0.2.0] — 2026-12-29

Major stability, clinical safety, rendering performance, engine parity, and LLM token-efficiency release.

### Added
- **Gate 2 Mode-Specific Preview Rendering (`--preview`):** `render_orchestrator.py <P> --preview` generates real per-scene preview stills (`build/previews/SXX.png`) prior to Gate 2 approval across all 4 modes (Remotion `--still`, Three.js / Blender `--still`, B-roll keyframes, and branded Pillow previews).
- **8 Procedural 3D Anatomical Organ Presets (`engine/threejs-anatomy/`):** Built-in procedural WebGL models for `heart`, `vessel`, `biliary`, `brain`, `kidney`/`nephron`, `lung`, `synapse`/`neuron`, and `cell` (selectable via `scene.anatomy_preset` or inferred automatically from clinical metadata).
- **Expanded Media Providers (`scripts/asset_fetch.py`):** Added live CLI integrations for **Pixabay** (stills & B-roll via `PIXABAY_API_KEY`), **Runway Gen-4 Turbo** (`RUNWAY_API_KEY`, text-to-video & image-to-video), and **Kling AI** (`KLING_API_KEY`) with automatic attribution logging in `assets_license.md`.
- **Whisper Word-Aligned & Weighted Subtitles (`scripts/subtitle_engine.py`):** Consumes Whisper word timestamps from `build/words.json` when available, falls back to character-weighted cue pacing, and guarantees strictly monotonic, non-overlapping cue spans.
- **Expanded Automated QA Gate (`scripts/deliver_qa.py`):** Added burned-in `.ass` verification, FPS drift checks, WCAG graphical accent contrast (`>= 3.0:1`), and unresolved `TODO`/`UNVERIFIED`/`TBD` marker audits on `clinical_facts.md` and `assets_license.md`.
- **Expanded Regression & End-to-End Smoke Suite (`evals/workflow_smoke_test.py`):** Covers all 4 visual modes, `--preview`, clinical glossary polarity safety & acronym lock, edit-after-render cache invalidation, relative asset hash invalidation, subtitle non-overlap, apostrophe/special-character project paths, HTML/`</script>` escaping, provider wiring, and optional live Remotion/Three.js/Blender verification (`--require-live-engines`).

### Changed & Optimized (Performance & Token Efficiency)
- **Single-Pass Lossless Mastering (`scripts/audio_master.py`):** Eliminated double full-video H.264 re-encoding; streams directly from the concat demuxer with `-c:v copy` when subtitles are not burned in and single-pass `-preset fast` when burning ASS captions.
- **Accurate 2-Pass `-14 LUFS` Audio Mastering (`scripts/audio_master.py`):** Upgraded `loudnorm` to two-pass linear normalization with `amix normalize=0` and `apad` silence padding so short and long videos hit `-14.0 ± 2.0 LUFS` without truncating video frames.
- **Faster FFmpeg & Remotion Rendering (`scripts/render_orchestrator.py`):** Removed redundant `-loop 1` input looping into `zoompan` (switching to smooth progress-based zoom across any FPS/duration + `-preset fast` + `setsar=1`), and added bundle-once Remotion compilation (`npx remotion bundle`) across multi-scene renders.
- **Zero-Disk-I/O Three.js Frame Piping (`engine/threejs-anatomy/render_3d.mjs`):** Streams PNG frames directly into FFmpeg `stdin` (`image2pipe`) instead of writing/reading hundreds of temp PNGs per scene.
- **Long-Lecture TTS Chunking (`scripts/audio_pipeline.py`):** Automatically splits long medical scripts (>3,500 chars) on sentence boundaries for Gemini & ElevenLabs TTS, normalizes Kokoro 24 kHz output to 48 kHz mono, and sends Gemini keys via the `x-goog-api-key` header instead of URL query parameters.
- **Streaming Atomic Asset Downloads (`scripts/asset_fetch.py`):** Streams remote files via `shutil.copyfileobj` to a PID-scoped `.tmp` file before atomic rename to prevent OOM on large B-roll videos.
- **O(1) Amortized Glossary Matching (`scripts/clinical_glossary.py`):** Added length-bucket pre-filtering, first-character gating, and per-word memoization.
- **>40% LLM Token-Burn Reduction (`SKILL.md`, `references/`, `scripts/storyboard_build.py`, `scripts/setup.sh`):**
  - Compressed `SKILL.md` from 203 lines (~13.7 KB) to 107 lines (~8.0 KB) and shortened the always-loaded frontmatter `description` by ~40% without dropping rules or CLI commands.
  - Added explicit **Token Hygiene** guardrails instructing agents never to read base64-heavy `storyboard_viewer.html`, `build/words.json`, or `glossary.json` into LLM context.
  - Compressed embedded previews in `storyboard_viewer.html` to `768px` JPEGs (`q=82`, reducing viewer size by 20–50×) and compacted `setup.sh` & `[SKIP]` orchestrator stdout logs.

### Fixed
- **Clinical Polarity Flip Safety Bug (`scripts/clinical_glossary.py`, `templates/glossaries/core_clinical.json`):** Prevented fuzzy matching from flipping clinically opposite prefixes (e.g., `hypokalemia` → `hyperkalemia`, `hypernatremia` → `hyponatremia`, `afferent` → `efferent`, `abduction` → `adduction`) or valid grammatical inflections (`ischemic` → `ischemia`), and enabled exact case-locking for 3–6 char clinical acronyms (`HFrEF`, `STEMI`, `CYP3A4`).
- **Scene-Edit Cache Poisoning (`scripts/storyboard_build.py`, `scripts/render_orchestrator.py`, `scripts/common.py`):** Separated `rendered_hash` from `content_hash` and resolved relative `asset_path` + `brand.json` against `project_dir` so editing a scene or replacing an asset in-place reliably invalidates cached chunks.
- **Three.js Local `.glb` CORS & Path Bugs (`engine/threejs-anatomy/`):** Fixed `file://` URL encoding via `pathToFileURL()`, added `--allow-file-access-from-files` + `ArrayBuffer` `.glb` loading, applied brand palette colors, and guaranteed Chromium shutdown in `try/finally`.
- **Blender Headless & Multi-Version Compatibility (`engine/blender-anatomy/render_anatomy.py`):** Fixed `BLENDER_EEVEE_NEXT` crashes on Blender 3.x–4.1/5.x and headless Linux by dynamically selecting valid render engines (defaulting to headless Cycles-CPU) and normalizing/centering imported millimeter-scale anatomical meshes.
- **Remotion Props, Vertical Aspect & Light Theme (`engine/remotion-template/`):** Aligned `MedicalSceneProps` with `render_orchestrator.py`, added `calculateMetadata` dynamic duration/aspect sizing, made callout reveal timing FPS-independent, and passed `surfaceAltColor`/`gridColor` for light brand kits (`academic-journal-light`).
- **HTML / Clinical Inequality Escaping (`templates/storyboard_viewer.html`, `scripts/storyboard_build.py`):** HTML-escaped all rendered scene text (so clinical comparisons like `AVA < 1.0 cm²` or `LVP > 180 mmHg` never break markup), escaped `</` in JSON payloads, escaped `|` in Markdown tables, and added a clipboard fallback.
- **Special Characters in Project Paths (`scripts/audio_master.py`, `scripts/common.py`):** Escaped apostrophes in FFmpeg concat lists and executed `ass=captions_burned.ass` with `cwd=build/` so project folders containing quotes, colons, brackets, or spaces master reliably.
- **HD Fallback Typography (`scripts/common.py`, `scripts/brand_kit.py`, `scripts/storyboard_build.py`, `scripts/render_orchestrator.py`, `scripts/deliver_qa.py`):** Replaced Pillow's tiny 10px default bitmap font with cached cross-platform TrueType sans-serif rendering.
- **CLI Validation & Error Handling:** Validated hex colors, `--duration` bounds, `--scenes` IDs, `--file`/`--download-index`, `SameFileError`, Pexels `width: null`, Runway empty outputs, Wikimedia HTML/non-raster filtering, Whisper empty-word outputs, short-clip contact-sheet seeks, and aligned `setup.sh`/`setup.ps1` so `node`/`npm` are optional for core local modes.

---

## [v0.1.0] — 2026-12-28

Initial release of **Medical Education Video Studio (`med-edu-video-studio`)**, a standalone Antigravity / Open Agent Skill for producing postgraduate-level medical educational videos.

### Added
- **Core Orchestrator & Progressive Disclosure (`SKILL.md`, `references/`):**
  - Two mandatory human-in-the-loop stop gates: **Gate 1** (Adaptive Idea Suggestions: 5–10 clinical concepts if no script, or 3–5 visual/pedagogical treatments if script/audio is supplied) and **Gate 2** (Interactive Text + Image Storyboard Preview before any final MP4 render).
  - Flexible intake matrix accepting script + audio, script only, audio only, or bare clinical topic + duration.
  - User-first clinical accuracy policy with evidence fallback (`clinical_facts.md`, *Terminologia Anatomica* & INN drug nomenclature).
- **4 Specialized Visual Modes (single mode locked per video):**
  - `motion_graphic` — Remotion React/TypeScript clinical scene template + deterministic Pillow/FFmpeg animated motion-card fallback.
  - `still_image` — User slides/radiology/histology, NIH Open-i, Wikimedia Commons, or AI medical art with Ken Burns motion and aspect-preserving padding.
  - `broll_clip` — User clinical clips, Pexels/Pixabay free stock, or optional AI video APIs with frame-rate/aspect normalization and attribution logging (`assets_license.md`).
  - `3d_anatomy` — User-selectable combination of open anatomical glTF/GLB meshes (`BodyParts3D`, `Z-Anatomy`, `NIH 3D`), procedural Three.js/WebGL (`engine/threejs-anatomy/`), and Blender Python (`engine/blender-anatomy/`).
- **Audio, Subtitles & Medical Branding:**
  - Full sound matrix: `silent`, `narration_only`, and `narration_sfx_music` (sidechain-ducked clinical ambient bed mastered to `-14 LUFS`), plus user audio ingestion and optional Kokoro / Gemini / ElevenLabs TTS.
  - Glossary-locked subtitles (`off`, `burned_in`, `soft_srt_vtt`, `both`) backed by 6 pluggable postgraduate medical specialty glossaries (`templates/glossaries/`).
  - Reusable Medical Brand Kits (`scripts/brand_kit.py`) with 3 built-in WCAG-checked clinical presets (`clinical-dark-studio`, `academic-journal-light`, `surgical-high-contrast`).
- **Resumable Execution, QA Gate & Evaluations:**
  - Scene-level `project.json` state machine (`templates/project_schema.json`) with SHA-256 content hashing (`scripts/render_orchestrator.py`) for crash recovery and single-scene re-renders.
  - Interactive self-contained HTML Storyboard Viewer (`templates/storyboard_viewer.html` + `scripts/storyboard_build.py`).
  - Automated pre-delivery QA gate (`scripts/deliver_qa.py`) verifying resolution, duration sync, audio stream / LUFS loudness, subtitles, WCAG contrast, dark-frame detection, and contact-sheet generation.
  - Cross-platform preflight scripts (`scripts/setup.sh`, `scripts/setup.ps1`) and end-to-end automated smoke tests (`evals/workflow_smoke_test.py`, `evals/trigger_evals.json`).
- **Documentation:**
  - Complete User Guide (`docs/USER_GUIDE.md`) with setup instructions and postgraduate medical workflow examples.
  - Complete Developer Architecture & Extension Guide (`docs/ARCHITECTURE.md`).
