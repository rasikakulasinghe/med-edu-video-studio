# Rendering, Resumability & Final QA Gate Reference

## 1. Scene-Level Resumability & Incremental Re-Renders

Every scene in `storyboard.json` and `project.json` carries a deterministic 16-char SHA-256 `content_hash` computed from its visual directive, duration, callouts, asset file mtime/size, aspect ratio, fps, mode, and brand kit.

- **Long-form safety (up to 15+ min lectures):** `render_orchestrator.py` writes `build/chunks/S01.mp4`, `S02.mp4`, … and updates `project.json` after each scene. If a long render stops at Scene 14, re-running `render_orchestrator.py <P>` skips Scenes 1–13 automatically.
- **Single-scene revisions:** After a clinician asks to revise one scene (e.g., fix a drug dose or 3D camera angle in `S04`), edit only `S04` in `storyboard.json` and run:
  ```bash
  python3 <skill>/scripts/render_orchestrator.py <P> --scenes S04
  python3 <skill>/scripts/subtitle_engine.py <P>
  python3 <skill>/scripts/audio_master.py <P>
  python3 <skill>/scripts/deliver_qa.py <P>
  ```

## 2. Cross-Platform Hardware Fallbacks

| Engine | GPU Available | CPU-Only Fallback |
| :--- | :--- | :--- |
| Remotion (`motion_graphic`) | Hardware WebGL | `REMOTION_GL=swangle` (auto-set) or deterministic Pillow + FFmpeg fallback |
| Three.js (`3d_anatomy`) | Headless Chrome ANGLE GPU | SwiftShader (`--use-angle=swiftshader`) |
| Blender (`blender_bpy`) | CUDA / Metal / EEVEE | Cycles-CPU (`32` samples) — always warn user before >3 min renders |

## 3. Mandatory Pre-Delivery QA Checklist

Run `python3 <skill>/scripts/deliver_qa.py <P>` and inspect `build/contact_sheet_final.jpg`:
1. Exact resolution & aspect ratio (`1920×1080` or `1080×1920`).
2. Duration matches `storyboard.json` sum (and measured `voice.wav` if narrated).
3. Audio matches `sound_mode`: **0 audio streams** when `silent`, or `-14 ± 2.0 LUFS` when narrated.
4. Subtitles `.srt` / `.vtt` exist and passed medical glossary spelling lock.
5. WCAG contrast `>= 4.5:1`, zero clipped labels in `9:16` safe zones, zero accidental black frames.
6. `clinical_facts.md` and `assets_license.md` contain no unresolved `TODO`/`UNVERIFIED` markers.
