# Architecture & Developer Extension Guide — `med-edu-video-studio` (`v0.2.0`)

This document is the technical reference for developers maintaining, debugging, or extending `med-edu-video-studio`. It explains the skill's layered architecture, progressive-disclosure token budget, CapCut-ready clip invariants, security & PHI hardening boundaries, state machine, `content_hash`/`rendered_hash` caching mechanics, audio/video pipelines, QA invariants, and exact extension points for adding new features.

---

## Table of Contents

1. [Design Principles & Layered Architecture](#1-design-principles--layered-architecture)
2. [Directory Layout & Responsibilities](#2-directory-layout--responsibilities)
3. [Progressive Disclosure & Token-Hygiene Strategy](#3-progressive-disclosure--token-hygiene-strategy)
4. [Project Workspace & State Machine (`project.json`)](#4-project-workspace--state-machine-projectjson)
5. [Incremental Rendering & SHA-256 Scene Caching](#5-incremental-rendering--sha-256-scene-caching)
6. [Module-by-Module Technical Contracts & Security Boundaries](#6-module-by-module-technical-contracts--security-boundaries)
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

`med-edu-video-studio` is designed around five core architectural constraints:

1. **Zero-Dependency Python Core:** Every script in `scripts/` relies solely on the Python 3.10+ standard library plus `Pillow` (`PIL`) for raster previews/TrueType cards/contact sheets and `ffmpeg`/`ffprobe`. Node.js (`remotion`, `three`/`playwright`) and `blender` are strictly optional runtime accelerators.
2. **Strict Separation of Skill vs Project Workspace:** The skill directory (`SKILL_ROOT`) is treated as **read-only code + templates**. All mutable project state, references, assets, intermediate chunks, and outputs live in a separate user project workspace (`<workdir>/<slug>/`), with strict path containment (`resolve_safe_subpath`) preventing traversal outside `<P>`.
3. **CapCut-Ready Modular Clip Contract:** Every engine and mastering path outputs uniform constant-frame-rate H.264 High `yuv420p` BT.709 `SAR 1:1` 1s-GOP `+faststart` MP4s (`16:9`/`9:16`/`1:1` across `720p`/`1080p`/`4K`) with clean full-frame edges (`fade_edges: false` by default) and `48 kHz` stereo AAC-LC audio (or true silent `-an`), verified automatically by `deliver_qa.py` (`CapCut Join: PASS`).
4. **Deterministic Scene-Level Resumability:** Projects must survive crashes and allow single-scene revisions without re-rendering untouched scenes. Every scene renders to an independent chunk (`build/chunks/SXX.mp4`) validated against `rendered_hash` (including 3D camera/cutaway/script overrides, `asset_path`, and `brand.json`).
5. **Hard Human-in-the-Loop Clinical Gates:** Clinical accuracy cannot be blindly automated. Gate 1 (Adaptive Clip Concepts / Treatments) and Gate 2 (Text + Image Storyboard Approval + Clinical Fact Diff) are enforced procedurally via one-requirement-per-tab clickable cards, with Gate 2 enforced in code inside `render_orchestrator.py` and `skill_ops.py --resume` (while still permitting `--preview` frame generation prior to approval).

```mermaid
flowchart TB
    subgraph AgentLayer["Layer 1: Agent Orchestration (Progressive Disclosure)"]
        SKILL["SKILL.md (~120 lines, fast-path ops + 9-req intake + clickable cards + token hygiene)"]
        REFS["references/*.md (loaded once on demand by Stage/Mode)"]
        OPS["skill_ops.py (--doctor, --update, --install, --status, --resume, --clean, --qa, --test, catalogs + --compact/--quiet)"]
    end

    subgraph StateLayer["Layer 2: Deterministic State & Clinical Spine (scripts/)"]
        INIT["project_init.py + project_schema.json (16:9/9:16/1:1, 720p/1080p/4K, refs, music/SFX)"]
        GLOSS["clinical_glossary.py (multi-word + 2-char acronyms + antonym-safe) + templates/glossaries/"]
        BRAND["brand_kit.py (allowlisted IDs, hex-sanitized) + templates/brands/"]
        AUDIO["audio_pipeline.py (48kHz voice.wav, abbr-safe TTS chunks, PHI check, offline Whisper)"]
        ASSET["asset_fetch.py (Open-i, Wikimedia, Pexels, Pixabay, Runway, Kling, NIH 3D, HTTPS-only, .gltf/.obj companions)"]
        SB["storyboard_build.py + pedagogy lint + DOM-XSS-safe storyboard_viewer.html"]
    end

    subgraph RenderLayer["Layer 3: Resumable Mode Dispatch & Engines"]
        ORCH["render_orchestrator.py (--preview, Gate 2 guard, rendered_hash cache, --workers, deferred bundle)"]
        E_REM["engine/remotion-template/ (16:9/9:16/1:1 MedicalSceneSquare, 720p–4K scaling)"]
        E_STILL["FFmpeg Progress Ken Burns + Pad (Parallel Still Image / B-Roll, CapCut CFR)"]
        E_3JS["engine/threejs-anatomy/ (Token-gated 127.0.0.1, Batched Chromium, .glb/.gltf/.obj+.mtl, 8 presets, opt-in cutaway/camera, custom .mjs)"]
        E_BPY["engine/blender-anatomy/ (Headless Cycles/EEVEE, opt-in cutaway/camera/rotation, custom .py)"]
    end

    subgraph MasterLayer["Layer 4: Mastering, Subtitles & QA Gate"]
        SUB["subtitle_engine.py (Whisper/weighted .srt, .vtt, scaled .ass across 720p–4K & 1:1)"]
        MAST["audio_master.py (Single-pass copy/burn + 2-pass -14 LUFS + music/SFX stems + truncation warn)"]
        QA["deliver_qa.py (CapCut Join, Res, FPS, Dur, LUFS, WCAG, Markers, Single-Pass Contact Sheet)"]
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
├── SKILL.md                          # Primary compact agent entrypoint (~120 lines)
├── README.md                         # Human quickstart & documentation index
├── VERSION                           # SemVer release tag ("0.2.0")
├── CHANGELOG.md                      # Versioned release notes
├── docs/
│   ├── USER_GUIDE.md                 # End-user setup, CapCut workflow & postgraduate examples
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
│   ├── common.py                     # Atomic I/O, scene hash, WCAG 2.2, path/ID/hex guards, PHI checks, TTF loader, pedagogy linter
│   ├── skill_ops.py                  # Unified skill ops CLI (--doctor, --update, --install, --status, --resume, --clean, --qa, --test, catalogs, --compact, --quiet)
│   ├── setup.sh / setup.ps1          # Cross-platform compact preflight (with Pillow check) & npm engine installer
│   ├── project_init.py               # Workspace & project.json bootstrapper (16:9/9:16/1:1, 720p/1080p/4K, music/SFX, references)
│   ├── brand_kit.py                  # Brand preset CRUD, strict ID/hex validation, WCAG audit, TTF PNG preview
│   ├── clinical_glossary.py          # Multi-word, 2+ char acronym & antonym-safe spelling lock + clinical_facts.md audit
│   ├── audio_pipeline.py             # Audio normalization, abbreviation-safe chunked TTS, PHI warnings, offline-safe Whisper/syllable alignment
│   ├── asset_fetch.py                # HTTPS-only byte-capped streaming downloads, .gltf/.obj companion staging, stock/AI providers & attribution log
│   ├── storyboard_build.py           # Preview stills (720×720 / 768px scaled), pedagogy lint, storyboard.md, DOM-XSS-safe JPEG HTML viewer
│   ├── render_orchestrator.py        # --preview, Gate 2 guard, rendered_hash cache, deferred Remotion bundle, batched Three.js, parallel --workers
│   ├── subtitle_engine.py            # Whisper/weighted non-overlapping .srt, .vtt & proportionally scaled safe-zone .ass
│   ├── audio_master.py               # Single-pass concat/copy/burn, 2-pass -14 LUFS, ambient/custom music ducking, clinical/custom SFX, truncation warnings
│   └── deliver_qa.py                 # Automated QA gate (CapCut Join, LUFS, WCAG, markers) & single-pass FFmpeg contact sheet
├── engine/                           # Reusable rendering runtime templates
│   ├── remotion-template/            # React/TypeScript Remotion MedicalScene (16:9 + 9:16 + 1:1 MedicalSceneSquare, 720p–4K scaling)
│   ├── threejs-anatomy/              # Token-gated 127.0.0.1 Playwright + Three.js (.glb/.gltf/.obj+.mtl, 8 presets, opt-in cutaway/camera, custom .mjs, stdin FFmpeg pipe)
│   └── blender-anatomy/              # Headless Blender bpy script (opt-in cutaway/camera/rotation, glTF/OBJ auto-scale, custom .py, Cycles fallback)
├── templates/
│   ├── project_schema.json           # JSON Schema Draft 2020-12 for project.json (incl. CapCut/music/SFX/3D accuracy fields)
│   ├── storyboard_viewer.html        # Self-contained DOM-XSS-safe interactive viewer (delegated data-* listeners + strict data:image/ check)
│   ├── brands/*.json                 # 3 built-in clinical brand kits
│   └── glossaries/*.json             # 6 pluggable medical specialty glossaries
└── evals/
    ├── trigger_evals.json            # Skill activation positive/negative test prompts
    └── workflow_smoke_test.py        # Automated 4-mode + skill_ops + security/3D/music/SFX/scaling/CapCut regression test suite
```

---

## 3. Progressive Disclosure & Token-Hygiene Strategy

Following the Antigravity customization spec and `anthropics/skills` best practices:
- **Lean Always-Loaded Metadata:** `SKILL.md`'s YAML frontmatter `description` stays compact (~470 chars) to minimize ambient system-prompt overhead across unrelated conversations, while retaining all clinical/medical and CapCut trigger keywords validated by `evals/trigger_evals.json`.
- **Lean Runbook (`SKILL.md` ~120 lines) with Fast-Path Ops:** States a fast-path `skill_ops.py` dispatch table (bypassing Stages 1–6 for `--doctor`, `--update`, `--status`, etc.), non-negotiable guardrails (including one-requirement-per-tab clickable cards), the 6-stage CLI sequence, and a single on-demand reference table without duplicating reference content.
- **Mutually Exclusive Mode Playbooks:** Because each clip locks a single visual mode, the agent loads only 1 of the 4 `references/mode_*.md` files per project.
- **Explicit Context Protection (`Rule 6: Token Hygiene`):** Agents are instructed never to read base64-heavy `storyboard_viewer.html`, `build/words.json`, or `glossary.json` into LLM context — inspecting `storyboard.md`, `skill_ops.py --status <P> --compact`, and `build/contact_sheet_final.jpg` instead.
- **Compact CLI & Artifact Payloads:** `skill_ops.py` provides `--compact` JSON output for `--doctor`, `--status`, and `--glossaries` (used in Stage 0 silent preflight) and `--quiet` concise summaries for `--test`; `storyboard_build.py` compresses embedded viewer previews to `768px` JPEGs (`q=82`, reducing HTML size 20–50×); `render_orchestrator.py` silences noisy `npm notice` spam and rolls skipped scenes into one summary line.

---

## 4. Project Workspace & State Machine (`project.json`)

Every user project created by `project_init.py` has this canonical folder layout:

```text
<workdir>/<project-slug>/
├── project.json                      # Authoritative state machine (validated vs project_schema.json)
├── brand.json                        # Project-local copy of chosen Brand Kit (hashed for cache invalidation)
├── script.txt                        # Master spoken / on-screen clinical script
├── glossary.json                     # Locked medical terms (single terms, multi-word phrases & 2+ char acronyms)
├── clinical_facts.md                 # Provenance log for user vs supplemental medical claims
├── assets_license.md                 # License & attribution table for all external & registered assets
├── storyboard.json                   # Authoritative scene array (edited during Gate 2)
├── storyboard.md                     # Generated Markdown table preview (pipe-escaped + pedagogy lint)
├── storyboard_viewer.html            # Self-contained DOM-XSS-safe interactive viewer (compact JPEG stills)
├── assets/                           # stills/, broll/, meshes/ (incl. .bin/.mtl companions), audio/, references/
├── scenes/                           # Optional custom per-scene 3D hooks (<SXX>.mjs for Three.js, <SXX>.py for Blender)
├── build/                            # previews/, chunks/SXX.mp4, stems/, voice.wav, words.json, captions_burned.ass, contact_sheet_final.jpg
└── output/                           # final.mp4, subtitles.srt, subtitles.vtt
```

### State Machine Transitions (`project.stage`)

```mermaid
stateDiagram-v2
    [*] --> initialized: project_init.py (after Gate 1)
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
`common.save_json()` writes to a PID-scoped temp file (`.<name>.<pid>.tmp`) and calls `Path.replace()` (with cleanup on error) so an interrupted render or concurrent worker never corrupts `project.json` or `storyboard.json`.

---

## 5. Incremental Rendering & SHA-256 Scene Caching

`common.scene_content_hash(scene, project, project_dir)` computes a deterministic 16-character SHA-256 digest over:
- Scene attributes: `scene_id`, `chapter`, `title`, `duration_sec`, `on_screen_text`, `clinical_teaching_point`, `visual_directive`, `engine_override`, `anatomy_preset`, `asset_path`, `callouts`, `citation_tag`, `fade_edges`, `camera`, `cutaway`, `motion`, `model_rotation`, `preserve_scale`, `scale_bar`, `custom_scene_script`
- Project render invariants: `video.mode`, `video.scene_style`, `video.engines_3d`, `aspect_ratio`, `width`, `height`, `fps`, `brand_kit`, `clinical.specialty`, `clinical.show_on_screen_citations`
- Project-local file metadata (`st_mtime_ns`, `st_size`): `brand.json`, `asset_path` (resolved relative to `project_dir`), and `custom_scene_script` (resolved relative to `project_dir`).

### Dual-Hash Cache Integrity (`content_hash` vs `rendered_hash`)
- `storyboard_build.py` updates `scene["content_hash"]` to the current specification hash. If a previously `"rendered"` scene's `rendered_hash` (or prior `content_hash`) differs from `new_hash`, its `render_status` is reset to `"previewed"`.
- `render_orchestrator.py` only skips `SXX` when `not --force`, `build/chunks/SXX.mp4` exists, `scene["render_status"] == "rendered"`, **and** `scene["rendered_hash"] == new_hash`.
- On render completion, `rendered_hash` and `content_hash` are persisted immediately; on failure, `render_status` is persisted as `"failed"`. `project["stage"]` advances to `"rendered"` only when every scene in `storyboard.json` is `"rendered"`.

---

## 6. Module-by-Module Technical Contracts & Security Boundaries

| Script | Primary Responsibility | Key Inputs | Key Outputs | Non-Zero Exit Codes |
| :--- | :--- | :--- | :--- | :--- |
| `scripts/common.py` | Atomic PID-safe JSON I/O, `scene_content_hash(scene, project, project_dir)`, WCAG 2.2 `contrast_ratio`, strict ID allowlisting (`find_brand_kit`), hex validation/sanitization (`normalize_hex_color`), workspace path containment (`resolve_safe_subpath`), `unique_dest_path`, `detect_phi_warnings`, cached `load_ttf_font`, FFmpeg path escapers, `detect_hardware`, `validate_project_basic`, `lint_storyboard_pedagogy`, UTF-8 stdio setup | Library module | N/A | N/A |
| `scripts/skill_ops.py` | Fast-path skill operations CLI: `--doctor` (incl. Windows standard-path Chrome/Edge detection), `--update` (dirty-tree + detached-HEAD guards), `--install`, `--version`, `--status`, `--resume` (detects missing `build/voice.wav` and stale subtitles/master after narration-only edits), `--clean` (removes `concat_list.txt` & intermediates), `--qa` (includes pedagogy WPM/density lint), `--test`, `--brands`, `--glossaries`, `--presets` + `--json`/`--compact`/`--quiet`/`--dry-run`/`--offline`/`--force`/`--all` | Skill flags / `<P>` | Diagnostics, updates, project dashboard/cleanup/QA | `3` blocked by Gate 2 (`--resume`); `2` invalid/offline/dirty/detached block; `1` doctor/QA/update error |
| `scripts/project_init.py` | Validates duration/brand/files, resolves `16:9`/`9:16`/`1:1` × `720p`/`1080p`/`4k` dimensions & line limits (`42`/`28`/`34` chars), creates workspace dirs (incl. `assets/references/`), `project.json`, `brand.json`, `clinical_facts.md`, `assets_license.md`, stages `--reference-file`, `--music-file`, `--sfx-file` via `unique_dest_path` | CLI flags (`--title`, `--mode`, `--scene-style`, `--aspect`, `--resolution`, `--sound`, `--bg-music`, `--music-file`, `--sfx`, `--sfx-file`, `--subtitles`, `--level`, `--reference-file`, etc.) | Initialized `<P>/` | `2` invalid flags/missing files; `1` schema error |
| `scripts/brand_kit.py` | `list`, `new` (validates strict ID, hex & logo), `preview` (TrueType + optional logo PNG), `apply` for built-in & user kits | Kit ID / hex colors / logo | Custom JSON or PNG preview | `2` missing kit / invalid ID, hex or logo |
| `scripts/clinical_glossary.py` | `build` (`core_clinical` + specialty pack + regex candidates incl. 2+ letter acronyms `MI`/`AF`/`CT`), `correct` (multi-word clinical phrase locking, exact acronym casing, antonym/polarity/inflection-guarded memoized fuzzy match), `audit` | `script.txt`, `clinical_facts.md` | `glossary.json` | `1` audit warnings; `2` missing glossary |
| `scripts/audio_pipeline.py` | Normalizes user audio (`48 kHz mono PCM16`), abbreviation-safe chunked TTS (`Dr.`, `vs.`, `Fig.`; `kokoro` resampled to 48 kHz, `gemini` via `x-goog-api-key`, `elevenlabs` with `voice_id` validation), heuristic PHI warning before cloud TTS, Whisper alignment honoring `MED_EDU_OFFLINE=1` (`local_files_only=True`) with empty-word fallback to Unicode-safe syllable estimator | `--audio`, `--tts`, or `--estimate-only` | `build/voice.wav`, `build/words.json` | `2` missing inputs/ffmpeg/TTS/offline error; `1` ffprobe failure |
| `scripts/asset_fetch.py` | Queries NIH Open-i, Wikimedia Commons (HTML-stripped, raster-filtered), Pexels, Pixabay, generates Runway/Kling clips (`16:9`/`9:16`/`1:1`), prints NIH 3D/BodyParts3D/Z-Anatomy pointers, or registers local files (auto-staging `.gltf`/`.obj` companion `.bin`/`.mtl`/textures + `unique_dest_path`); enforces `https://`-only + byte-cap streaming atomic downloads, heuristic PHI warning on cloud prompts, and `MED_EDU_OFFLINE=1` | `--source`, `--query` or `--file`, `--download-index` | `assets/<kind>/*` + row in `assets_license.md` | `2` missing query/file/API key, bad index, scheme/size/offline or network error |
| `scripts/storyboard_build.py` | Validates durations & `resolve_safe_subpath` containment, sequentializes `start_sec`, updates hashes & invalidates stale `rendered` status, runs `lint_storyboard_pedagogy` (WPM & visual-density checks), generates scaled TrueType Pillow fallback previews (`720×720` for `1:1`, proportional `768px` scaling), writes pipe-escaped `storyboard.md` + DOM-XSS-safe compact JPEG `storyboard_viewer.html`, handles `--approve` | `storyboard.json`, `project.json`, `brand.json` | `build/previews/*.png`, `storyboard.md`, `storyboard_viewer.html` | `2` missing/empty storyboard or invalid duration |
| `scripts/render_orchestrator.py` | Validates `--scenes`, runs `--preview` before Gate 2, enforces Gate 2 on full render, checks `rendered_hash` & `resolve_safe_subpath`, defers Remotion bundling until after Gate 2 & cache filtering (silencing `npm notice`), batches multi-scene Three.js renders into one Chromium session, runs bounded parallel `--workers` for independent `still_image`/`broll_clip` chunks, resolves cross-platform binaries (`npx.cmd`, `node.exe`, `blender.exe`), outputs CapCut-safe CFR H.264 `yuv420p` BT.709 `SAR 1:1` 1s-GOP chunks (opt-in `fade_edges`) | `project.json`, `storyboard.json`, `--preview`, `--scenes`, `--workers`, `--force` | `build/previews/SXX.png` or `build/chunks/SXX.mp4` | `3` blocked by Gate 2; `2` missing ffmpeg/storyboard/unknown scene; `1` render error |
| `scripts/subtitle_engine.py` | Applies multi-word + polarity-safe glossary lock, syncs to Whisper `words.json` or character-weighted spans, enforces strict non-overlapping monotonicity, exports `.srt`, `.vtt`, and proportionally scaled safe-zone `.ass` across `720p`/`1080p`/`4K` and `16:9`/`9:16`/`1:1` | `storyboard.json`, `glossary.json`, `build/words.json`, `brand.json` | `output/subtitles.srt`, `.vtt`, `build/captions_burned.ass` | `2` missing scenes |
| `scripts/audio_master.py` | Concatenates chunks via single-pass `-c:v copy` (or single-pass `-preset fast` encode with `cwd=build/` libass burn-in), warns if `voice.wav` exceeds total scene duration by `> 0.5 s`, applies silent / 2-pass `-14 LUFS` dry / sidechain-ducked `ambient_bed` or `custom` music + `subtle_clinical` or `custom` SFX stems with `apad` sync and CapCut-safe `48 kHz` stereo AAC | `build/chunks/*.mp4`, `build/voice.wav`, `captions_burned.ass`, optional music/SFX stems | `output/final.mp4` | `2` missing chunk/voice/ffmpeg |
| `scripts/deliver_qa.py` | Verifies `CapCut Join` invariants (H.264, `yuv420p`, `SAR 1:1`, CFR, `48 kHz` stereo AAC or silent `-an`, reporting actual probed audio format), resolution, FPS, duration, `-14 ± 2.0 LUFS`, `.srt`/`.vtt`/`.ass` deliverables, WCAG primary (`>=4.5:1`) & accent (`>=3.0:1`), `clinical_facts.md`/`assets_license.md` markers, dark frames, and single-pass FFmpeg contact sheet | `output/final.mp4`, `project.json`, `brand.json` | `build/contact_sheet_final.jpg`, sets `stage="qa_passed"` | `1` any QA failure; `2` missing ffmpeg/ffprobe |

### Security & Privacy Hardening Invariants
- **DOM XSS Elimination (`templates/storyboard_viewer.html`):** All scene cards and controls use `data-*` attributes with delegated event listeners (no inline `onclick`/`oninput` string interpolation), HTML-escaped text, `</` JSON escaping, and strict `data:image/` URI validation before rendering previews.
- **Localhost 3D Server Isolation (`engine/threejs-anatomy/render_3d.mjs`):** Binds strictly to `127.0.0.1` on an ephemeral port, gates every request with a per-run 128-bit random URL token (`403` on missing/mismatched token), validates symlink traversal via `fs.realpathSync()` containment against skill/project roots, and returns `400` on malformed `decodeURIComponent` sequences.
- **Workspace & Input Validation (`scripts/common.py`, `scripts/asset_fetch.py`, `scripts/audio_pipeline.py`):** `resolve_safe_subpath` confines `preview_image`, `chunk_path`, `custom_music_path`, and `custom_sfx_path` inside `<P>`; `find_brand_kit` allowlists brand IDs via `_SAFE_ID_RE`; `normalize_hex_color` sanitizes palette hex before FFmpeg filters; `asset_fetch.py` restricts downloads to `https://` with byte caps; `audio_pipeline.py` validates ElevenLabs `voice_id` and enforces `MED_EDU_OFFLINE=1` inside Whisper; `detect_phi_warnings` alerts before cloud API calls when MRN/SSN/DOB/Patient-Name patterns appear.

---

## 7. Rendering Engine Adapters (`engine/`)

### 7.1 `engine/remotion-template/` (`motion_graphic`)
- Standard Remotion v4 TypeScript workspace (`src/index.ts`, `src/Root.tsx`, `src/MedicalScene.tsx`) with `MedicalScene` (`16:9`), `MedicalSceneVertical` (`9:16`), and `MedicalSceneSquare` (`1:1`) compositions using `calculateMetadata` for dynamic duration, FPS, and resolution (`720p`, `1080p`, `4K` proportional layout/typography scaling).
- Receives theme-aware `surfaceAltColor` and `gridColor` from `brand.json` (supporting both dark and `academic-journal-light` presets) and computes callout delays in seconds (`Math.round(fps * (0.45 + idx * 0.4))`).
- When rendering >1 uncached scene with Remotion installed, `render_orchestrator.py` defers `npx remotion bundle src/index.ts` until after Gate 2 approval and cache filtering (silencing `npm notice`), bundles once into a temp directory, and reuses it across scenes (injecting `REMOTION_GL=swangle` when `has_gpu == False`), falling back transparently to proportionally scaled TrueType Pillow + FFmpeg progress-based `zoompan` cards when Remotion is absent.

### 7.2 `engine/threejs-anatomy/` (`open_mesh_threejs` & `procedural_threejs`)
- `anatomy_viewer.html` defines a local `<script type="importmap">` (`"three"` and `"three/addons/"` pointing to `./node_modules/three/`) so `GLTFLoader`, `OBJLoader`, and `MTLLoader` resolve bare ES module specifiers offline, and exposes deterministic Playwright hooks driven by `render_3d.mjs`:
  - `window.loadAnatomyScene(config)`: applies `brand.json` background/accent/text colors, disposes prior geometries/materials, loads `.glb`/`.gltf`/`.obj`+`.mtl` over the token-gated local HTTP server (no 64 MB base64 mesh encoding; preserves companion `.bin`/`.mtl`/textures), applies `model_rotation` `[rx, ry, rz]` and `preserve_scale`/`scale_factor`, OR builds one of 8 upgraded procedural organ presets (`heart` with chambers & aortic branches, `vessel`, `biliary`/portal triad, `brain`/Circle of Willis, `kidney`/`nephron` with pyramids/calyces, `lung` with 3R/2L lobes, `synapse`/`neuron`, `cell`) with an automatic `SCHEMATIC 3D MODEL (NOT DIAGNOSTIC MESH)` disclosure badge, OR dynamically imports a custom per-scene hook `<P>/scenes/<SXX>.mjs` (`buildCustomScene({ THREE, scene, rootGroup, config, clipPlane })`).
  - **Anatomical Accuracy Controls:** `camera` (`view`: `anterior`, `posterior`, `left_lateral`, `right_lateral`, `superior`, `inferior`, `oblique`, plus `distance`, `elevation`, `orbit_deg`, `target`), strictly opt-in `cutaway` (`{enabled, axis, start, end, target_meshes}` — never blindly slicing imported meshes), strictly opt-in `motion` (`"orbit"` default, `"static"`, `"turntable"`, `"pulse"`), plus clinical `callouts` HUD, `citation_tag`, and `scale_bar`.
  - `window.seekFrame(frame, totalFrames)`: deterministically sets orbital/static camera angle, opt-in pulsatile motion, and opt-in selective clipping plane constant, then renders.
- `render_3d.mjs` serves the viewer and project assets over an ephemeral token-gated `127.0.0.1` HTTP server (`fs.realpathSync()` containment + `Connection: close`), launches Playwright's Chromium once per multi-scene batch (automatic fallback to system `channel: "chrome"` then `channel: "msedge"`), supports `--still` (Gate 2 preview) or full-motion capture piping PNG buffers directly into FFmpeg `stdin` (`-f image2pipe -vcodec png`, CapCut-safe CFR H.264 High `yuv420p` BT.709 `SAR 1:1`, zero temp PNG disk I/O), and guarantees clean shutdown in `try/finally` via a 5 s bounded `browser.close()` timeout plus `server.closeAllConnections()`.

### 7.3 `engine/blender-anatomy/render_anatomy.py` (`blender_bpy`)
- Invoked headlessly via `blender -b -P render_anatomy.py -- --project <P> --scene S01 --out <path> [--still]`.
- Dynamically inspects `bscene.render.bl_rna.properties["engine"].enum_items` for Blender 3.x / 4.x / 5.x compatibility and automatically selects headless `CYCLES` CPU (`16` preview / `32` final samples + denoising) on Linux without `DISPLAY`/`WAYLAND_DISPLAY`.
- Imports `.glb`/`.gltf`/`.obj` meshes (supporting both `bpy.ops.wm.obj_import` and legacy `bpy.ops.import_scene.obj`), respects `model_rotation`, `preserve_scale`/`scale_factor`, anatomical `camera.view`, opt-in `motion` (`orbit`/`static`/`turntable`/`pulse`), opt-in selective `cutaway`, and custom per-scene `<P>/scenes/<SXX>.py` hooks (`build_scene(bpy, bscene, project, scene)`), configures a 3-point surgical `AREA` lighting rig, and outputs CapCut-safe H.264 with `audio_codec = 'NONE'`.

---

## 8. Audio DSP & Subtitle Compositing Pipeline

### Audio Filter Graphs & Single-Pass Mastering (`scripts/audio_master.py`)
1. **`silent`:** Muxes `-an` (0 audio streams).
2. **`narration_only` (with `background_music: "none"` & `event_sfx: "none"|"visual_only"`):** Runs 2-pass EBU R128 loudness normalization (`two_pass_loudnorm`: pass 1 measures `input_i`/`tp`/`lra`/`thresh`/`target_offset` via JSON; pass 2 applies `linear=true` + `apad=whole_dur=<dur>,atrim=0:<dur>`) at 48 kHz stereo AAC 192 kbps. Warns explicitly if `voice.wav` exceeds total scene duration by `> 0.5 s`.
3. **Music & SFX Mixing (`background_music` & `event_sfx`):**
   - **`ambient_bed`:** Synthesizes a subtle low-passed harmonic clinical bed (`110 Hz + 164.81 Hz`, `amix normalize=0`, `lowpass=f=320`, `volume=0.015`, clamped fade-in/out).
   - **`custom` music (`--music-file`):** Loops/trims the user track (validated via `resolve_safe_subpath`) at `volume=0.14` with clamped fade-in/out.
   - **Sidechain Ducking:** When any music bed is active, narration splits (`asplit=2[v1][v2]`) to drive `sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350` on the music bed.
   - **Event SFX (`subtle_clinical` / `custom` via `--sfx-file`):** `subtle_clinical` synthesizes soft low-passed `587.33 Hz` (`0.14 s`, `lowpass=f=1800`, `volume=0.045`) transition highlight cues aligned to scene boundaries (scenes 2+, capped at 24 cues); `custom` mixes user SFX at `volume=0.25`.
   - All active stems sum with `amix=duration=first:normalize=0`, then pass through `two_pass_loudnorm` (`-14.0 LUFS`, `TP -1.5 dB`) to 48 kHz stereo AAC.
4. **Video Mastering Pass:**
   - When subtitles are **not** burned in: feeds `-f concat -safe 0 -i concat_list.txt` directly into `-c:v copy` with `+faststart` (lossless, instantaneous; automatically falls back to single-pass CapCut-safe H.264 encode if streams differ).
   - When subtitles **are** burned in: executes a single `-preset fast -crf 18 -pix_fmt yuv420p` BT.709 pass with `-vf ass=captions_burned.ass` and `cwd=<P>/build` so quotes, colons, spaces, or Windows drive letters in `<P>` never break `libass`.

### Subtitle Timing & Proportionally Scaled ASS Styling (`scripts/subtitle_engine.py`)
- Uses Whisper timestamps from `build/words.json` when aligned to the scene window, otherwise allocates cue durations proportionally by character weight across line groups (`max_chars_per_line`: `42` for `16:9`, `34` for `1:1`, `28` for `9:16`) and enforces strict non-overlapping monotonicity (`cue[i].end < cue[i+1].start`).
- Scales ASS font size, outline, and margins proportionally via `scale = min(w, h) / 1080.0` across `720p`, `1080p`, and `4K` (base font: `44 px` for `16:9`, `42 px` for `1:1`, `48 px` for `9:16`), escapes literal backslashes and curly braces in dialogue lines, converts 3- or 6-char hex brand colors to `&HAABBGGRR`, and respects `MarginV` safe zones (`68 px × scale` for `16:9` & `1:1`; `safe_margin_9_16_bottom_px = 280 px × scale` for `9:16`).

---

## 9. Automated Quality Gate (`deliver_qa.py`)

`deliver_qa.py` acts as a strict contract check before Stage 6 delivery:

| Check | Failure (`exit 1`) | Warning (logged, non-fatal) |
| :--- | :--- | :--- |
| **CapCut Timeline Joinability (`CapCut Join`)** | Non-`h264` video codec, non-`yuv420p` pixel format, non-square `SAR` (`!= 1:1`), or non-`aac` audio codec when narrated | Variable frame rate (`abs(avg_frame_rate - r_frame_rate) > 0.5`), or narrated audio not `48000 Hz` stereo |
| **Video stream & resolution** | Missing video stream or width/height mismatch vs `project.json` (`720p`/`1080p`/`4K` across `16:9`/`9:16`/`1:1`) | FPS drifts by `> 1.0 fps` from target |
| **Duration accuracy** | — | `abs(actual - scenes_sum) > 0.75 s` |
| **Audio mode invariant** | `silent` has an audio stream, OR narrated mode has 0 audio streams | Integrated `ebur128` LUFS deviates by `> 2.0 LU` from target |
| **Subtitle deliverables** | `soft_srt_vtt`/`both` missing non-empty `.srt`/`.vtt`; `burned_in`/`both` missing non-empty `captions_burned.ass` | — |
| **WCAG 2.2 AA Contrast** | Brand `text_primary` vs `background` contrast `< 4.5:1` | Brand `accent_primary` vs `background` contrast `< 3.0:1` |
| **Clinical & License Logs** | — | Unresolved `TODO`/`UNVERIFIED`/`TBD` markers in `clinical_facts.md` or `assets_license.md` |
| **Visual frame audit & Contact Sheet** | — | Single-pass FFmpeg frame extraction flags any sampled frame with mean luma `< 4.0` (near-black) |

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
   - Implement `render_dicom_scene(...)` (and optional preview helper in `render_scene_preview()`) inside `scripts/render_orchestrator.py` outputting CapCut-safe CFR H.264 `yuv420p` BT.709 `SAR 1:1`.
4. **Test:**
   - Add a smoke test case in `evals/workflow_smoke_test.py`.

### B. Adding a New 3D Engine or Custom Anatomical Preset
1. **New Procedural Organ Preset:** Add a `build<Organ>Preset()` function to `PROCEDURAL_PRESETS` in `engine/threejs-anatomy/anatomy_viewer.html`, add keyword inference in `inferAnatomyPreset()` (`engine/threejs-anatomy/render_3d.mjs`), add the preset name to `anatomy_preset.enum` in `templates/project_schema.json`, and register it in `STUDIO_PRESETS` inside `scripts/skill_ops.py`.
2. **Per-Scene Custom 3D Script (zero engine edits):** Place `<P>/scenes/<SXX>.mjs` (exporting `buildCustomScene`) for Three.js or `<P>/scenes/<SXX>.py` (defining `build_scene`) for Blender; `scene_content_hash` automatically tracks `custom_scene_script` file changes.
3. **New 3D Engine:** Add the engine ID to `video.engines_3d.items.enum` (`templates/project_schema.json`), `allowed` (`scripts/project_init.py`), and `STUDIO_PRESETS` (`scripts/skill_ops.py`), add a dispatch branch in `try_3d_scene()` (`scripts/render_orchestrator.py`), and document hardware cost in `references/mode_3d_anatomy.md`.

### C. Adding a New TTS Provider or AI Media API
1. **New TTS Provider:**
   - Add provider name to `audio.tts_provider.enum` (`templates/project_schema.json`), `--tts` choices in `scripts/project_init.py` and `scripts/audio_pipeline.py`, and `STUDIO_PRESETS` in `scripts/skill_ops.py`.
   - Implement an `if provider == "<name>":` block inside `synthesize_tts()` in `scripts/audio_pipeline.py` using `chunk_text_for_tts()` + `concat_wavs()`, reading keys strictly from `os.environ` (via headers, not URL query params), validating voice IDs, running `detect_phi_warnings()`, honoring `MED_EDU_OFFLINE=1`, and outputting 48 kHz mono `out_wav`.
   - Add the env var to `API_KEY_VARS` in `scripts/skill_ops.py` as well as `scripts/setup.sh` and `scripts/setup.ps1`.
2. **New Stock / AI Video Provider:**
   - Add a `search_<provider>()` / `generate_<provider>()` helper in `scripts/asset_fetch.py` using `download_url()` (`https://`-only, byte-capped streaming atomic write) and `append_license_log(...)`, and add it to `--source` choices.

### D. Adding a New Medical Specialty Glossary or Brand Kit
- **New Glossary Pack (zero code changes for matching specialty name):**
  1. Create `templates/glossaries/<specialty>.json` with `{"specialty": "<specialty>", "terms": [...]}` (supports single terms, multi-word phrases, and 2+ letter acronyms). Include both polarities for paired clinical terms (`hypo-`/`hyper-`, `systolic`/`diastolic`, etc.).
  2. Optionally map composite specialties inside `SPECIALTY_MAP` in `scripts/clinical_glossary.py`.
- **New Built-In Brand Kit (zero code changes):**
  1. Add `templates/brands/<kit-id>.json` matching existing preset keys (ensure `<kit-id>` conforms to `_SAFE_ID_RE`).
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
2. Run the end-to-end automated smoke & regression suite (verifies Gate 2 enforcement, `--preview`, `rendered_hash` cache invalidation, clinical glossary polarity/multi-word/2-letter-acronym safety, subtitle monotonicity & `720p`/`1080p`/`4K`/`1:1` scaling, DOM-XSS-safe HTML/`</script>` escaping, security containment/token/hex/PHI guards, CapCut Join QA, music/SFX mixing, special-character paths, silent & 2-pass `-14 LUFS` narrated renders across all 4 modes, provider wiring, and `skill_ops.py` + `MED_EDU_OFFLINE` guards):
   ```bash
   python3 scripts/skill_ops.py --test --quiet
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
