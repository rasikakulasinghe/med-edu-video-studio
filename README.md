# `med-edu-video-studio` (`v0.1.0`) — Postgraduate Medical Educational Video Skill

An Antigravity / Open Agent Skill for producing accurate, publication-grade medical educational videos up to postgraduate level (MD, MBBS, MRCP, USMLE Step 2/3, surgical fellowship, and CME).

## Documentation

- **[User Guide (`docs/USER_GUIDE.md`)](./docs/USER_GUIDE.md)** — Complete setup instructions (macOS, Linux, Windows), optional API/engine configuration, interactive workflow walkthrough, and 5 real postgraduate medical examples.
- **[Developer Architecture Guide (`docs/ARCHITECTURE.md`)](./docs/ARCHITECTURE.md)** — System architecture, state machine & SHA-256 caching internals, module contracts, FFmpeg DSP graphs, and step-by-step guides to adding new visual modes, 3D engines, TTS providers, glossaries, and QA rules.
- **[Changelog (`CHANGELOG.md`)](./CHANGELOG.md)** — Release history (`v0.1.0`).
- **[Agent Runbook (`SKILL.md`)](./SKILL.md)** — Primary progressive-disclosure entrypoint loaded by Antigravity and compatible Agent Skills runtimes.

## Key Capabilities

- **Flexible Intake:** Start with script + audio, script only, audio only, or a bare clinical topic + target duration.
- **4 Specialized Visual Modes** *(single mode locked per video)*:
  1. **Motion Graphic** — Remotion (React/TypeScript) clinical pathways, PK/PD curves, diagnostic algorithms, tables, and callouts (with deterministic Pillow/FFmpeg fallback).
  2. **Still Image** — User slides/radiology/histology, NIH Open-i / Wikimedia open medical art, or AI medical illustrations animated with Ken Burns motion and aspect-preserving padding.
  3. **B-Roll Clip** — User clinical/lab clips, Pexels/Pixabay free stock, or optional AI video APIs (Veo/Runway/Kling) with frame-rate/aspect normalization and attribution logging.
  4. **3D Anatomy / Specialized Body Part** — User-selectable combination of open anatomical 3D meshes (`BodyParts3D` / `Z-Anatomy` / `NIH 3D` glTF/GLB in Three.js or Blender), procedural Three.js/WebGL cellular/micro animations, and Blender Python (`bpy`) photorealistic CGI.
- **Interactive Two-Gate Approval Workflow:**
  - **Gate 1:** Adaptive idea suggestions (5–10 postgraduate concepts if no script; 3–5 visual/pedagogical treatments if script/audio is provided).
  - **Gate 2:** Text + Image storyboard preview (`storyboard.md` + self-contained interactive `storyboard_viewer.html` with real per-scene preview stills and scene-level edit/regenerate loop).
- **Full Audio & Subtitle Matrix:** Silent, narration-only, or narration + subtle clinical ambient bed (`-14 LUFS` sidechain-ducked); subtitles off, burned-in, soft `.srt`/`.vtt`, or both — locked to a postgraduate medical specialty glossary.
- **Resumable Scene-Level Architecture:** Powered by `project.json` SHA-256 content hashing so 30 s shorts and 15+ min postgraduate lectures render chunk-by-chunk and support single-scene revisions without re-rendering untouched scenes.

## Quick Start

Install into your Antigravity skills directory:
- **Workspace scope:** `<repo>/.agents/skills/med-edu-video-studio/`
- **Global scope:** `~/.gemini/config/skills/med-edu-video-studio/`

Run the cross-platform preflight check:
```bash
# macOS / Linux
bash scripts/setup.sh --check

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Check
```

Run the automated end-to-end smoke test:
```bash
python3 evals/workflow_smoke_test.py
```

## Optional API Keys (Environment Variables Only)

Core local rendering works with **zero paid API keys**. Set any of these environment variables to unlock optional cloud media providers:
- `GEMINI_API_KEY` — Gemini TTS & Imagen/Veo generation
- `ELEVENLABS_API_KEY` — ElevenLabs medical narration TTS
- `PEXELS_API_KEY` / `PIXABAY_API_KEY` — Free clinical/science stock B-roll search
- `RUNWAY_API_KEY` / `KLING_API_KEY` — Optional AI B-roll generation
