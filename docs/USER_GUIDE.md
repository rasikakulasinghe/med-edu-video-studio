# User Guide — `med-edu-video-studio` (`v0.2.0`)

Welcome to **Medical Education Video Studio (`med-edu-video-studio`)** — an interactive Antigravity / Open Agent Skill for producing **medically accurate, CapCut-ready video clips & sections** grounded in your clinical references (graphics, 3D models, slides, scripts, audio) up to postgraduate level (MBBS, MD, MRCP, USMLE Step 2/3, surgical fellowship, and CME) across `16:9`, `9:16`, or `1:1` in `720p`, `1080p`, or `4K`.

---

## Table of Contents

1. [How the Interactive Workflow Works](#1-how-the-interactive-workflow-works)
2. [Prerequisites & Installation](#2-prerequisites--installation)
3. [Optional Engines, Speech Models & API Keys](#3-optional-engines-speech-models--api-keys)
4. [Choosing Your Clip Requirements (CapCut-Ready Production)](#4-choosing-your-clip-requirements-capcut-ready-production)
5. [Understanding the Two Approval Gates](#5-understanding-the-two-approval-gates)
6. [Step-by-Step Real-World Examples](#6-step-by-step-real-world-examples)
   - [Example 1 — Cardiology Lecture Section (Script + Audio, 16:9 Motion Graphic)](#example-1--cardiology-lecture-section-script--audio-169-motion-graphic)
   - [Example 2 — Surgical 3D Anatomy Short (Topic Only, 9:16 3D Anatomy)](#example-2--surgical-3d-anatomy-short-topic-only-916-3d-anatomy)
   - [Example 3 — Silent Radiology Teaching Clip (Still Images + Burned-In Captions)](#example-3--silent-radiology-teaching-clip-still-images--burned-in-captions)
   - [Example 4 — Critical Care B-Roll Clip & Post-Render Single-Scene Edit](#example-4--critical-care-b-roll-clip--post-render-single-scene-edit)
   - [Example 5 — Creating a Custom Institutional Brand Kit](#example-5--creating-a-custom-institutional-brand-kit)
7. [Direct CLI Usage Reference](#7-direct-cli-usage-reference)
8. [Troubleshooting & FAQ](#8-troubleshooting--faq)

---

## 1. How the Interactive Workflow Works

Unlike "one-shot" video scripts that burn time rendering something inaccurate, `med-edu-video-studio` enforces a clinician-controlled **6-stage pipeline with two mandatory approval checkpoints** and **one-requirement-per-tab clickable multiple-choice cards** for every user input:

```text
Stage 0: Silent Preflight (--doctor --compact --json runs silently; warns only on missing tools or heavy 3D/4K CPU fallbacks)
   │
Stage 1: Capture Provided & Ask Remaining Requirements (captures specs from your prompt; asks only missing items from the 9-requirement checklist via clickable cards; skips only if all 9 are given)
   │
Stage 2: Adaptive Clip Concepts ───────► [HARD STOP GATE 1: 1-line Spec Banner + 5 compact concepts or 3–4 script treatments + 1-tab clickable picker]
   │
Stage 3: Init, Refs & Storyboard ──────► [HARD STOP GATE 2: Pacing/density lint + Clinical Fact Diff + HTML viewer + 1-tab approval card; AI TTS deferred until approved]
   │
Stage 4: Post-Gate-2 Audio Lock (if TTS) + Resumable Render (skips unchanged chunks via rendered_hash; parallel --workers & batched 3D)
   │
Stage 5: Subtitles, 2-Pass -14 LUFS / Silent Mastering & Automated QA Gate (verifies CapCut Join: PASS, LUFS, WCAG & contact sheet)
   │
Stage 6: CapCut-Ready Handover (final.mp4, .srt, build/voice.wav stem, clinical_facts.md, contact sheet) + 1-tab Next-Action Card
```

Key clinical safeguards built into every project:
- **CapCut-Ready Modular Clips:** Every output is mastered as a clean constant-frame-rate H.264 High `yuv420p` BT.709 `SAR 1:1` 1s-GOP `+faststart` MP4 (`48 kHz` stereo AAC-LC or true silent `-an`) with clean full-frame clip edges (no forced fade-to-black unless `scene.fade_edges: true`), optional CapCut-ready `.srt` captions, and a separate `build/voice.wav` stem when narrated.
- **User References & Clinical Accuracy First:** Your attached graphics, 3D models, slides, scripts, dosing, and guidelines are treated as primary ground truth. Supplemental claims added by the agent are verified against PubMed / OpenAlex / specialty guidelines and logged in `clinical_facts.md`.
- **Single Visual Mode per Clip:** You lock **one** visual mode per clip (`motion_graphic`, `still_image`, `broll_clip`, or `3d_anatomy`) so the visual grammar stays cohesive and clinical.
- **Anatomically Accurate 3D Controls:** Imported anatomical `.glb`/`.gltf`/`.obj`+`.mtl` meshes are never blindly sliced or rhythmically deformed — `cutaway` planes and pulsatile `motion` are strictly opt-in, anatomical `camera.view` presets lock orientation, `scale_bar` / `preserve_scale` maintain physical context, and procedural presets automatically display a `SCHEMATIC 3D MODEL (NOT DIAGNOSTIC MESH)` disclosure badge.
- **Multi-Word & Polarity-Safe Medical Spelling Lock:** Every project builds a `glossary.json` from pluggable specialty dictionaries + your script. Subtitles lock multi-word clinical phrases (`Terminologia Anatomica`, `PAS stain`), exact 2+ letter clinical acronyms (`MI`, `AF`, `CT`, `HFrEF`, `STEMI`, `CYP3A4`), and fix genuine typos (*pheochromocitoma* → *pheochromocytoma*) while **never** swapping clinically opposite terms (`hypo-`/`hyper-`, `systolic`/`diastolic`, `anterior`/`posterior`, `medial`/`lateral`, `agonist`/`antagonist`, `benign`/`malignant`, `afferent`/`efferent`, `abduction`/`adduction`) or valid grammatical inflections (`ischemic` vs `ischemia`).
- **PHI Safety & Offline Enforcement:** Heuristic PHI warnings check scripts/inputs before calling cloud TTS or AI video APIs, API keys live strictly in environment variables, and `--offline` (`MED_EDU_OFFLINE=1`) blocks all network calls (including Whisper model downloads).

---

## 2. Prerequisites & Installation

### 2.1 Core System Requirements (100% Free & Local)

| Tool | Required For | Install (Ubuntu/Debian) | Install (macOS) | Install (Windows) |
| :--- | :--- | :--- | :--- | :--- |
| **Python 3.10+** + **Pillow** *(required)* | All CLI scripts, TrueType previews, contact sheets | `sudo apt install python3 python3-pil` | `brew install python && pip3 install pillow` | `winget install Python.Python.3.12 && pip install pillow` |
| **FFmpeg & FFprobe** *(required)* | Video encoding, Ken Burns, 2-pass `-14 LUFS` audio/music/SFX mix, subtitles, QA | `sudo apt install ffmpeg` | `brew install ffmpeg` | `winget install Gyan.FFmpeg` |
| **Node.js 20+ & npm** *(optional)* | Live Remotion (`motion_graphic`) and Three.js (`3d_anatomy`) engines | `sudo apt install nodejs npm` | `brew install node` | `winget install OpenJS.NodeJS` |
| **Chrome / Chromium** *(optional)* | Headless rendering for Remotion & Three.js | `google-chrome` or `chromium` | Chrome / Edge | Chrome / Edge |

> **Windows Compatibility Notes:** Keep the skill folder on a short path (e.g., `C:\med-edu-video-studio` or `~/.gemini/config/skills/med-edu-video-studio`) if using headless Chromium/Remotion on Windows. `render_orchestrator.py` automatically resolves `npx.cmd`, `node.exe`, and `blender.exe`, `skill_ops.py --doctor` checks standard Windows Chrome/Edge installation paths, UTF-8 console stdio is configured automatically, and `engine/threejs-anatomy/render_3d.mjs` serves assets over a token-gated `127.0.0.1` HTTP server with automatic fallback to system Chrome or Edge if Playwright's bundled Chromium is not installed. Project folder names containing spaces, apostrophes (e.g., `Dr. O'Connor's Lecture`), or punctuation are handled safely across FFmpeg concat and subtitle burn-in.

### 2.2 Installing the Skill into Antigravity

Clone or copy `med-edu-video-studio/` into one of Antigravity's discovered skill locations:

- **Global (available in every workspace):**
  ```bash
  git clone https://github.com/rasikakulasinghe/med-edu-video-studio.git ~/.gemini/skills/med-edu-video-studio
  # Or in ~/.gemini/config/skills/med-edu-video-studio depending on your Antigravity setup
  ```
- **Project / Workspace specific:**
  ```bash
  git clone https://github.com/rasikakulasinghe/med-edu-video-studio.git <your-project>/.agents/skills/med-edu-video-studio
  ```

### 2.3 Running Diagnostics (`--doctor`) & Keeping Updated (`--update`)

Verify your environment, FFmpeg codecs (`libx264`, `aac`, `libass`), Python `Pillow` (`PIL`), render engines, fonts, disk space, and hardware acceleration mode on any OS (macOS, Linux, or Windows):

```bash
# Deep cross-platform diagnostics (recommended)
python3 ~/.gemini/skills/med-edu-video-studio/scripts/skill_ops.py --doctor

# Minimal token-efficient JSON payload (used by Stage 0 silent preflight)
python3 ~/.gemini/skills/med-edu-video-studio/scripts/skill_ops.py --doctor --compact --json

# Check for or apply updates from GitHub (safely guards dirty trees & detached HEAD)
python3 ~/.gemini/skills/med-edu-video-studio/scripts/skill_ops.py --update --dry-run
python3 ~/.gemini/skills/med-edu-video-studio/scripts/skill_ops.py --update
```

Legacy shell wrappers (which also verify required Pillow/`PIL`) remain available:
- **macOS / Linux:** `bash ~/.gemini/skills/med-edu-video-studio/scripts/setup.sh --check`
- **Windows PowerShell:** `powershell -ExecutionPolicy Bypass -File "$HOME\.gemini\skills\med-edu-video-studio\scripts\setup.ps1" -Check`

Example healthy `--doctor` output:
```text
=== med-edu-video-studio Doctor (v0.2.0 | Linux/x86_64) ===
Skill Root : /home/user/.gemini/skills/med-edu-video-studio (git: main@970ed68)

Core Dependencies (Required):
  [OK     ] python3          -> 3.12.16 (/usr/bin/python3)
  [OK     ] ffmpeg           -> /usr/bin/ffmpeg [libx264=OK, aac=OK, libass=OK]
  [OK     ] ffprobe          -> /usr/bin/ffprobe
  [OK     ] Pillow (PIL)     -> installed

Optional Render Engines & Tools:
  [OK     ] node             -> v22.23.5 (/usr/bin/node)
  [OK     ] npm / npx        -> /usr/bin/npm
  [OK     ] chrome/edge      -> /usr/bin/google-chrome
  [ABSENT ] blender (3D)     -> not found
  [READY  ] remotion engine  -> engine/remotion-template/node_modules
  [READY  ] three.js engine  -> three=OK, playwright=OK

Hardware & Environment:
  Compute : 4 cores | CPU fallback (REMOTION_GL=swangle, SwiftShader, Cycles-CPU)
  Disk    : 84.8 GB free
  API Keys: none set (100% local free mode)

Doctor Result: OK
```

---

## 3. Optional Engines, Speech Models & API Keys

Core local rendering works out of the box with **zero paid API keys** and zero Node.js installs required. Install only the optional components you want:

### 3.1 Optional Rendering Engines
- **Remotion & Three.js Node dependencies** (unlocks deferred bundle-once React motion graphics across `16:9` / `9:16` / `1:1` `MedicalSceneSquare` with `720p`/`1080p`/`4K` proportional scaling, plus batched headless WebGL 3D anatomy supporting `.glb`/`.gltf`/`.obj`+`.mtl` meshes, 8 upgraded procedural organ presets, anatomical accuracy controls, and custom `<P>/scenes/<SXX>.mjs` scene scripts):
  ```bash
  # Cross-platform (macOS, Linux, Windows)
  python3 scripts/skill_ops.py --install
  # Or via shell wrappers:
  # bash scripts/setup.sh --install
  # powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Install
  ```
- **Blender 3.x / 4.x / 5.x CLI** (unlocks `blender_bpy` photorealistic CGI 3D anatomy with automatic headless Cycles-CPU fallback, imported `.glb`/`.gltf`/`.obj` mesh auto-scaling, opt-in cutaway/camera/rotation controls, and custom `<P>/scenes/<SXX>.py` scene scripts):
  - Ubuntu: `sudo apt install blender` or download from [blender.org](https://www.blender.org/download/)
  - macOS: `brew install --cask blender`
  - Windows: `winget install BlenderFoundation.Blender`

### 3.2 Optional Local Speech & Alignment Models
- **Local Word-Level Transcription (`faster-whisper`):** Used by `audio_pipeline.py` to generate exact word timestamps (`build/words.json`), which `subtitle_engine.py` uses to synchronize cues (honors `MED_EDU_OFFLINE=1` with `local_files_only=True`):
  ```bash
  pip install faster-whisper
  ```
- **Free Offline Neural Narration (`kokoro`):** Auto-resampled to 48 kHz mono WAV and works in `--offline` mode:
  ```bash
  pip install kokoro soundfile numpy
  ```

### 3.3 Optional Cloud API Keys (Environment Variables Only)

Never paste keys into chat or commit them inside project files. Always verify clinical scripts, slides, and scans are **PHI-de-identified** before calling cloud TTS or AI video APIs (`audio_pipeline.py` and `asset_fetch.py` also run heuristic PHI checks and block all cloud requests when `--offline` / `MED_EDU_OFFLINE=1` is set). Export keys in your shell profile (`~/.bashrc`, `~/.zshrc`, or Windows Environment Variables):

| Environment Variable | Unlocks |
| :--- | :--- |
| `GEMINI_API_KEY` | Gemini TTS (`--tts gemini`, abbreviation-safe chunking for long scripts, sent via `x-goog-api-key` header) & optional Imagen/Veo |
| `ELEVENLABS_API_KEY` | ElevenLabs medical narration (`--tts elevenlabs`, abbreviation-safe chunking, validated `voice_id`) |
| `PEXELS_API_KEY` | Free clinical/laboratory stock B-roll search (`asset_fetch.py --source pexels`) |
| `PIXABAY_API_KEY` | Free stock medical stills & B-roll (`asset_fetch.py --source pixabay --kind stills\|broll`) |
| `RUNWAY_API_KEY` | AI B-roll generation via Runway Gen-4 Turbo (`--source runway`, text-to-video or `--file` image-to-video) |
| `KLING_API_KEY` | AI B-roll generation via Kling AI (`--source kling`) |

---

## 4. Choosing Your Clip Requirements (CapCut-Ready Production)

Every run produces a **medically accurate video clip or section** built from your references so you can join clips cleanly in **CapCut**. If you provide a simple idea/story, the skill captures anything you already mentioned and asks only for the remaining requirements via **one-requirement-per-tab clickable multiple-choice cards** (`(Recommended)` first, custom write-in last; split into at most 2 concise batches of ≤5 tabs when >5 items are missing):

| Requirement Tab | Options |
| :--- | :--- |
| **1. Clip Duration** | `5–15 s micro-clip` · `15–30 s section` · `30–60 s segment` · `1–3 min module` *(auto-locked if audio uploaded)* |
| **2. Aspect Ratio** | `16:9` (widescreen) · `9:16` (vertical) · `1:1` (square) |
| **3. Resolution** | `1080p` Full HD *(default)* · `4K` UHD · `720p` HD draft |
| **4. Scene Type / Visual Mode** *(1 per clip)* | `3D Anatomy Animation` (`3d_anatomy`: `open_mesh_threejs`, `procedural_threejs`, `blender_bpy`) · `Infographic / Motion Graphic` (`motion_graphic`) · `2D Medical Animation` (`motion_graphic`) · `Still Image` (`still_image`) · `Clinical B-Roll Clip` (`broll_clip`) |
| **5. Colour Theme & Style** | `clinical-dark-studio` · `surgical-high-contrast` · `academic-journal-light` · or custom palette/brand kit |
| **6. Voiceover** | `None / Silent` *(add in CapCut)* · `User-supplied audio` · `AI TTS` (`kokoro` free offline / `gemini` / `elevenlabs`, deferred until after Gate 2) |
| **7. Background Music** | `None / Off` *(score across clips in CapCut)* · `Subtle clinical ambient bed` (ducked `-14 LUFS`) · `User-supplied track` (`--music-file`) |
| **8. Event Animation & Action Sounds (SFX)** | `Visual event animations only` *(silent SFX for CapCut)* · `Visual animations + subtle clinical SFX` · `User-supplied SFX track` (`--sfx-file`) · `Minimal motion / no SFX` |
| **9. Reference Attachments** | User graphics, slides, radiology/histology images, 3D `.glb`/`.gltf`/`.obj`+`.mtl` models, clips, clinical notes/guidelines (`--reference-file`) — or open medical repositories (`NIH Open-i`, `Wikimedia`, `BodyParts3D`, `Z-Anatomy`, `NIH 3D`) |

> **Clean CapCut Join Seams:** Clips omit forced dip-to-black edge fades by default (opt-in per scene with `"fade_edges": true`) and omit unrequested end-cards or cross-clip music bleed so adjacent sections join cleanly on a CapCut timeline.

---

## 5. Understanding the Two Approval Gates

### Clickable Multiple-Choice Cards (All Interactive Steps)
Every user input prompt across Stages 1, 2, 3, and 6 uses **clickable multiple-choice cards** (`ask_question`) with:
- **One requirement per tab** (for example, separate tabs for Duration, Aspect Ratio `16:9`/`9:16`/`1:1`, Resolution, Scene Type, Colour Theme, Voiceover, Background Music, Event Animation/SFX, and Reference Attachments — capturing anything you already stated and asking only for what is missing).
- **`(Recommended)` always listed first** on every tab.
- **Custom write-in input always available last** so you can override any setting, attach custom file paths, or enter exact scene edits directly.

### Gate 1 — Adaptive Clip Concepts (Stage 2)
- **If you provided an idea/story without a script:** The skill presents **5 compact clinical clip concepts** (with a 1-line Spec Banner, hook, visual & reference plan, and clinical takeaway) and immediately opens a **1-tab clickable card** listing the options with `(Recommended)` first, plus `MORE` / `10` choices and custom write-in last (for blends like `2 + 4` or spec overrides).
- **If you ALREADY provided a script or audio:** The skill keeps your medical text intact and presents **3–4 distinct visual & pedagogical treatments** (*Mechanism-First Visual Lecture*, *Clinical Case Correlation*, *High-Yield Board Review*, *Anatomical Deep Dive*) with the same 1-tab clickable card. Workspace initialization (`project_init.py`) happens *after* you pick.

### Gate 2 — Interactive Text + Image Storyboard Preview (Stage 3)
Before rendering any final MP4 (and **before** synthesizing AI TTS so clinical wording edits never waste TTS credits), the skill runs `render_orchestrator.py <P> --preview` followed by `storyboard_build.py <P>` to present a **Gate 2 Review Card** containing:
1. **`storyboard.md` + Pacing & Visual-Density Checks:** Compact scene table plus automatic `lint_storyboard_pedagogy` checks flagging rushed (`> 165 WPM`) / slow (`< 95 WPM`) scenes or cluttered slides (`> 18` on-screen words or `> 4` callouts).
2. **Clinical Fact Diff:** Explicitly separates your supplied ground-truth facts from supplemental verified claims (with PMIDs / specialty guidelines) and flags any unverified items at the top.
3. **`storyboard_viewer.html`:** Lightweight self-contained HTML viewer (compact 768px JPEG-embedded preview stills and full HTML escaping for clinical expressions like `AVA < 1.0 cm²` and `LVP > 180 mmHg`).

Inside `storyboard_viewer.html`, you can:
- Switch between **Cards (Image + Text)** and **Compact Table** views.
- Click scenes on the **Timeline Strip** to jump straight to any segment.
- Click **Approve Scene** or **Flag Edit** and type scene-specific notes (updates scene status live as you type).
- Click **Copy Approval / Edit Summary** (with automatic fallback if browser clipboard access is restricted) and paste it back into chat.

**Clickable Gate 2 Picker:** Immediately below the review card, a 1-tab clickable card offers `(Recommended) Approve storyboard & start rendering` first, edit/regenerate choices, and custom write-in last (e.g. `S02: 6s; S03: AVA < 1.0 cm²`). Only after you explicitly approve (`storyboard_build.py <P> --approve`) does Stage 4 synthesize deferred TTS (if used) and render `output/final.mp4`.

---

## 6. Step-by-Step Real-World Examples

### Example 1 — Cardiology Lecture Section (Script + Audio, 16:9 Motion Graphic)

**Scenario:** A cardiology fellow has recorded a 3-minute narration (`as_hemodynamics.mp3`) with a finished script (`as_script.txt`) and wants a clean 1080p widescreen CapCut-ready lecture section with dry narration and both burned-in and `.srt`/`.vtt` captions.

**Prompt to Antigravity:**
> Use `med-edu-video-studio` to create a 16:9 1080p 30fps `motion_graphic` clip from `/work/as_script.txt` and `/work/as_hemodynamics.mp3`. Specialty: cardiology. Sound: `narration_only`, no background music, visual-only event animations. Subtitles: `both`. Brand preset: `academic-journal-light`.

**What happens step by step:**
1. **Gate 1 (Visual Treatments):** Because a script and audio are already provided, Antigravity captures all specs, displays the 1-line Spec Banner, pitches **3–4 visual treatments**, opens a **1-tab clickable card**, and stops. You pick `(Recommended) Option 1`.
2. **Workspace Init & Audio Lock:** After Gate 1 selection, runs `project_init.py`, normalizes `as_hemodynamics.mp3` → `build/voice.wav`, locks exact duration to the recording, and builds `glossary.json` (cardiology terms, 2+ letter acronyms, and multi-word phrases locked).
3. **Gate 2 (Storyboard):** Runs `render_orchestrator.py --preview` (Remotion `--still` or TrueType Pillow fallback) and `storyboard_build.py` to present the Gate 2 Review Card (summary strip, compact scene table, pedagogy lint, Clinical Fact Diff, and `storyboard_viewer.html`) with a 1-tab approval card, and stops. You clarify `"Mean Gradient >= 40 mmHg"` in `S03` and approve the updated preview.
4. **Execution & CapCut Handover:** Bundles Remotion once after approval and renders each scene chunk, builds glossary-locked `output/subtitles.srt` & `.vtt`, masters `output/final.mp4` (`narration_only`, 2-pass `-14.0 LUFS`, burned-in captions, clean join edges), passes `deliver_qa.py` (`CapCut Join: PASS`), and hands over the files (`final.mp4`, `.srt`, `build/voice.wav` stem, `clinical_facts.md`, `contact_sheet_final.jpg`) plus a clickable next-action card.

---

### Example 2 — Surgical 3D Anatomy Short (Topic Only, 9:16 3D Anatomy)

**Scenario:** A surgical educator wants a 60-second vertical 9:16 explainer clip on the **Critical View of Safety (Triangle of Calot)** using open anatomical 3D meshes or the built-in `biliary` procedural preset in Three.js, with Gemini TTS narration and subtle ambient sound.

**Prompt to Antigravity:**
> Using `med-edu-video-studio`, create a 60-second 9:16 1080p vertical `3d_anatomy` clip for general surgery residents on the Critical View of Safety in laparoscopic cholecystectomy. Use `open_mesh_threejs` + `procedural_threejs`. Voice: Gemini TTS; Music: subtle clinical ambient bed; SFX: visual + subtle clinical SFX. Subtitles: `burned_in`. Brand: `surgical-high-contrast`.

**What happens step by step:**
1. **Gate 1 (Clip Concepts):** Since no script was supplied, Antigravity pitches **5 compact surgical clip concepts** with a **1-tab clickable card** (`(Recommended)` first, plus `MORE` / `10` and custom write-in) and stops. You pick Option 2.
2. **Workspace Init & Draft Timing (Deferred TTS):** Initializes the workspace, drafts the 60 s script grounded in SAGES Safe Cholecystectomy guidelines, logs every anatomical landmark and citation in `clinical_facts.md`, and runs `audio_pipeline.py <P> --estimate-only` so wording edits at Gate 2 never waste TTS credits.
3. **3D Preview & Anatomical Accuracy Controls:** Stages open `.glb`/`.gltf`/`.obj`+`.mtl` meshes into `assets/meshes/` (or selects `anatomy_preset: "biliary"` for procedural WebGL, which displays `SCHEMATIC 3D MODEL (NOT DIAGNOSTIC MESH)`), sets anatomical `camera.view: "anterior"` and opt-in selective `cutaway` only where needed, and runs `render_orchestrator.py --preview` to capture fast 3D viewport stills.
4. **Gate 2 Approval → Deferred TTS → Batched 3D Render:** After you approve the 9:16 safe-zone preview frames in `storyboard_viewer.html`, Stage 4 runs `audio_pipeline.py <P> --tts gemini` (syncing scene durations if drift `> 1.5 s`), renders all Three.js scenes in a single batched Chromium session piping frames straight into FFmpeg H.264, `audio_master.py` mixes the 2-pass `-14.0 LUFS` ducked ambient bed + subtle clinical transition SFX and burns safe-zone captions (above bottom 280 px), and `deliver_qa.py` verifies every check including `CapCut Join: PASS`.

---

### Example 3 — Silent Radiology Teaching Clip (Still Images + Burned-In Captions)

**Scenario:** A pulmonology faculty member wants a **silent** 90-second 16:9 kiosk/LMS/CapCut teaching clip comparing UIP vs NSIP patterns on HRCT using their own de-identified CT plates plus NIH Open-i reference figures.

**Prompt to Antigravity:**
> Build a 90-second 16:9 1080p `still_image` clip with `med-edu-video-studio` comparing UIP vs NSIP HRCT chest patterns for pulmonary fellows. Use my de-identified scans in `/work/hrct_plates/` and fetch open reference figures from NIH Open-i if needed. Voice: none/silent. Music: none. SFX: visual event animations only. Subtitles: `burned_in`. Brand: `surgical-high-contrast`.

**Key behaviors in this mode:**
- `--reference-file` / `asset_fetch.py --source register` imports your de-identified plates (preventing filename collisions) and logs them in `assets_license.md`; `--source openi` searches NIH Open-i for CC/open-access figures with automatic PMID attribution.
- Because `sound == silent`, scene pacing is budgeted for comfortable postgraduate reading (`<= 190 WPM`), and `audio_master.py` outputs a true silent MP4 (`-an`), verified by `deliver_qa.py` (`0 audio streams`, `CapCut Join: PASS`).
- Diagnostic scan aspect ratios are never stretched — images are padded cleanly onto `#07090D` with smooth progress-based Ken Burns zoom and rendered in parallel across CPU cores (`--workers`).

---

### Example 4 — Critical Care B-Roll Clip & Post-Render Single-Scene Edit

**Scenario:** You finished a 4-minute `broll_clip` module on **Surviving Sepsis Campaign 1-Hour Bundle**, and after reviewing `output/final.mp4`, a reviewer asks to update the vasopressor target text in **Scene S04** only.

**How single-scene incremental revision works:**
1. Update only `S04` in `storyboard.json` (e.g., `"Target MAP >= 65 mmHg; start norepinephrine early"`).
2. Re-render **only Scene S04** (or run `skill_ops.py --resume ./sepsis-bundle` — `rendered_hash` automatically detects only `S04` changed):
   ```bash
   python3 <skill>/scripts/render_orchestrator.py ./sepsis-bundle --scenes S04
   python3 <skill>/scripts/subtitle_engine.py ./sepsis-bundle
   python3 <skill>/scripts/audio_master.py ./sepsis-bundle
   python3 <skill>/scripts/deliver_qa.py ./sepsis-bundle
   ```
3. Scenes `S01`–`S03` and `S05`–`S12` keep their matching `rendered_hash` and are **skipped instantaneously**, and when subtitles are not burned in, `audio_master.py` concatenates via lossless `-c:v copy` in under a second!

---

### Example 5 — Creating a Custom Institutional Brand Kit

Create a reusable brand kit for your hospital department or medical YouTube channel once, preview its WCAG contrast score, and apply it to any project:

```bash
# 1. Create custom kit cloning the dark clinical preset (hex colors & logo path are validated)
python3 <skill>/scripts/brand_kit.py new "Colombo Surgery Grand Rounds" \
  --base clinical-dark-studio \
  --institution "Department of Surgery · Postgraduate Teaching" \
  --accent "#22D3EE" \
  --accent2 "#F59E0B" \
  --logo /path/to/department_crest.png

# 2. Generate a TrueType visual preview card & check WCAG contrast
python3 <skill>/scripts/brand_kit.py preview colombo-surgery-grand-rounds \
  --out ./colombo_brand_preview.png

# 3. Apply to an existing project (automatically invalidates cached renders via brand.json hash)
python3 <skill>/scripts/brand_kit.py apply colombo-surgery-grand-rounds ./my-video-project
```

---

## 7. Direct CLI Usage Reference

### 7.1 Skill Operation Parameters (`scripts/skill_ops.py`)

You can invoke these operational flags directly in chat (e.g. `/med-edu-video-studio --doctor`) or from the terminal to bypass Stages 1–6:

```bash
# Maintenance & Diagnostics
python3 <skill>/scripts/skill_ops.py --doctor [--compact] [--json] [--offline]
python3 <skill>/scripts/skill_ops.py --update [--dry-run] [--force] [--json]
python3 <skill>/scripts/skill_ops.py --install [--dry-run]
python3 <skill>/scripts/skill_ops.py --version [--json]

# Project Inspection, Resumption & Housekeeping
python3 <skill>/scripts/skill_ops.py --status <P> [--compact] [--json]
python3 <skill>/scripts/skill_ops.py --resume <P> [--dry-run] [--offline]
python3 <skill>/scripts/skill_ops.py --clean <P> [--dry-run] [--all]
python3 <skill>/scripts/skill_ops.py --qa <P> [--json]

# Verification & Built-In Catalogs
python3 <skill>/scripts/skill_ops.py --test [--quiet] [--live-engines] [--offline]
python3 <skill>/scripts/skill_ops.py --brands [--json]
python3 <skill>/scripts/skill_ops.py --glossaries [--specialty cardiology] [--compact] [--json]
python3 <skill>/scripts/skill_ops.py --presets [--json]
```

### 7.2 Stage-by-Stage Pipeline Commands

Every stage can also be driven manually from the terminal (`<skill>` = skill folder, `<P>` = your project folder):

```bash
# Initialize CapCut-ready clip workspace (16:9 / 9:16 / 1:1; 720p / 1080p / 4k)
python3 <skill>/scripts/project_init.py <P> \
  --title "Mechanism of SGLT2 Inhibitors in HFrEF" \
  --mode motion_graphic --scene-style infographic \
  --aspect 16:9 --resolution 1080p --fps 30 --duration 45 \
  --sound narration_sfx_music --bg-music ambient_bed --sfx visual_only \
  --subtitles soft_srt_vtt --specialty pharmacology --level postgraduate \
  --brand clinical-dark-studio \
  --reference-file ./guideline_diagram.png
  # Optional custom stems: --bg-music custom --music-file ./bed.mp3 --sfx custom --sfx-file ./clicks.wav

# Build & audit medical spelling glossary (supports multi-word phrases & 2+ letter acronyms)
python3 <skill>/scripts/clinical_glossary.py build <P> --specialty pharmacology --add "empagliflozin"
python3 <skill>/scripts/clinical_glossary.py audit <P>

# Ingest user audio OR estimate draft/silent timing (Gate 2) OR generate chunked TTS (post-Gate 2)
python3 <skill>/scripts/audio_pipeline.py <P> --audio /path/to/voice.mp3
python3 <skill>/scripts/audio_pipeline.py <P> --estimate-only
python3 <skill>/scripts/audio_pipeline.py <P> --tts gemini --voice Charon

# Search/stage open medical assets, stock clips, AI clips, or register local files (auto-stages .gltf/.obj companions)
python3 <skill>/scripts/asset_fetch.py <P> --source openi --query "aortic valve stenosis echocardiography" --limit 5 --download-index 0 --scene S02
python3 <skill>/scripts/asset_fetch.py <P> --source wikimedia --query "Circle of Willis anatomy" --limit 5
python3 <skill>/scripts/asset_fetch.py <P> --source pexels --query "medical laboratory" --limit 5 --download-index 0 --scene S01
python3 <skill>/scripts/asset_fetch.py <P> --source pixabay --kind broll --query "hospital monitor" --limit 5
python3 <skill>/scripts/asset_fetch.py <P> --source runway --query "subtle slow-motion laminar blood flow in arterial lumen" --duration 5 --aspect 16:9 --scene S03
python3 <skill>/scripts/asset_fetch.py <P> --source kling --query "endoscopic surgical illumination over biliary anatomy" --duration 5 --aspect 9:16 --scene S04
python3 <skill>/scripts/asset_fetch.py <P> --source nih3d
python3 <skill>/scripts/asset_fetch.py <P> --source register --kind meshes --file ./heart_model.obj --scene S01

# Render mode-specific Gate 2 preview stills & build storyboard text + interactive HTML viewer
python3 <skill>/scripts/render_orchestrator.py <P> --preview
python3 <skill>/scripts/storyboard_build.py <P>
# Unlock Gate 2 after reviewing storyboard_viewer.html:
python3 <skill>/scripts/storyboard_build.py <P> --approve

# Render scenes incrementally (resumable; skips unchanged scenes via rendered_hash; parallel --workers)
python3 <skill>/scripts/render_orchestrator.py <P> [--workers 4]
python3 <skill>/scripts/render_orchestrator.py <P> --scenes S03

# Generate glossary-locked subtitles, master final MP4 & run automated QA gate
python3 <skill>/scripts/subtitle_engine.py <P>
python3 <skill>/scripts/audio_master.py <P>
python3 <skill>/scripts/deliver_qa.py <P>
```

---

## 8. Troubleshooting & FAQ

- **How do I check my environment, update the skill, or inspect/clean a project quickly?**
  - Run `python3 <skill>/scripts/skill_ops.py --doctor` (or `--doctor --compact --json`) for full codec/engine/hardware diagnostics, `--update` to safely pull new commits from GitHub (guards dirty trees and detached `HEAD`), `--status <P> --compact` to inspect scene freshness without bloating context, `--resume <P>` to continue from the exact checkpoint (also detects missing `build/voice.wav` and stale subtitles/master after narration-only edits), and `--clean <P>` to reclaim intermediate `build/` disk space while keeping your assets, scripts, and `output/final.mp4`.
- **`BLOCKED (Gate 2): Storyboard has not been approved yet`**
  - This safety check prevents accidental renders before visual review (including during `skill_ops.py --resume <P>`). Open `<P>/storyboard_viewer.html`, verify every scene, and run `storyboard_build.py <P> --approve`.
- **How do I control 3D anatomical orientation, selective cutaways, or write a custom 3D scene?**
  - In `storyboard.json`, set `camera.view` (`anterior`, `posterior`, `left_lateral`, `right_lateral`, `superior`, `inferior`, `oblique`), `model_rotation: [rx, ry, rz]`, `motion` (`orbit`, `static`, `turntable`, or opt-in `pulse`), opt-in `cutaway: {enabled: true, axis: "x", start: 1.6, end: 0.0, target_meshes: ["outer_wall"]}`, and `scale_bar` / `preserve_scale`. For bespoke pathology or simulations, place a custom hook at `<P>/scenes/<SXX>.mjs` (Three.js) or `<P>/scenes/<SXX>.py` (Blender). Always register `.gltf`/`.obj` models via `asset_fetch.py --source register --kind meshes` so companion `.bin`/`.mtl`/texture files are staged automatically.
- **Why did `audio_master.py` warn that `voice.wav` is longer than total video scenes?**
  - If your voiceover is >0.5 s longer than the sum of `storyboard.json` scene durations, `audio_master.py` warns explicitly before trimming trailing audio. Extend the relevant scene durations in `storyboard.json` and run `skill_ops.py --resume <P>` so speech is never clipped.
- **Why aren't my clips fading to black at the start and end?**
  - By default, CapCut-ready clips render clean full-frame edges (`fade_edges: false`) so adjacent sections join cleanly on a CapCut timeline without unwanted black flashes. Add `"fade_edges": true` to any scene in `storyboard.json` where you explicitly want dip-to-black edge fades.
- **Rendering feels slow on a laptop or cloud VM without a GPU**
  - Check `python3 <skill>/scripts/skill_ops.py --doctor`. On CPU-only machines, Remotion sets `REMOTION_GL=swangle` (and defers bundle-once compilation until after Gate 2 + cache checks), Three.js batches multiple scenes into one SwiftShader Chromium session with direct FFmpeg frame piping, `still_image`/`broll_clip` render independent chunks in parallel (`--workers`), and headless Linux Blender selects Cycles-CPU (`16` preview / `32` final samples). For >3 min clips without a GPU, prefer `motion_graphic`, `still_image`, or `open_mesh_threejs` over Blender Cycles.
- **Edited a scene, custom 3D script, or image asset — do I need `--force`?**
  - No. `storyboard_build.py` and `render_orchestrator.py` compare each scene's current `content_hash` (including 3D camera/cutaway/rotation/script settings, `fade_edges`, `asset_path` mtime/size, `custom_scene_script` mtime/size, and `brand.json`) against its `rendered_hash` and automatically re-render only affected scenes (or run `skill_ops.py --resume <P>`).
- **Medical terms or acronyms were misspelled in auto-transcribed subtitles**
  - Add missing single terms or multi-word phrases to `<P>/glossary.json` via `clinical_glossary.py build <P> --add "Your Term"` and re-run `subtitle_engine.py <P>` and `audio_master.py <P>`. Opposing clinical terms (`hypo-`/`hyper-`, `systolic`/`diastolic`, `anterior`/`posterior`, `medial`/`lateral`, `agonist`/`antagonist`, `benign`/`malignant`, `afferent`/`efferent`) are automatically protected from fuzzy swaps.
- **Brand kit prints `WARNING: Primary text contrast is below WCAG AA 4.5:1`**
  - Darken the background or brighten `text_primary` in your brand kit JSON until `deliver_qa.py` reports `>= 4.5:1` (and accent `>= 3.0:1`).
- **`setup.ps1 -Check` shows `[MISSING] chrome/edge` on Windows even though Chrome or Edge is installed**
  - Standard Windows Chrome/Edge installs are not added to `PATH`, so PowerShell `Get-Command` does not list them. Use `python3 scripts/skill_ops.py --doctor` (which scans standard Windows Chrome/Edge paths automatically); both Remotion and the Three.js Playwright renderer (`channel: "chrome"` / `"msedge"` fallback) locate system Chrome or Edge automatically without requiring `npx playwright install`.
- **Where are my finished clip files saved?**
  - Always inside your separate project folder `<P>/output/final.mp4` (plus `<P>/output/subtitles.srt`, `<P>/output/subtitles.vtt`, `<P>/build/voice.wav` stem if narrated, `<P>/clinical_facts.md`, `<P>/assets_license.md`, and `<P>/build/contact_sheet_final.jpg`), never inside the skill directory.
