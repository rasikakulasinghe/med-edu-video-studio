# `med-edu-video-studio`: Medical Education Video Studio (`v0.4.0`)

A skill for **Claude** and **Google Antigravity** that makes anatomically and physiologically accurate teaching clips for doctors and students, from a topic, script, voice recording, scan, slide or 3D model. Clips are MP4 (`16:9`, `9:16` or `1:1`, `720p`, `1080p` or `4K`) that join cleanly in CapCut or any editor.

You answer two short question cards (or say "you decide"), pick an idea, approve a storyboard with real previews, and get a checked video with its credits. Nothing is rendered before you approve.

## What it makes

| Kind of clip | What is drawn |
| :--- | :--- |
| **3D anatomy** | Five real models from human bodies (heart, left kidney, liver with biliary tree, lungs, brain) with more than 500 named structures, your own GLB, glTF, OBJ or STL model, or eight schematic models (heart, vessel, biliary tree, brain, kidney, lung, synapse, cell): true anatomical views, sections, a heart that beats in phase, and labels that point to the structure |
| **Motion graphic** | Line charts, loops (pressure-volume, flow-volume), bar charts with error bars, pathways, decision algorithms, tables |
| **Still image** | Scans, histology, ECGs and plates, never cropped or stretched, with pointing labels, source and side markers visible |
| **Clinical footage** | Your clips or licensed stock with labels and source |

Sound can be off, your own recording, a free offline voice, a cloud voice, or music alone. Subtitles come as a file or burned in, including Sinhala and Tamil.

## How accuracy is protected

- Facts that you did not supply need a source; anything marked `UNVERIFIED` blocks approval.
- Approval belongs to the exact content. A later change to words, pictures or labels reopens it.
- The organ in a 3D scene is always named, never guessed. Real models show their source, and say so until a clinician has reviewed them. Schematic organs say that they are schematic.
- Text is never cut off without a word: what does not fit is an error that says what to shorten. A label whose structure cannot be seen gets no pointer, and you are told.
- Pictures and models are downloaded only if they are public domain, CC0 or CC BY, unless you accept another licence.
- Subtitles never replace one medical word with another. Possible misspellings are listed for you.
- The quality check fails for missing engines, cut-off audio, out-of-date parts and wrong sizes.
- **A clinician must still check the content.** The software cannot judge medicine.

## Install

Copy or clone this folder as `med-edu-video-studio` into the skills folder of your app:

| App | For one project | For all projects |
| :--- | :--- | :--- |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Antigravity | `.agents/skills/` | `~/.gemini/config/skills/` |

In claude.ai, upload the folder as a zip file in the skills settings. What can run there depends on the machine: check with `--doctor`.

You need Python 3.10 or newer with Pillow, and FFmpeg with libass. 3D and motion graphics also need Node.js 20 or newer. Blender is optional.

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

## Optional API keys

Everything works without a paid service. Keys are read only from environment variables. Confirm that text and images have no patient details before you use a cloud service.

- `GEMINI_API_KEY`: Gemini voice
- `ELEVENLABS_API_KEY`: ElevenLabs voice
- `PEXELS_API_KEY`, `PIXABAY_API_KEY`: stock footage and pictures
- `RUNWAY_API_KEY` (starts from an image), `KLING_API_KEY`: generated footage

## More

- [User Guide](./docs/USER_GUIDE.md) · [Architecture Guide](./docs/ARCHITECTURE.md) · [Changelog](./CHANGELOG.md) · [Agent instructions](./SKILL.md)
- Bundled fonts: Noto Sans, SIL Open Font License (`assets/fonts/OFL.txt`)
- Bundled anatomy: HuBMAP, Allen Institute and BodyParts3D, CC BY 4.0, adapted; see [sources and changes](./assets/anatomy/README.md)
