# `med-edu-video-studio` — Medical Educational Video Clip Studio (`v0.2.0`)

An Antigravity / Open Agent Skill for producing **medically accurate, CapCut-ready video clips & sections** from user clinical references (graphics, 3D models, slides, scripts, audio) up to postgraduate level (MD, MBBS, MRCP, USMLE Step 2/3, surgical fellowship, and CME) — across `16:9`, `9:16`, or `1:1` in `720p`, `1080p`, or `4K`, ready to assemble on a **CapCut** timeline.

## Documentation

- **[User Guide (`docs/USER_GUIDE.md`)](./docs/USER_GUIDE.md)** — Complete setup instructions (macOS, Linux, Windows), optional API/engine configuration, interactive workflow walkthrough, and 5 postgraduate medical examples.
- **[Developer Architecture Guide (`docs/ARCHITECTURE.md`)](./docs/ARCHITECTURE.md)** — System architecture, token-hygiene budget, `content_hash` / `rendered_hash` caching internals, module contracts, 2-pass FFmpeg DSP graphs, and extension guides.
- **[Changelog & Release Notes (`CHANGELOG.md`)](./CHANGELOG.md)** — Full versioned release history (`v0.2.0`, `v0.1.0`).
- **[Agent Runbook (`SKILL.md`)](./SKILL.md)** — Compact progressive-disclosure entrypoint (~120 lines) with fast-path skill operation dispatch and one-requirement-per-tab clickable cards.

## Key Capabilities

- **CapCut-Ready Modular Clip Production:** Always produces clean CFR H.264 High `yuv420p` BT.709 `SAR 1:1` 1s-GOP MP4 clips/sections (`+faststart`, `48 kHz` stereo AAC-LC audio or clean silent `-an` track, clean full-frame edges with opt-in `fade_edges`, optional CapCut-compatible `.srt` captions, and separate `build/voice.wav` stem) grounded in the user's clinical references.
- **Capture-Provided & Full 9-Requirement Intake:** Captures any parameters already mentioned in the prompt and asks only for the remaining specs via one-requirement-per-tab clickable multiple-choice cards (`(Recommended)` first, custom write-in last): Duration, Aspect Ratio (`16:9`/`9:16`/`1:1`), Resolution (`720p`/`1080p`/`4K`), Scene Type, Colour Theme & Style, Voiceover, Background Music, Event Animation & Action Sounds (SFX), and Reference Attachments.
- **Fast-Path Skill Operations (`scripts/skill_ops.py`):** Cross-platform CLI and chat flags (`--doctor`, `--update`, `--install`, `--version`, `--status`, `--resume`, `--clean`, `--qa`, `--test`, `--brands`, `--glossaries`, `--presets`) with composable `--json`, `--compact`, `--quiet`, `--dry-run`, `--force`, `--all`, and `--offline` (`MED_EDU_OFFLINE=1`) modifiers.
- **4 Specialized Visual Modes** *(single mode locked per clip)*:
  1. **Motion Graphic (`motion_graphic`)** — Deferred bundle-once Remotion v4 (React/TypeScript) clinical pathways, PK/PD curves, diagnostic algorithms, and light/dark theme-aware callouts across `16:9`, `9:16`, and `1:1` (`MedicalSceneSquare`) with proportional `720p`/`1080p`/`4K` scaling and TrueType Pillow + FFmpeg fallback.
  2. **Still Image (`still_image`)** — User slides/radiology/histology, NIH Open-i / Wikimedia open medical art, or AI medical illustrations animated with smooth progress-based Ken Burns motion, aspect-preserving padding, and parallel FFmpeg chunk rendering (`--workers`).
  3. **B-Roll Clip (`broll_clip`)** — User clinical/lab clips, Pexels/Pixabay free stock, or optional AI video APIs (Runway Gen-4 Turbo / Kling AI / Veo) with frame-rate/aspect normalization, parallel `--workers`, streaming `https://`-only atomic downloads, and attribution logging.
  4. **3D Anatomy / Specialized Body Part (`3d_anatomy`)** — User-selectable combination of open anatomical 3D meshes (`BodyParts3D` / `Z-Anatomy` / `NIH 3D` `.glb`/`.gltf`/`.obj`+`.mtl` with automatic companion file staging), 8 upgraded procedural Three.js WebGL organ presets (`heart`, `vessel`, `biliary`, `brain`, `kidney`/`nephron`, `lung`, `synapse`/`neuron`, `cell` with automatic `SCHEMATIC 3D MODEL` disclosure badge), and headless Blender Python (`bpy`) photorealistic CGI. Features **anatomical accuracy controls** (opt-in selective `cutaway` planes, locked anatomical `camera.view`, `model_rotation`, `preserve_scale`/`scale_bar`, opt-in `motion: "pulse"`, and custom per-scene `<P>/scenes/<SXX>.mjs`/`.py` hooks), batched single-Chromium multi-scene sessions over a token-gated `127.0.0.1` HTTP server with system Chrome/Edge fallback, and zero-disk-I/O FFmpeg frame piping.
