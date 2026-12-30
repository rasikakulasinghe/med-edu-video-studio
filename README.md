# `med-edu-video-studio` — Medical Educational Video Clip Studio (`v0.2.0`)

An Antigravity / Open Agent Skill for producing **medically accurate, CapCut-ready video clips & sections** from user clinical references (graphics, 3D models, slides, scripts, audio) up to postgraduate level (MD, MBBS, MRCP, USMLE Step 2/3, surgical fellowship, and CME) — across `16:9`, `9:16`, or `1:1` in `720p`, `1080p`, or `4K`, ready to assemble on a **CapCut** timeline.

## Documentation

- **[User Guide (`docs/USER_GUIDE.md`)](./docs/USER_GUIDE.md)** — Complete setup instructions (macOS, Linux, Windows), optional API/engine configuration, interactive workflow walkthrough, and 5 postgraduate medical examples.
- **[Developer Architecture Guide (`docs/ARCHITECTURE.md`)](./docs/ARCHITECTURE.md)** — System architecture, token-hygiene budget, `content_hash` / `rendered_hash` caching internals, module contracts, 2-pass FFmpeg DSP graphs, and extension guides.
- **[Changelog & Release Notes (`CHANGELOG.md`)](./CHANGELOG.md)** — Full versioned release history (`v0.2.0`, `v0.1.0`).
- **[Agent Runbook (`SKILL.md`)](./SKILL.md)** — Compact progressive-disclosure entrypoint (~120 lines) with fast-path skill operation dispatch and one-requirement-per-tab clickable cards.

## Key Capabilities

- **CapCut-Ready Modular Clip Production:** Always produces clean CFR H.264 `yuv420p` MP4 clips/sections (`+faststart`, `48 kHz` audio or clean silent track, optional CapCut-compatible `.srt` captions, and separate `build/voice.wav` stem) grounded in the user's clinical references.
- **Capture-Provided & Full 9-Requirement Intake:** Captures any parameters already mentioned in the prompt and asks only for the remaining specs via one-requirement-per-tab clickable multiple-choice cards (`(Recommended)` first, custom write-in last): Duration, Aspect Ratio (`16:9`/`9:16`/`1:1`), Resolution (`720p`/`1080p`/`4K`), Scene Type, Colour Theme & Style, Voiceover, Background Music, Event Animation & Action Sounds (SFX), and Reference Attachments.
- **Fast-Path Skill Operations (`scripts/skill_ops.py`):** Cross-platform CLI and chat flags (`--doctor`, `--update`, `--install`, `--version`, `--status`, `--resume`, `--clean`, `--qa`, `--test`, `--brands`, `--glossaries`, `--presets`) with composable `--json`, `--dry-run`, and `--offline` (`MED_EDU_OFFLINE=1`) modifiers.
- **4 Specialized Visual Modes** *(single mode locked per video)*:
  1. **Motion Graphic** — Bundle-once Remotion v4 (React/TypeScript) clinical pathways, PK/PD curves, diagnostic algorithms, and light/dark theme-aware callouts, with TrueType Pillow + FFmpeg fallback.
  2. **Still Image** — User slides/radiology/histology, NIH Open-i / Wikimedia open medical art, or AI medical illustrations animated with smooth progress-based Ken Burns motion and aspect-preserving padding.
  3. **B-Roll Clip** — User clinical/lab clips, Pexels/Pixabay free stock, or optional AI video APIs (Runway Gen-4 Turbo / Kling AI / Veo) with frame-rate/aspect normalization, streaming atomic downloads, and attribution logging.
  4. **3D Anatomy / Specialized Body Part** — User-selectable combination of open anatomical 3D meshes (`BodyParts3D` / `Z-Anatomy` / `NIH 3D` glTF/GLB/OBJ auto-centered and normalized in Three.js or Blender), 8 procedural Three.js WebGL organ presets (`heart`, `vessel`, `biliary`, `brain`, `kidney`/`nephron`, `lung`, `synapse`/`neuron`, `cell`) served via local HTTP/importmap with system Chrome/Edge fallback and zero-disk-I/O FFmpeg frame piping, and headless Blender Python (`bpy`) photorealistic CGI.
