# Changelog

All notable changes to `med-edu-video-studio` are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/).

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
