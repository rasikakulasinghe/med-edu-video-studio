# Architecture & Developer Extension Guide — `med-edu-video-studio` (`v0.1.0`)

This document is the technical reference for developers maintaining, debugging, or extending `med-edu-video-studio`. It explains the skill's layered architecture, progressive-disclosure token budget, state machine, hashing/caching mechanics, audio/video pipelines, QA invariants, and exact extension points for adding new features.

---

## Table of Contents

1. [Design Principles & Layered Architecture](#1-design-principles--layered-architecture)
2. [Directory Layout & Responsibilities](#2-directory-layout--responsibilities)
3. [Progressive Disclosure & Prompt Engineering Strategy](#3-progressive-disclosure--prompt-engineering-strategy)
4. [Project Workspace & State Machine (`project.json`)](#4-project-workspace--state-machine-projectjson)
5. [Incremental Rendering & SHA-256 Scene Caching](#5-incremental-rendering--sha-256-scene-caching)
6. [Module-by-Module Technical Contracts](#6-module-by-module-technical-contracts)
7. [Rendering Engine Adapters (`engine/`)](#7-rendering-engine-adapters-engine)
8. [Audio DSP & Subtitle Compositing Pipeline](#8-audio-dsp--subtitle-compositing-pipeline)
9. [Automated Quality Gate (`deliver_qa.py`)](#9-automated-quality-gate-deliver_qapy)
10. [Developer Extension Guides (Adding New Features)](#10-developer-extension-guides-adding-new-features)
    - [A. Adding a New Visual Mode](#a-adding-a-new-visual-mode)
    - [B. Adding a New 3D Engine or Custom Anatomical Shader](#b-adding-a-new-3d-engine-or-custom-anatomical-shader)
    - [C. Adding a New TTS Provider or AI Media API](#c-adding-a-new-tts-provider-or-ai-media-api)
    - [D. Adding a New Medical Specialty Glossary or Brand Kit](#d-adding-a-new-medical-specialty-glossary-or-brand-kit)
    - [E. Extending Automated QA & Trigger Evals](#e-extending-automated-qa--trigger-evals)
11. [Testing, Versioning & Release Checklist](#11-testing-versioning--release-checklist)

---

## 1. Design Principles & Layered Architecture

`med-edu-video-studio` is designed around four core architectural constraints:

1. **Zero-Dependency Python Core:** Every script in `scripts/` relies solely on the Python 3.10+ standard library plus optional `Pillow` (`PIL`) for raster previews/contact sheets and external CLIs (`ffmpeg`, `ffprobe`, optional `node`/`blender`). No heavy Python virtualenv is required to bootstrap.
2. **Strict Separation of Skill vs Project Workspace:** The skill directory (`SKILL_ROOT`) is treated as **read-only code + templates**. All mutable project state, assets, intermediate chunks, and outputs live in a separate user project workspace (`<workdir>/<slug>/`).
3. **Deterministic Scene-Level Resumability:** Long postgraduate medical lectures (up to 15+ minutes) must survive crashes and allow single-scene revisions without re-rendering untouched scenes. Every scene renders to an independent chunk (`build/chunks/SXX.mp4`) keyed by a deterministic SHA-256 content hash.
4. **Hard Human-in-the-Loop Clinical Gates:** Clinical accuracy cannot be blindly automated. Both Gate 1 (Idea/Treatment Selection) and Gate 2 (Text + Image Storyboard Approval) are enforced procedurally (Gate 2 is enforced in code inside `render_orchestrator.py`).

```mermaid
flowchart TB
    subgraph AgentLayer["Layer 1: Agent Orchestration (Progressive Disclosure)"]
        SKILL["SKILL.md (<350 lines)"]
        REFS["references/*.md (loaded on demand by Stage/Mode)"]
    end

    subgraph StateLayer["Layer 2: Deterministic State & Clinical Spine (scripts/)"]
        INIT["project_init.py + project_schema.json"]
        GLOSS["clinical_glossary.py + templates/glossaries/"]
        BRAND["brand_kit.py + templates/brands/"]
        AUDIO["audio_pipeline.py (voice.wav + words.json)"]
        ASSET["asset_fetch.py (Open-i, Wikimedia, Pexels, NIH 3D)"]
        SB["storyboard_build.py + storyboard_viewer.html"]
    end

    subgraph RenderLayer["Layer 3: Resumable Mode Dispatch & Engines"]
        ORCH["render_orchestrator.py (Gate 2 guard + SHA-256 cache)"]
        E_REM["engine/remotion-template/ (Motion Graphic)"]
        E_STILL["FFmpeg Ken Burns + Pad (Still Image / B-Roll)"]
        E_3JS["engine/threejs-anatomy/ (Open glTF + Procedural WebGL)"]
        E_BPY["engine/blender-anatomy/ (Blender bpy Photoreal CGI)"]
    end

    subgraph MasterLayer["Layer 4: Mastering, Subtitles & QA Gate"]
        SUB["subtitle_engine.py (.srt, .vtt, .ass)"]
        MAST["audio_master.py (Concat + Silent/Dry/-14 LUFS + Burn ASS)"]
        QA["deliver_qa.py (Resolution, Duration, LUFS, WCAG, Contact Sheet)"]
    end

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
├── SKILL.md                          # Primary agent entrypoint & command index
├── README.md                         # Human quickstart & documentation index
├── VERSION                           # SemVer release tag ("0.1.0")
├── CHANGELOG.md                      # Versioned release notes
├── docs/
│   ├── USER_GUIDE.md                 # End-user setup, workflow & postgraduate examples
│   └── ARCHITECTURE.md               # This developer technical reference
├── references/                       # On-demand playbooks (keep SKILL.md small)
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
│   ├── common.py                     # Shared I/O, SHA-256 hash, WCAG math, HW probe
│   ├── setup.sh / setup.ps1          # Cross-platform preflight & npm engine installer
│   ├── project_init.py               # Workspace & project.json bootstrapper
│   ├── brand_kit.py                  # Brand preset CRUD, WCAG audit, PNG preview
│   ├── clinical_glossary.py          # Medical spelling lock & clinical_facts.md audit
│   ├── audio_pipeline.py             # Audio normalization, TTS, Whisper/fallback alignment
│   ├── asset_fetch.py                # Open medical asset search/download & attribution log
│   ├── storyboard_build.py           # Preview stills, storyboard.md, storyboard_viewer.html
│   ├── render_orchestrator.py        # Gate 2 guard, scene hash cache, 4-mode router
│   ├── subtitle_engine.py            # Glossary-locked .srt, .vtt & safe-zone .ass builder
│   ├── audio_master.py               # Chunk concat, silent/dry/-14 LUFS mix, ASS burn-in
│   └── deliver_qa.py                 # Automated quality gate & contact sheet builder
├── engine/                           # Reusable rendering runtime templates
│   ├── remotion-template/            # React/TypeScript Remotion MedicalScene
│   ├── threejs-anatomy/              # Headless Playwright + Three.js GLTFLoader/Procedural
│   └── blender-anatomy/              # Headless Blender bpy script (glTF/OBJ + lighting rig)
├── templates/
│   ├── project_schema.json           # JSON Schema Draft 2020-12 for project.json
│   ├── storyboard_viewer.html        # Self-contained HTML/JS/CSS interactive viewer
│   ├── brands/*.json                 # 3 built-in clinical brand kits
│   └── glossaries/*.json             # 6 pluggable medical specialty glossaries
└── evals/
    ├── trigger_evals.json            # Skill activation positive/negative test prompts
    └── workflow_smoke_test.py        # Automated end-to-end silent + narrated CI test
```

---

## 3. Progressive Disclosure & Prompt Engineering Strategy

Following the Antigravity customization spec and `anthropics/skills` guidelines:
- **`SKILL.md` stays strictly < 350 lines.** It defines only the non-negotiable guardrails, the 6-stage state sequence, the CLI command table, and an explicit routing table telling the agent **which `references/*.md` file to load at each stage/mode**.
- Mode-specific playbooks (`mode_motion_graphic.md`, `mode_still_image.md`, `mode_broll_clip.md`, `mode_3d_anatomy.md`) are mutually exclusive — because each video locks a single mode, the agent only loads 1 of the 4 playbooks per project, saving thousands of context tokens.
- Keep new reference files modular and focused on a single concern (avoid duplicating rules already stated in `SKILL.md`).

---

## 4. Project Workspace & State Machine (`project.json`)

Every user project created by `project_init.py` has this canonical folder layout:

```text
<workdir>/<project-slug>/
├── project.json                      # Authoritative state machine (validated vs project_schema.json)
├── brand.json                        # Immutable project-local copy of chosen Brand Kit
├── script.txt                        # Master spoken / on-screen clinical script
├── glossary.json                     # Locked medical terms for spelling enforcement
├── clinical_facts.md                 # Provenance log for user vs supplemental medical claims
├── assets_license.md                 # License & attribution table for all external assets
├── storyboard.json                   # Authoritative scene array (edited during Gate 2)
├── storyboard.md                     # Generated Markdown table preview
├── storyboard_viewer.html            # Self-contained interactive HTML viewer (base64 stills)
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
    storyboard_ready --> storyboard_ready: Per-scene edits
    storyboard_ready --> storyboard_approved: storyboard_build.py --approve
    storyboard_approved --> rendering: render_orchestrator.py
    rendering --> rendered: All chunks complete
    rendered --> mastered: audio_master.py
    mastered --> qa_passed: deliver_qa.py PASS
    qa_passed --> rendering: Single-scene edit (--scenes S0X)
```

### Atomic Persistence
`common.save_json()` writes to `<file>.tmp` and calls `Path.replace()` so an interrupted render or Ctrl-C never corrupts `project.json` or `storyboard.json`.

---

## 5. Incremental Rendering & SHA-256 Scene Caching

`common.scene_content_hash(scene, project)` computes a deterministic 16-character SHA-256 digest over:
- Scene attributes: `scene_id`, `title`, `duration_sec`, `on_screen_text`, `clinical_teaching_point`, `visual_directive`, `engine_override`, `asset_path`, `callouts`, `citation_tag`
- Project render invariants: `video.mode`, `video.engines_3d`, `aspect_ratio`, `width`, `height`, `fps`, `brand_kit`
- Referenced asset file metadata (`st_mtime_ns` and `st_size`) if `asset_path` resolves to an existing file on disk.

In `render_orchestrator.py`:
- Before rendering `SXX`, it recomputes `new_hash = scene_content_hash(sc, project)`.
- If `build/chunks/SXX.mp4` exists, `sc["content_hash"] == new_hash`, `sc["render_status"] == "rendered"`, and `--force` is not set → **SKIP**.
- After **each** individual scene finishes, `storyboard.json` and `project.json` are persisted immediately. If a 20-scene lecture stops at `S14`, re-running `render_orchestrator.py <P>` resumes at `S14`.

---

## 6. Module-by-Module Technical Contracts

| Script | Primary Responsibility | Key Inputs | Key Outputs | Non-Zero Exit Codes |
| :--- | :--- | :--- | :--- | :--- |
| `scripts/common.py` | Shared state I/O, `scene_content_hash`, WCAG `contrast_ratio`, `detect_hardware`, `validate_project_basic` | N/A (library) | N/A | N/A |
| `scripts/project_init.py` | Creates workspace dirs, `project.json`, `brand.json`, `clinical_facts.md`, `assets_license.md` | CLI flags (`--title`, `--mode`, `--aspect`, `--sound`, `--subtitles`, etc.) | Initialized `<P>/` | `2` invalid flags/missing brand; `1` schema error |
| `scripts/brand_kit.py` | `list`, `new`, `preview`, `apply` for built-in (`templates/brands/`) & user (`~/.config/med-edu-video-studio/brands/`) kits | Kit ID / hex colors | Custom JSON or PNG preview card | `2` missing kit |
| `scripts/clinical_glossary.py` | `build` (merges `core_clinical` + specialty pack + regex-extracted medical suffixes/acronyms), `correct` (conservative `difflib` cutoff `0.86` for words ≥ 7 chars), `audit` | `script.txt`, `clinical_facts.md` | `glossary.json` | `1` audit warnings; `2` missing glossary |
| `scripts/audio_pipeline.py` | Normalizes user audio (`48 kHz mono PCM16`), calls TTS (`kokoro`/`gemini`/`elevenlabs`), runs `faster_whisper`/`whisper` or syllable-weighted timing estimator | `--audio`, `--tts`, or `--estimate-only` | `build/voice.wav`, `build/words.json` | `2` missing inputs/ffmpeg; `1` ffprobe failure |
| `scripts/asset_fetch.py` | Queries NIH Open-i, Wikimedia Commons, Pexels API, prints NIH 3D/BodyParts3D/Z-Anatomy pointers, or registers local files | `--source`, `--query` or `--file` | `assets/<kind>/*` + row in `assets_license.md` | `2` missing query/file/API key |
| `scripts/storyboard_build.py` | Sequentializes `start_sec`, updates hashes, renders fallback Pillow preview stills if missing, writes Markdown + base64-embedded HTML viewer, handles `--approve` | `storyboard.json`, `project.json`, `brand.json` | `build/previews/*.png`, `storyboard.md`, `storyboard_viewer.html` | Raises if `storyboard.json` missing/empty |
| `scripts/render_orchestrator.py` | Enforces Gate 2 (`storyboard_approved == true`), checks scene hashes, dispatches per mode to Remotion / Pillow+FFmpeg / Ken Burns / B-Roll / Three.js / Blender | `project.json`, `storyboard.json`, `--scenes`, `--force` | `build/chunks/SXX.mp4` | `3` blocked by Gate 2; `2` missing ffmpeg |
| `scripts/subtitle_engine.py` | Applies glossary spelling lock, wraps to aspect line limits (`42` chars 16:9 / `28` chars 9:16), exports `.srt`, `.vtt`, and safe-zone styled `.ass` | `storyboard.json`, `glossary.json`, `brand.json` | `output/subtitles.srt`, `.vtt`, `build/captions_burned.ass` | `2` missing scenes |
| `scripts/audio_master.py` | Concatenates chunks (`concat` demuxer), applies sound mode (`-an` / `loudnorm` / `sidechaincompress` + `loudnorm`), burns `.ass` if requested | `build/chunks/*.mp4`, `build/voice.wav`, `captions_burned.ass` | `output/final.mp4` | `2` missing chunk/voice/ffmpeg |
| `scripts/deliver_qa.py` | Verifies video codec/resolution, duration sync, silent vs `-14 LUFS`, subtitle deliverables, WCAG `>= 4.5:1`, dark-frame check, stitches contact sheet | `output/final.mp4`, `project.json`, `brand.json` | `build/contact_sheet_final.jpg`, sets `stage="qa_passed"` | `1` any QA failure; `2` missing ffmpeg/ffprobe |

---

## 7. Rendering Engine Adapters (`engine/`)

### 7.1 `engine/remotion-template/` (`motion_graphic`)
- Standard Remotion v4 TypeScript workspace (`src/index.ts`, `src/Root.tsx`, `src/MedicalScene.tsx`) with `MedicalScene` (16:9) and `MedicalSceneVertical` (9:16) compositions.
- `render_orchestrator.py` checks `(remotion_dir / "node_modules" / "@remotion").exists()`. If installed, it invokes `npx remotion render` (automatically injecting `REMOTION_GL=swangle` when `detect_hardware()["has_gpu"]` is `False`). If not installed, it gracefully falls back to `render_motion_card_fallback()` (Pillow + FFmpeg gentle zoom + fade), guaranteeing zero-friction execution on minimal hosts.

### 7.2 `engine/threejs-anatomy/` (`open_mesh_threejs` & `procedural_threejs`)
- `anatomy_viewer.html` exposes two deterministic browser globals driven by Playwright in `render_3d.mjs`:
  - `window.loadAnatomyScene(config)`: loads a `.glb`/`.gltf` anatomical model via `GLTFLoader` (auto-centering and normalizing bounding box to `2.0` scene units, attaching a `THREE.Plane` cutaway clipping plane to all mesh materials), OR calls `buildProceduralFallback()`.
  - `window.seekFrame(frame, totalFrames)`: deterministically sets orbital camera angle, subtle pulsatile scale motion, and progressive clipping plane constant `clipPlane.constant`, then calls `renderer.render(scene, camera)`.
- `render_3d.mjs` supports `--still` (single PNG for Gate 2 storyboard preview) or full frame-sequence capture piped into FFmpeg H.264. Uses `--use-angle=swiftshader` so headless CPU VMs render cleanly without a physical GPU.

### 7.3 `engine/blender-anatomy/render_anatomy.py` (`blender_bpy`)
- Invoked headlessly via `blender -b -P render_anatomy.py -- --project <P> --scene S01 --out <path> [--still]`.
- Resets factory scene, configures EEVEE Next or Cycles-CPU (`32` samples), imports `.glb`/`.gltf`/`.obj` open anatomical meshes (or spawns a tissue-shaded fallback primitive), builds a 3-point surgical `AREA` lighting rig, keyframes an orbital camera rig around an `OrbitPivot` empty, and exports PNG (`--still`) or H.264 MP4.

---

## 8. Audio DSP & Subtitle Compositing Pipeline

### Audio Filter Graphs (`scripts/audio_master.py`)
1. **`silent`:** Passes `-an` to FFmpeg; no audio stream is muxed.
2. **`narration_only`:** Applies EBU R128 loudness normalization (`loudnorm=I=-14.0:TP=-1.5:LRA=9`) at 48 kHz stereo and encodes AAC 192 kbps.
3. **`narration_sfx_music`:**
   - Synthesizes a subtle, non-distracting low-passed harmonic clinical bed (`110 Hz + 164.81 Hz`, `lowpass=f=320`, `volume=0.025`, smooth fade-in/out).
   - Splits narration via `asplit=2[v1][v2]` and drives `sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350` on the ambient bed so music ducks immediately beneath clinical speech.
   - Mixes and normalizes final output to `-14.0 LUFS` (`TP -1.5 dB`).

### Subtitle Safe Zones & ASS Styling (`scripts/subtitle_engine.py`)
- Uses `PlayResX`/`PlayResY` matching exact project pixel dimensions (`1920×1080` or `1080×1920`).
- Applies `BorderStyle=3` (opaque pill background box) using `brand.json` background & primary text colors converted to ASS `&HAABBGGRR` hex format.
- Sets `MarginV` to `68 px` (16:9) or `brand.layout.safe_margin_9_16_bottom_px` (`280 px` for 9:16) so mobile platform controls never obscure captions.

---

## 9. Automated Quality Gate (`deliver_qa.py`)

`deliver_qa.py` acts as a strict contract check before Stage 6 delivery:

| Check | Failure (`exit 1`) | Warning (logged, non-fatal) |
| :--- | :--- | :--- |
| **Video stream & resolution** | Missing video stream or width/height mismatch vs `project.json` | — |
| **Duration accuracy** | — | `abs(actual - scenes_sum) > 0.75 s` |
| **Audio mode invariant** | `silent` has an audio stream, OR narrated mode has 0 audio streams | Integrated `ebur128` LUFS deviates by `> 2.5 LU` from target |
| **Subtitle deliverables** | `soft_srt_vtt` / `both` missing non-empty `.srt` or `.vtt` | — |
| **WCAG 2.2 AA Contrast** | Brand `text_primary` vs `background` contrast `< 4.5:1` | — |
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
   - Add one row to the Progressive Disclosure table in `SKILL.md`.
3. **Renderer Adapter:**
   - Implement `render_dicom_scene(scene, project, brand, project_dir, out_mp4, ffmpeg)` in `scripts/render_orchestrator.py` and add an `elif mode == "dicom_slice_scroll":` branch inside `main()`.
4. **Test:**
   - Add a smoke test case in `evals/workflow_smoke_test.py`.

### B. Adding a New 3D Engine or Custom Anatomical Shader
Example: adding a `medical_shader_threejs` engine or custom cutaway preset.

1. Add the engine ID to `video.engines_3d.items.enum` in `templates/project_schema.json` and `allowed` in `scripts/project_init.py`.
2. Extend `engine/threejs-anatomy/anatomy_viewer.html` with a new named procedural builder (e.g., `buildSynapseScene()` or `buildCardiacCycleScene()`) selected via `config.preset`, or add a new branch in `try_3d_scene()` inside `scripts/render_orchestrator.py`.
3. Document usage and hardware cost in `references/mode_3d_anatomy.md`.

### C. Adding a New TTS Provider or AI Media API
1. **New TTS Provider (e.g., `openai_tts` or `azure_speech`):**
   - Add provider name to `audio.tts_provider.enum` (`templates/project_schema.json`), `--tts` choices in `scripts/project_init.py` and `scripts/audio_pipeline.py`.
   - Implement an `if provider == "<name>":` block inside `synthesize_tts()` in `scripts/audio_pipeline.py` that reads its API key strictly from `os.environ` and writes 48 kHz mono `out_wav`.
   - Add the new env var name to the preflight check loop in `scripts/setup.sh` and `scripts/setup.ps1`.
2. **New Stock / AI Video Provider (e.g., `veo` or `pixabay`):**
   - Add a `search_<provider>()` / `generate_<provider>()` helper in `scripts/asset_fetch.py`, add it to `--source` choices, and always call `append_license_log(...)` so `assets_license.md` stays complete.

### D. Adding a New Medical Specialty Glossary or Brand Kit
- **New Glossary Pack (zero code changes needed for matching specialty name!):**
  1. Create `templates/glossaries/<specialty>.json` with `{"specialty": "<specialty>", "terms": [...]}`.
  2. Optionally map composite specialties (e.g., `"oncology": ["pharmacology", "pathology_radiology", "oncology"]`) inside `SPECIALTY_MAP` in `scripts/clinical_glossary.py`.
- **New Built-In Brand Kit (zero code changes needed):**
  1. Add `templates/brands/<kit-id>.json` matching existing preset keys.
  2. Verify contrast via `python3 scripts/brand_kit.py list` and `brand_kit.py preview <kit-id>`.

### E. Extending Automated QA & Trigger Evals
- Add new checks (e.g., frozen-frame pixel diff, audio clipping peak check, PHI OCR warning) inside `scripts/deliver_qa.py` by appending strings to `warnings` or `failures`.
- Add prompt routing cases to `evals/trigger_evals.json` whenever you update the `description` field in `SKILL.md`.

---

## 11. Testing, Versioning & Release Checklist

Before bumping `VERSION` and tagging a new release (`v0.x.y`):

1. Run cross-platform preflight:
   ```bash
   bash scripts/setup.sh --check
   ```
2. Run the end-to-end automated smoke suite (verifies Gate 2 enforcement, SHA-256 caching, silent & `-14 LUFS` narrated renders, burned-in & soft subtitles, WCAG contrast, and contact-sheet QA):
   ```bash
   python3 evals/workflow_smoke_test.py
   ```
3. Verify `SKILL.md` remains concise (< 500 lines) and frontmatter `metadata.version` matches `VERSION`, `CHANGELOG.md`, and engine `package.json` files.
4. Ensure no `__pycache__/`, `node_modules/`, temporary project workspaces, or API keys are committed.
5. Tag and push:
   ```bash
   git tag -a v0.x.y -m "Release v0.x.y"
   git push origin main --tags
   ```
