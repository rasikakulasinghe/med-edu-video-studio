# Changelog

All notable changes to `med-edu-video-studio` are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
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
  - **Optimized Stage Order:** Silent `--doctor` preflight, Two-Tier Smart Intake with Turn-1 Fast-Track (asks max 1–3 missing essentials and auto-infers Tier-2 defaults), workspace `project_init.py` deferred until after Gate 1 selection (with optional `--level` audience flag), and TTS synthesis deferred until after Gate 2 approval so clinical edits never waste TTS calls.
  - **Clickable Multiple-Choice Card UX (`SKILL.md`, `references/intake_and_ideas.md`, `references/storyboard_and_review.md`):** Mandated interactive multiple-choice cards (`ask_question`) for all user input steps (Stage 1 intake, Gate 1 pick, Gate 2 approval/edits, Stage 6 next action) with **one requirement per tab** (e.g., separate Aspect Ratio `16:9`/`9:16`, Duration, and Visual Mode tabs), **`(Recommended)` always first**, and **custom write-in input always last**, paired with 1-line Spec Banners, 5 compact Gate 1 cards, and Gate 2 Clinical Fact Diffs.
  - **Automated Pacing & Slide-Density Guardrails (`lint_storyboard_pedagogy`):** Automatically flags rushed (`> 165 WPM`) or slow (`< 95 WPM`) narrated scenes, overly dense silent scenes (`> 190 WPM`), cluttered slides (`> 18` on-screen words or `> 4` callouts) in `storyboard.md`, `storyboard_build.py` stdout, and `skill_ops.py --qa`.

### Fixed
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