- **Interactive Two-Gate Approval Workflow:**
  - **Gate 1:** Adaptive clip concepts (5 compact concepts expandable to 10 or `MORE` if no script; 3–4 visual treatments if script/audio supplied) selected via a 1-tab clickable card before workspace initialization.
  - **Gate 2:** Mode-specific preview stills (`render_orchestrator.py --preview`), `storyboard.md` with automated WPM/visual-density pedagogy linting, Clinical Fact Diff, and a DOM-XSS-safe interactive `storyboard_viewer.html` (compact JPEG-embedded stills) with per-scene revision loops before unlocking deferred TTS and final MP4 renders.
- **Clinical-Safe Subtitles & 2-Pass `-14 LUFS` Audio Mastering:**
  - Sound modes: `silent` (verified 0 audio streams), `narration_only`, or `narration_sfx_music`, plus independent `--bg-music` (`none`/`ambient_bed`/`custom` via `--music-file`), `--sfx` (`none`/`visual_only`/`subtle_clinical`/`custom` via `--sfx-file`), sidechain-ducked 2-pass `loudnorm` (`-14.0 ± 2.0 LUFS`), narration truncation warnings, and abbreviation-safe chunked TTS (`kokoro`, `gemini`, `elevenlabs`).
  - Subtitles: `off`, `burned_in`, `soft_srt_vtt`, or `both` — Whisper word-aligned / character-weighted non-overlapping cues with proportional `720p`/`1080p`/`4K`/`1:1` ASS typography, locked to a postgraduate medical glossary with multi-word phrase locking, 2+ letter clinical acronym casing (`MI`, `AF`, `CT`, `HFrEF`, `STEMI`, `CYP3A4`), and expanded polarity-flip protection (`hypo-`/`hyper-`, `systolic`/`diastolic`, `anterior`/`posterior`, `medial`/`lateral`, `agonist`/`antagonist`, `benign`/`malignant`, `afferent`/`efferent`).
- **Fast Resumable Execution, Security/PHI Hardening & Automated QA Gate:**
  - Separate `content_hash` and `rendered_hash` tracking (covering scene specs, 3D camera/cutaway/script overrides, `fade_edges`, `asset_path`, and `brand.json`) guarantees crash recovery and exact single-scene re-renders (`--scenes S04`).
  - Hardened against DOM XSS, symlink/path traversal (`resolve_safe_subpath`), unauthorized localhost 3D access (128-bit per-run token), non-HTTPS downloads, and accidental cloud PHI leaks (heuristic PHI warnings + `MED_EDU_OFFLINE=1` enforcement including Whisper).
  - Single-pass lossless stream-copy mastering (`-c:v copy`) when subtitles are not burned in, plus `deliver_qa.py` verifying `CapCut Join: PASS`, resolution, FPS, duration, LUFS, subtitle deliverables, WCAG primary & accent contrast, unresolved clinical/license markers, dark frames, and single-pass FFmpeg contact sheets.

## Quick Start

Install into your Antigravity skills directory:
- **Global scope:** `~/.gemini/skills/med-edu-video-studio/` (or `~/.gemini/config/skills/med-edu-video-studio/`)
- **Workspace scope:** `<repo>/.agents/skills/med-edu-video-studio/`

Run the cross-platform skill diagnostics (`--doctor`), self-updater (`--update`), or engine installer (`--install`):
```bash
# Deep diagnostics (codecs, engines, Python modules, fonts, hardware, API keys)
python3 scripts/skill_ops.py --doctor
python3 scripts/skill_ops.py --doctor --compact --json

# Check or apply skill updates from GitHub
python3 scripts/skill_ops.py --update --dry-run
python3 scripts/skill_ops.py --update

# Install/repair optional Node engines (Remotion + Three.js)
python3 scripts/skill_ops.py --install

# Project lifecycle & catalog shortcuts
python3 scripts/skill_ops.py --status <project_dir> [--compact --json]
python3 scripts/skill_ops.py --resume <project_dir>
python3 scripts/skill_ops.py --clean <project_dir> --dry-run
python3 scripts/skill_ops.py --qa <project_dir>
python3 scripts/skill_ops.py --brands | --glossaries [--compact] | --presets | --version

# Run the automated end-to-end smoke & regression suite
python3 scripts/skill_ops.py --test [--quiet]
# Or require live Remotion + Three.js + Blender runtimes:
python3 scripts/skill_ops.py --test --live-engines
```

All `skill_ops.py` inspection commands support `--json` (and `--compact` on `--doctor`, `--status`, `--glossaries`), mutating commands support `--dry-run`, `--test` supports `--quiet`, and `--offline` enforces 100% local mode (`MED_EDU_OFFLINE=1`). Shell wrappers (`bash scripts/setup.sh --check` and `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Check`) also remain available.

## Optional API Keys (Environment Variables Only)

Core local rendering works with **zero paid API keys**. Set any of these environment variables to unlock optional cloud media providers (always confirm clinical text/scans are PHI-de-identified before using cloud APIs):
- `GEMINI_API_KEY` — Gemini TTS (`x-goog-api-key` header) & Imagen/Veo generation
- `ELEVENLABS_API_KEY` — ElevenLabs medical narration TTS
- `PEXELS_API_KEY` / `PIXABAY_API_KEY` — Free clinical/science stock B-roll & stills search
- `RUNWAY_API_KEY` / `KLING_API_KEY` — Optional AI B-roll clip generation