- **Interactive Two-Gate Approval Workflow:**
  - **Gate 1:** Adaptive idea suggestions (5–10 postgraduate concepts if no script; 3–5 visual/pedagogical treatments if script/audio is provided).
  - **Gate 2:** Mode-specific preview stills (`render_orchestrator.py --preview`), `storyboard.md`, and a lightweight HTML-escaped interactive `storyboard_viewer.html` (compact JPEG-embedded stills) with per-scene revision loops before unlocking MP4 renders.
- **Clinical-Safe Subtitles & 2-Pass `-14 LUFS` Audio Mastering:**
  - Sound modes: `silent` (verified 0 audio streams), `narration_only`, or `narration_sfx_music` (sidechain-ducked clinical ambient bed mastered via 2-pass `loudnorm` to `-14.0 ± 2.0 LUFS`), plus chunked long-lecture TTS (`kokoro`, `gemini`, `elevenlabs`).
  - Subtitles: `off`, `burned_in`, `soft_srt_vtt`, or `both` — Whisper word-aligned / character-weighted non-overlapping cues locked to a postgraduate medical glossary with clinical polarity-flip protection (never swaps `hypo-`/`hyper-`, `afferent`/`efferent`, etc.) and exact acronym casing (`HFrEF`, `STEMI`, `CYP3A4`).
- **Fast Resumable Execution & Automated QA Gate:**
  - Separate `content_hash` and `rendered_hash` tracking (including relative `asset_path` and `brand.json` changes) guarantees crash recovery and accurate single-scene re-renders (`--scenes S04`).
  - Single-pass lossless stream-copy mastering (`-c:v copy`) when subtitles are not burned in, plus `deliver_qa.py` checking resolution, FPS, duration, LUFS, subtitle deliverables, WCAG primary & accent contrast, unresolved clinical/license markers, dark frames, and a final contact sheet.

## Quick Start

Install into your Antigravity skills directory:
- **Global scope:** `~/.gemini/skills/med-edu-video-studio/` (or `~/.gemini/config/skills/med-edu-video-studio/`)
- **Workspace scope:** `<repo>/.agents/skills/med-edu-video-studio/`

Run the cross-platform skill diagnostics (`--doctor`), self-updater (`--update`), or engine installer (`--install`):
```bash
# Deep diagnostics (codecs, engines, Python modules, fonts, hardware, API keys)
python3 scripts/skill_ops.py --doctor

# Check or apply skill updates from GitHub
python3 scripts/skill_ops.py --update --dry-run
python3 scripts/skill_ops.py --update

# Install/repair optional Node engines (Remotion + Three.js)
python3 scripts/skill_ops.py --install

# Project lifecycle & catalog shortcuts
python3 scripts/skill_ops.py --status <project_dir>
python3 scripts/skill_ops.py --resume <project_dir>
python3 scripts/skill_ops.py --clean <project_dir> --dry-run
python3 scripts/skill_ops.py --qa <project_dir>
python3 scripts/skill_ops.py --brands | --glossaries | --presets | --version

# Run the automated end-to-end smoke & regression suite
python3 scripts/skill_ops.py --test
# Or require live Remotion + Three.js + Blender runtimes:
python3 scripts/skill_ops.py --test --live-engines
```

All `skill_ops.py` inspection commands support `--json`, mutating commands support `--dry-run`, and `--offline` enforces 100% local mode (`MED_EDU_OFFLINE=1`). Shell wrappers (`bash scripts/setup.sh --check` and `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Check`) also remain available.

## Optional API Keys (Environment Variables Only)

Core local rendering works with **zero paid API keys**. Set any of these environment variables to unlock optional cloud media providers:
- `GEMINI_API_KEY` — Gemini TTS (`x-goog-api-key` header) & Imagen/Veo generation
- `ELEVENLABS_API_KEY` — ElevenLabs medical narration TTS
- `PEXELS_API_KEY` / `PIXABAY_API_KEY` — Free clinical/science stock B-roll & stills search
- `RUNWAY_API_KEY` / `KLING_API_KEY` — Optional AI B-roll clip generation
