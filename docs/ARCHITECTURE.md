# Architecture & Developer Extension Guide — `med-edu-video-studio` (`v0.2.0`)

This document is the technical reference for developers maintaining, debugging, or extending `med-edu-video-studio`. It explains the skill's layered architecture, progressive-disclosure token budget, state machine, `content_hash`/`rendered_hash` caching mechanics, audio/video pipelines, QA invariants, and exact extension points for adding new features.

---

## Table of Contents

1. [Design Principles & Layered Architecture](#1-design-principles--layered-architecture)
2. [Directory Layout & Responsibilities](#2-directory-layout--responsibilities)
3. [Progressive Disclosure & Token-Hygiene Strategy](#3-progressive-disclosure--token-hygiene-strategy)
4. [Project Workspace & State Machine (`project.json`)](#4-project-workspace--state-machine-projectjson)
5. [Incremental Rendering & SHA-256 Scene Caching](#5-incremental-rendering--sha-256-scene-caching)
6. [Module-by-Module Technical Contracts](#6-module-by-module-technical-contracts)
7. [Rendering Engine Adapters (`engine/`)](#7-rendering-engine-adapters-engine)
8. [Audio DSP & Subtitle Compositing Pipeline](#8-audio-dsp--subtitle-compositing-pipeline)
9. [Automated Quality Gate (`deliver_qa.py`)](#9-automated-quality-gate-deliver_qapy)
10. [Developer Extension Guides (Adding New Features)](#10-developer-extension-guides-adding-new-features)
    - [A. Adding a New Visual Mode](#a-adding-a-new-visual-mode)
    - [B. Adding a New 3D Engine or Custom Anatomical Preset](#b-adding-a-new-3d-engine-or-custom-anatomical-preset)
    - [C. Adding a New TTS Provider or AI Media API](#c-adding-a-new-tts-provider-or-ai-media-api)
    - [D. Adding a New Medical Specialty Glossary or Brand Kit](#d-adding-a-new-medical-specialty-glossary-or-brand-kit)
    - [E. Extending Automated QA & Trigger Evals](#e-extending-automated-qa--trigger-evals)
11. [Testing, Versioning & Release Checklist](#11-testing-versioning--release-checklist)

---

## 1. Design Principles & Layered Architecture

`med-edu-video-studio` is designed around four core architectural constraints:

1. **Zero-Dependency Python Core:** Every script in `scripts/` relies solely on the Python 3.10+ standard library plus `Pillow` (`PIL`) for raster previews/TrueType cards/contact sheets and `ffmpeg`/`ffprobe`. Node.js (`remotion`, `three`/`playwright`) and `blender` are strictly optional runtime accelerators.
2. **Strict Separation of Skill vs Project Workspace:** The skill directory (`SKILL_ROOT`) is treated as **read-only code + templates**. All mutable project state, assets, intermediate chunks, and outputs live in a separate user project workspace (`<workdir>/<slug>/`).
3. **Deterministic Scene-Level Resumability:** Long postgraduate medical lectures (up to 15+ minutes) must survive crashes and allow single-scene revisions without re-rendering untouched scenes. Every scene renders to an independent chunk (`build/chunks/SXX.mp4`) validated against `rendered_hash`.
4. **Hard Human-in-the-Loop Clinical Gates:** Clinical accuracy cannot be blindly automated. Gate 1 (Idea/Treatment Selection) and Gate 2 (Text + Image Storyboard Approval) are enforced procedurally, with Gate 2 enforced in code inside `render_orchestrator.py` (while still permitting `--preview` frame generation prior to approval).

```mermaid
flowchart TB
    subgraph AgentLayer["Layer 1: Agent Orchestration (Progressive Disclosure)"]
        SKILL["SKILL.md (~122 lines, fast-path ops + token-hygiene rules)"]
        REFS["references/*.md (loaded once on demand by Stage/Mode)"]
        OPS["skill_ops.py (--doctor, --update, --install, --status, --resume, --clean, --qa, --test, catalogs)"]
    end

    subgraph StateLayer["Layer 2: Deterministic State & Clinical Spine (scripts/)"]
        INIT["project_init.py + project_schema.json"]
        GLOSS["clinical_glossary.py (polarity-safe) + templates/glossaries/"]
        BRAND["brand_kit.py + templates/brands/"]
        AUDIO["audio_pipeline.py (48kHz voice.wav + words.json)"]
        ASSET["asset_fetch.py (Open-i, Wikimedia, Pexels, Pixabay, Runway, Kling, NIH 3D)"]
        SB["storyboard_build.py + HTML-escaped storyboard_viewer.html"]
    end

    subgraph RenderLayer["Layer 3: Resumable Mode Dispatch & Engines"]
        ORCH["render_orchestrator.py (--preview, Gate 2 guard, rendered_hash cache)"]
        E_REM["engine/remotion-template/ (Bundle-once Motion Graphic)"]
        E_STILL["FFmpeg Progress Ken Burns + Pad (Still Image / B-Roll)"]
        E_3JS["engine/threejs-anatomy/ (Open glTF + 8 Procedural Presets -> stdin FFmpeg)"]
        E_BPY["engine/blender-anatomy/ (Headless Cycles/EEVEE + Mesh Auto-Scale)"]
    end

    subgraph MasterLayer["Layer 4: Mastering, Subtitles & QA Gate"]
        SUB["subtitle_engine.py (Whisper/weighted .srt, .vtt, .ass)"]
        MAST["audio_master.py (Single-pass copy/burn + 2-pass -14 LUFS)"]
        QA["deliver_qa.py (Resolution, FPS, Duration, LUFS, WCAG, Markers, Contact Sheet)"]
    end

    SKILL --> OPS
    SKILL --> REFS
    SKILL --> INIT & GLOSS & BRAND & AUDIO & ASSET & SB
    SB -- "Gate 2 Approved" --> ORCH
    ORCH --> E_REM & E_STILL & E_3JS & E_BPY
    E_REM & E_STILL & E_3JS & E_BPY --> SUB --> MAST --> QA
```

---

## 2. Directory Layout & Responsibilities

```text
med-edu-video-studio/
├── SKILL.md                          # Primary compact agent entrypoint (~122 lines)
├── README.md                         # Human quickstart & documentation index
├── VERSION                           # SemVer release tag ("0.2.0")
├── CHANGELOG.md                      # Versioned release notes
├── docs/
│   ├── USER_GUIDE.md                 # End-user setup, workflow & postgraduate examples
│   └── ARCHITECTURE.md               # This developer technical reference
├── references/                       # On-demand playbooks (loaded once per stage/mode)
│   ├── intake_and_ideas.md
│   ├── clinical_accuracy_protocol.md
│   ├── branding_and_themes.md
│   ├── storyboard_and_review.md
│   ├── audio_and_subtitles.md
│   ├── mode_motion_graphic.md
│   ├── mode_still_image.md
│   ├── mode_broll_clip.md
│   ├── mode_3d_anatomy.md
│   └── render_and_qa_gate.md
├── scripts/                          # Stateless CLI tools operating on <project_dir>
│   ├── common.py                     # Atomic I/O, scene hash, WCAG 2.2 math, TTF loader, FFmpeg escapers
│   ├── skill_ops.py                  # Unified skill ops CLI (--doctor, --update, --install, --status, --resume, --clean, --qa, --test, --brands, --glossaries, --presets)
│   ├── setup.sh / setup.ps1          # Cross-platform compact preflight & npm engine installer
│   ├── project_init.py               # Workspace & project.json bootstrapper
│   ├── brand_kit.py                  # Brand preset CRUD, hex validation, WCAG audit, TTF PNG preview
│   ├── clinical_glossary.py          # Polarity-safe medical spelling lock & clinical_facts.md audit
│   ├── audio_pipeline.py             # Audio normalization, chunked TTS, Whisper/fallback alignment
│   ├── asset_fetch.py                # Streaming asset downloads, stock/AI providers & attribution log
│   ├── storyboard_build.py           # Preview stills, storyboard.md, compact JPEG-embedded HTML viewer
│   ├── render_orchestrator.py        # --preview, Gate 2 guard, rendered_hash cache, bundle-once Remotion
│   ├── subtitle_engine.py            # Whisper/weighted non-overlapping .srt, .vtt & safe-zone .ass
│   ├── audio_master.py               # Single-pass concat/copy/burn, 2-pass -14 LUFS & sidechain ducking
│   └── deliver_qa.py                 # Automated quality gate & TrueType contact sheet builder
├── engine/                           # Reusable rendering runtime templates
│   ├── remotion-template/            # React/TypeScript Remotion MedicalScene (16:9 + 9:16, light/dark)
│   ├── threejs-anatomy/              # Headless Playwright + Three.js (glTF + 8 presets, stdin FFmpeg pipe)
│   └── blender-anatomy/              # Headless Blender bpy script (glTF/OBJ auto-scale + Cycles fallback)
├── templates/
│   ├── project_schema.json           # JSON Schema Draft 2020-12 for project.json
│   ├── storyboard_viewer.html        # Self-contained HTML-escaped interactive viewer
│   ├── brands/*.json                 # 3 built-in clinical brand kits
│   └── glossaries/*.json             # 6 pluggable medical specialty glossaries
└── evals/
    ├── trigger_evals.json            # Skill activation positive/negative test prompts
    └── workflow_smoke_test.py        # Automated 4-mode + skill_ops + safety/cache/escaping regression test suite
```

---

## 3. Progressive Disclosure & Token-Hygiene Strategy

Following the Antigravity customization spec and `anthropics/skills` best practices:
- **Lean Always-Loaded Metadata:** `SKILL.md`'s YAML frontmatter `description` stays compact (~429 chars) to minimize ambient system-prompt overhead across unrelated conversations, while retaining all clinical/medical trigger keywords validated by `evals/trigger_evals.json`.
- **Lean Runbook (`SKILL.md` ~122 lines) with Fast-Path Ops:** States a fast-path `skill_ops.py` dispatch table (bypassing Stages 1–6 for `--doctor`, `--update`, `--status`, etc.), non-negotiable guardrails, the 6-stage CLI sequence, and a single on-demand reference table without duplicating reference content.
- **Mutually Exclusive Mode Playbooks:** Because each video locks a single visual mode, the agent loads only 1 of the 4 `references/mode_*.md` files per project.
- **Explicit Context Protection (`Rule 6: Token Hygiene`):** Agents are instructed never to read base64-heavy `storyboard_viewer.html`, `build/words.json`, or `glossary.json` into LLM context — inspecting `storyboard.md`, `skill_ops.py --status <P>`, and `build/contact_sheet_final.jpg` instead.
- **Compact Artifacts & Tool Output:** `storyboard_build.py` compresses embedded viewer previews to `768px` JPEGs (`q=82`, reducing HTML size 20–50×), `setup.sh` prints a compact summary, and `render_orchestrator.py` rolls skipped scenes into one summary line.

---

## 4. Project Workspace & State Machine (`project.json`)

Every user project created by `project_init.py` has this canonical folder layout:

```text
<workdir>/<project-slug>/
├── project.json                      # Authoritative state machine (validated vs project_schema.json)
├── brand.json                        # Project-local copy of chosen Brand Kit (hashed for cache invalidation)
├── script.txt                        # Master spoken / on-screen clinical script
├── glossary.json                     # Locked medical terms for polarity-safe spelling enforcement
├── clinical_facts.md                 # Provenance log for user vs supplemental medical claims
├── assets_license.md                 # License & attribution table for all external assets
├── storyboard.json                   # Authoritative scene array (edited during Gate 2)
├── storyboard.md                     # Generated Markdown table preview (pipe-escaped)
├── storyboard_viewer.html            # Self-contained HTML-escaped interactive viewer (compact JPEG stills)
├── assets/                           # stills/, broll/, meshes/, audio/
├── scenes/                           # Optional custom per-scene code overrides
├── build/                            # previews/, chunks/SXX.mp4, stems/, voice.wav, words.json, captions_burned.ass, contact_sheet_final.jpg
└── output/                           # final.mp4, subtitles.srt, subtitles.vtt
```

### State Machine Transitions (`project.stage`)

```mermaid
stateDiagram-v2
    [*] --> initialized: project_init.py
    initialized --> ideas_pitched: Stage 2 (Agent)
    ideas_pitched --> idea_selected: Gate 1 Approved
    idea_selected --> storyboard_ready: storyboard_build.py
    storyboard_ready --> storyboard_ready: Per-scene edits (--preview)
    storyboard_ready --> storyboard_approved: storyboard_build.py --approve
    storyboard_approved --> rendering: render_orchestrator.py
    rendering --> rendered: All chunks rendered
    rendered --> mastered: audio_master.py
    mastered --> qa_passed: deliver_qa.py PASS
    qa_passed --> rendering: Single-scene edit (--scenes S0X)
```

### Atomic Persistence
`common.save_json()` writes to a PID-scoped temp file (`.<name>.<pid>.tmp`) and calls `Path.replace()` (with cleanup on error) so an interrupted render or concurrent process never corrupts `project.json` or `storyboard.json`.

---

## 5. Incremental Rendering & SHA-256 Scene Caching

`common.scene_content_hash(scene, project, project_dir)` computes a deterministic 16-character SHA-256 digest over:
- Scene attributes: `scene_id`, `chapter`, `title`, `duration_sec`, `on_screen_text`, `clinical_teaching_point`, `visual_directive`, `engine_override`, `anatomy_preset`, `asset_path`, `callouts`, `citation_tag`
- Project render invariants: `video.mode`, `video.engines_3d`, `aspect_ratio`, `width`, `height`, `fps`, `brand_kit`, `clinical.specialty`, `clinical.show_on_screen_citations`
- Project-local `brand.json` metadata (`st_mtime_ns`, `st_size`) and referenced `asset_path` metadata resolved relative to `project_dir`.

### Dual-Hash Cache Integrity (`content_hash` vs `rendered_hash`)
- `storyboard_build.py` updates `scene["content_hash"]` to the current specification hash. If a previously `"rendered"` scene's `rendered_hash` (or prior `content_hash`) differs from `new_hash`, its `render_status` is reset to `"previewed"`.
- `render_orchestrator.py` only skips `SXX` when `not --force`, `build/chunks/SXX.mp4` exists, `scene["render_status"] == "rendered"`, **and** `scene["rendered_hash"] == new_hash`.
- On render completion, `rendered_hash` and `content_hash` are persisted immediately; on failure, `render_status` is persisted as `"failed"`. `project["stage"]` advances to `"rendered"` only when every scene in `storyboard.json` is `"rendered"`.

---

## 6. Module-by-Module Technical Contracts

| Script | Primary Responsibility | Key Inputs | Key Outputs | Non-Zero Exit Codes |
| :--- | :--- | :--- | :--- | :--- |
| `scripts/common.py` | Atomic PID-safe JSON I/O, `scene_content_hash(scene, project, project_dir)`, WCAG 2.2 `contrast_ratio`, hex validation, cached `load_ttf_font`, FFmpeg path escapers, `detect_hardware`, `validate_project_basic`, `lint_storyboard_pedagogy` | Library module | N/A | N/A |
| `scripts/skill_ops.py` | Fast-path skill operations CLI: `--doctor`, `--update`, `--install`, `--version`, `--status`, `--resume`, `--clean`, `--qa` (includes pedagogy WPM/density lint), `--test`, `--brands`, `--glossaries`, `--presets` + `--json`/`--dry-run`/`--offline`/`--force`/`--all` | Skill flags / `<P>` | Diagnostics, updates, project dashboard/cleanup/QA | `3` blocked by Gate 2 (`--resume`); `2` invalid/offline/dirty block; `1` doctor/QA/update error |
| `scripts/project_init.py` | Validates duration/brand/files, creates workspace dirs, `project.json` (with `--level` audience calibration), `brand.json`, `clinical_facts.md`, `assets_license.md` (with `SameFileError` guard) | CLI flags (`--title`, `--mode`, `--aspect`, `--sound`, `--subtitles`, `--level`, etc.) | Initialized `<P>/` | `2` invalid flags/missing files; `1` schema error |
| `scripts/brand_kit.py` | `list`, `new` (validates hex & logo), `preview` (TrueType + optional logo PNG), `apply` for built-in & user kits | Kit ID / hex colors / logo | Custom JSON or PNG preview | `2` missing kit / invalid hex or logo |
| `scripts/clinical_glossary.py` | `build` (`core_clinical` + specialty pack + regex candidates), `correct` (exact acronym casing `>=3` chars + polarity/inflection-guarded memoized fuzzy match `>=7` chars), `audit` | `script.txt`, `clinical_facts.md` | `glossary.json` | `1` audit warnings; `2` missing glossary |
| `scripts/audio_pipeline.py` | Normalizes user audio (`48 kHz mono PCM16`), chunked TTS (`kokoro` resampled to 48 kHz, `gemini` via `x-goog-api-key`, `elevenlabs`), Whisper alignment with empty-word fallback to Unicode-safe syllable estimator; enforces `MED_EDU_OFFLINE=1` | `--audio`, `--tts`, or `--estimate-only` | `build/voice.wav`, `build/words.json` | `2` missing inputs/ffmpeg/TTS error; `1` ffprobe failure |
| `scripts/asset_fetch.py` | Queries NIH Open-i, Wikimedia Commons (HTML-stripped, raster-filtered), Pexels, Pixabay, generates Runway/Kling clips, prints NIH 3D/BodyParts3D/Z-Anatomy pointers, or registers local files; streaming atomic downloads; enforces `MED_EDU_OFFLINE=1` | `--source`, `--query` or `--file`, `--download-index` | `assets/<kind>/*` + row in `assets_license.md` | `2` missing query/file/API key, bad index, or network error |
| `scripts/storyboard_build.py` | Validates durations, sequentializes `start_sec`, updates hashes & invalidates stale `rendered` status, runs `lint_storyboard_pedagogy` (WPM & visual-density checks), generates TrueType Pillow fallback previews if missing, writes pipe-escaped `storyboard.md` + HTML-escaped compact JPEG `storyboard_viewer.html`, handles `--approve` | `storyboard.json`, `project.json`, `brand.json` | `build/previews/*.png`, `storyboard.md`, `storyboard_viewer.html` | `2` missing/empty storyboard or invalid duration |
| `scripts/render_orchestrator.py` | Validates `--scenes`, runs `--preview` before Gate 2, enforces Gate 2 on full render, checks `rendered_hash`, bundles Remotion once per run, resolves cross-platform binaries (`npx.cmd`, `node.exe`, `blender.exe`), and dispatches all 4 modes with honest `[FALLBACK]` logging | `project.json`, `storyboard.json`, `--preview`, `--scenes`, `--force` | `build/previews/SXX.png` or `build/chunks/SXX.mp4` | `3` blocked by Gate 2; `2` missing ffmpeg/storyboard/unknown scene; `1` render error |
| `scripts/subtitle_engine.py` | Applies polarity-safe glossary lock, syncs to Whisper `words.json` or character-weighted spans, enforces strict non-overlapping monotonicity, exports `.srt`, `.vtt`, and safe-zone `.ass` | `storyboard.json`, `glossary.json`, `build/words.json`, `brand.json` | `output/subtitles.srt`, `.vtt`, `build/captions_burned.ass` | `2` missing scenes |
| `scripts/audio_master.py` | Concatenates chunks via single-pass `-c:v copy` (or single-pass `-preset fast` encode with `cwd=build/` libass burn-in), applies silent / 2-pass `-14 LUFS` dry / sidechain-ducked ambient mix with `apad` sync | `build/chunks/*.mp4`, `build/voice.wav`, `captions_burned.ass` | `output/final.mp4` | `2` missing chunk/voice/ffmpeg |
| `scripts/deliver_qa.py` | Verifies resolution, FPS, duration, silent vs `-14 ± 2.0 LUFS`, `.srt`/`.vtt`/`.ass` deliverables, WCAG primary (`>=4.5:1`) & accent (`>=3.0:1`), `clinical_facts.md`/`assets_license.md` markers, dark frames, and TrueType contact sheet | `output/final.mp4`, `project.json`, `brand.json` | `build/contact_sheet_final.jpg`, sets `stage="qa_passed"` | `1` any QA failure; `2` missing ffmpeg/ffprobe |

---

## 7. Rendering Engine Adapters (`engine/`)

### 7.1 `engine/remotion-template/` (`motion_graphic`)
- Standard Remotion v4 TypeScript workspace (`src/index.ts`, `src/Root.tsx`, `src/MedicalScene.tsx`) with `MedicalScene` (16:9) and `MedicalSceneVertical` (9:16) compositions using `calculateMetadata` for dynamic duration, FPS, and resolution.
- Receives theme-aware `surfaceAltColor` and `gridColor` from `brand.json` (supporting both dark and `academic-journal-light` presets) and computes callout delays in seconds (`Math.round(fps * (0.45 + idx * 0.4))`).
- When rendering >1 scene with Remotion installed, `render_orchestrator.py` executes `npx remotion bundle src/index.ts` once into a temp bundle directory and reuses it across all scenes (injecting `REMOTION_GL=swangle` when `has_gpu == False`), falling back transparently to TrueType Pillow + FFmpeg progress-based `zoompan` cards when Remotion is absent.

### 7.2 `engine/threejs-anatomy/` (`open_mesh_threejs` & `procedural_threejs`)
- `anatomy_viewer.html` defines a local `<script type="importmap">` (`"three"` and `"three/addons/"` pointing to `./node_modules/three/`) so `GLTFLoader` resolves bare ES module specifiers offline, and exposes deterministic Playwright hooks driven by `render_3d.mjs`:
  - `window.loadAnatomyScene(config)`: applies `brand.json` background/accent/text colors, disposes prior geometries/materials, loads `.glb` directly from `ArrayBuffer` (`GLTFLoader.parseAsync`) or `.gltf`/`.glb` over the local HTTP server (`http://127.0.0.1:<port>/project/...`, auto-centering & scaling bounding box to `2.0` units with a cutaway `THREE.Plane`), OR builds one of 8 procedural organ presets (`heart`, `vessel`, `biliary`, `brain`, `kidney`/`nephron`, `lung`, `synapse`/`neuron`, `cell`).
  - `window.seekFrame(frame, totalFrames)`: deterministically sets orbital camera angle, pulsatile physiological scale motion, and progressive clipping plane constant, then renders.
- `render_3d.mjs` serves the viewer and project assets over an ephemeral `127.0.0.1` HTTP server (with base-directory containment checks and `Connection: close`), launches Playwright's Chromium with automatic fallback to system `channel: "chrome"` then `channel: "msedge"`, supports `--still` (single PNG for Gate 2 preview) or full-motion capture piping PNG buffers directly into FFmpeg `stdin` (`-f image2pipe -vcodec png`, zero temp PNG disk I/O), and guarantees clean shutdown in `try/finally` via a 5 s bounded `browser.close()` timeout plus `server.closeAllConnections()`.

### 7.3 `engine/blender-anatomy/render_anatomy.py` (`blender_bpy`)
- Invoked headlessly via `blender -b -P render_anatomy.py -- --project <P> --scene S01 --out <path> [--still]`.
- Dynamically inspects `bscene.render.bl_rna.properties["engine"].enum_items` for Blender 3.x / 4.x / 5.x compatibility and automatically selects headless `CYCLES` CPU (`16` preview / `32` final samples + denoising) on Linux without `DISPLAY`/`WAYLAND_DISPLAY`.
- Imports `.glb`/`.gltf`/`.obj` meshes (supporting both `bpy.ops.wm.obj_import` and legacy `bpy.ops.import_scene.obj`), centers and scales imported bounding boxes to `2.0` scene units at the origin, configures a 3-point surgical `AREA` lighting rig and orbital camera, and guarantees exact output paths with `audio_codec = 'NONE'`.

---

## 8. Audio DSP & Subtitle Compositing Pipeline

### Audio Filter Graphs & Single-Pass Mastering (`scripts/audio_master.py`)
1. **`silent`:** Muxes `-an` (0 audio streams).
2. **`narration_only`:** Runs 2-pass EBU R128 loudness normalization (`two_pass_loudnorm`: pass 1 measures `input_i`/`tp`/`lra`/`thresh`/`target_offset` via JSON; pass 2 applies `linear=true` + `apad=whole_dur=<dur>,atrim=0:<dur>`) at 48 kHz stereo AAC 192 kbps.
3. **`narration_sfx_music`:**
   - Synthesizes a subtle low-passed harmonic clinical bed (`110 Hz + 164.81 Hz`, `amix normalize=0`, `lowpass=f=320`, `volume=0.015`, clamped fade-in/out for short clips).
   - Splits narration (`asplit=2[v1][v2]`) to drive `sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350` on the ambient bed, sums with `amix normalize=0`, then applies `two_pass_loudnorm` (`-14.0 LUFS`, `TP -1.5 dB`).
4. **Video Mastering Pass:**
   - When subtitles are **not** burned in: feeds `-f concat -safe 0 -i concat_list.txt` directly into `-c:v copy` (lossless, instantaneous; automatically falls back to single-pass H.264 encode if streams differ).
   - When subtitles **are** burned in: executes a single `-preset fast -crf 18` pass with `-vf ass=captions_burned.ass` and `cwd=<P>/build` so quotes, colons, spaces, or Windows drive letters in `<P>` never break `libass`.

### Subtitle Timing & ASS Styling (`scripts/subtitle_engine.py`)
- Uses Whisper timestamps from `build/words.json` when aligned to the scene window, otherwise allocates cue durations proportionally by character weight across line groups and enforces strict non-overlapping monotonicity (`cue[i].end < cue[i+1].start`).
- Escapes literal backslashes and curly braces in ASS dialogue lines, converts 3- or 6-char hex brand colors to `&HAABBGGRR`, and respects `MarginV` safe zones (`68 px` for 16:9; `safe_margin_9_16_bottom_px = 280 px` for 9:16).

---

## 9. Automated Quality Gate (`deliver_qa.py`)

`deliver_qa.py` acts as a strict contract check before Stage 6 delivery:

| Check | Failure (`exit 1`) | Warning (logged, non-fatal) |
| :--- | :--- | :--- |
| **Video stream & resolution** | Missing video stream or width/height mismatch vs `project.json` | FPS drifts by `> 1.0 fps` from target |
| **Duration accuracy** | — | `abs(actual - scenes_sum) > 0.75 s` |
| **Audio mode invariant** | `silent` has an audio stream, OR narrated mode has 0 audio streams | Integrated `ebur128` LUFS deviates by `> 2.0 LU` from target |
| **Subtitle deliverables** | `soft_srt_vtt`/`both` missing non-empty `.srt`/`.vtt`; `burned_in`/`both` missing non-empty `captions_burned.ass` | — |
| **WCAG 2.2 AA Contrast** | Brand `text_primary` vs `background` contrast `< 4.5:1` | Brand `accent_primary` vs `background` contrast `< 3.0:1` |
| **Clinical & License Logs** | — | Unresolved `TODO`/`UNVERIFIED`/`TBD` markers in `clinical_facts.md` or `assets_license.md` |
| **Visual frame audit** | — | Any sampled contact-sheet frame has mean luma `< 4.0` (near-black) |

---

## 10. Developer Extension Guides (Adding New Features)

### A. Adding a New Visual Mode
Example: adding a `dicom_slice_scroll` mode for scrolling volumetric CT/MRI stacks.

1. **Schema & CLI Validation:**
   - Add `"dicom_slice_scroll"` to `video.mode.enum` in `templates/project_schema.json`.
   - Add `"dicom_slice_scroll"` to `valid_modes` in `scripts/common.py` (`validate_project_basic`) and `--mode` choices in `scripts/project_init.py`.
2. **Playbook (Progressive Disclosure):**
   - Create `references/mode_dicom_slice_scroll.md` documenting slice ordering, window/level presets (lung/bone/soft-tissue), and PHI de-identification checks.
   - Add one row to the On-Demand References table in `SKILL.md`.
3. **Renderer Adapter:**
   - Implement `render_dicom_scene(...)` (and optional preview helper in `render_scene_preview()`) inside `scripts/render_orchestrator.py`.
4. **Test:**
   - Add a smoke test case in `evals/workflow_smoke_test.py`.

### B. Adding a New 3D Engine or Custom Anatomical Preset
1. **New Procedural Organ Preset:** Add a `build<Organ>Preset()` function to `PROCEDURAL_PRESETS` in `engine/threejs-anatomy/anatomy_viewer.html`, add keyword inference in `inferAnatomyPreset()` (`engine/threejs-anatomy/render_3d.mjs`), add the preset name to `anatomy_preset.enum` in `templates/project_schema.json`, and register it in `STUDIO_PRESETS` inside `scripts/skill_ops.py`.
2. **New 3D Engine:** Add the engine ID to `video.engines_3d.items.enum` (`templates/project_schema.json`), `allowed` (`scripts/project_init.py`), and `STUDIO_PRESETS` (`scripts/skill_ops.py`), add a dispatch branch in `try_3d_scene()` (`scripts/render_orchestrator.py`), and document hardware cost in `references/mode_3d_anatomy.md`.

### C. Adding a New TTS Provider or AI Media API
1. **New TTS Provider:**
   - Add provider name to `audio.tts_provider.enum` (`templates/project_schema.json`), `--tts` choices in `scripts/project_init.py` and `scripts/audio_pipeline.py`, and `STUDIO_PRESETS` in `scripts/skill_ops.py`.
   - Implement an `if provider == "<name>":` block inside `synthesize_tts()` in `scripts/audio_pipeline.py` using `chunk_text_for_tts()` + `concat_wavs()`, reading keys strictly from `os.environ` (via headers, not URL query params), honoring `MED_EDU_OFFLINE=1`, and outputting 48 kHz mono `out_wav`.
   - Add the env var to `API_KEY_VARS` in `scripts/skill_ops.py` as well as `scripts/setup.sh` and `scripts/setup.ps1`.
2. **New Stock / AI Video Provider:**
   - Add a `search_<provider>()` / `generate_<provider>()` helper in `scripts/asset_fetch.py` using `download_url()` (streaming atomic write) and `append_license_log(...)`, and add it to `--source` choices.

### D. Adding a New Medical Specialty Glossary or Brand Kit
- **New Glossary Pack (zero code changes for matching specialty name):**
  1. Create `templates/glossaries/<specialty>.json` with `{"specialty": "<specialty>", "terms": [...]}`. Include both polarities for paired clinical terms (`hypo-`/`hyper-`, etc.).
  2. Optionally map composite specialties inside `SPECIALTY_MAP` in `scripts/clinical_glossary.py`.
- **New Built-In Brand Kit (zero code changes):**
  1. Add `templates/brands/<kit-id>.json` matching existing preset keys.
  2. Verify contrast via `python3 scripts/skill_ops.py --brands` and `brand_kit.py preview <kit-id>`.

### E. Extending Automated QA & Trigger Evals
- Add new checks inside `scripts/deliver_qa.py` by appending strings to `warnings` or `failures`.
- Add prompt routing cases to `evals/trigger_evals.json` whenever updating `description` in `SKILL.md`.

---

## 11. Testing, Versioning & Release Checklist

Before bumping `VERSION` and tagging a new release (`v0.x.y`):

1. Run cross-platform diagnostics and syntax checks:
   ```bash
   python3 scripts/skill_ops.py --doctor
   python3 -m py_compile scripts/*.py engine/blender-anatomy/render_anatomy.py evals/workflow_smoke_test.py
   node --check engine/threejs-anatomy/render_3d.mjs
   ```
2. Run the end-to-end automated smoke & regression suite (verifies Gate 2 enforcement, `--preview`, `rendered_hash` cache invalidation, clinical glossary polarity safety, subtitle monotonicity, HTML/`</script>` escaping, special-character paths, silent & 2-pass `-14 LUFS` narrated renders across all 4 modes, provider wiring, and `skill_ops.py` + `MED_EDU_OFFLINE` guards):
   ```bash
   python3 scripts/skill_ops.py --test
   # Optional: require live Remotion + Three.js + Blender runtimes
   python3 scripts/skill_ops.py --test --live-engines
   ```
3. Verify `SKILL.md` remains concise (< 200 lines) and frontmatter `metadata.version` matches `VERSION`, `CHANGELOG.md`, `README.md`, `docs/*.md`, and engine `package.json` files.
4. Ensure no `__pycache__/`, `node_modules/`, temporary project workspaces, or API keys are committed.
5. Tag, push, and publish GitHub release notes:
   ```bash
   git tag -a v0.x.y -m "Release v0.x.y"
   git push origin main --tags
   gh release create v0.x.y --title "med-edu-video-studio v0.x.y" --notes-file <notes>
   ```
