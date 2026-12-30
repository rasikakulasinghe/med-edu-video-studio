# Rendering, Resumability & Final QA Gate Reference

## 1. Resumable Scene Caching & Single-Scene Revisions

Each scene tracks `content_hash` and `rendered_hash` (16-char SHA-256 over visual directive, chapter, duration, callouts, `brand.json`, `asset_path` mtime/size, resolution, fps, and mode).

- **Crash resumability & shortcuts:** `render_orchestrator.py` renders `build/chunks/S01.mp4`, `S02.mp4`, … and persists state after each scene. Re-running skips unchanged rendered chunks automatically. Use `skill_ops.py --status <P>` to inspect scene freshness, `--resume <P>` to continue an approved project through QA, or `--clean <P>` to reclaim intermediate `build/` space.
- **Post-render edit:** Update affected scene(s) in `storyboard.json`, then run `python3 <skill>/scripts/skill_ops.py --resume <P>` (or invoke stages manually):
  ```bash
  python3 <skill>/scripts/render_orchestrator.py <P> --scenes S04
  python3 <skill>/scripts/subtitle_engine.py <P>
  python3 <skill>/scripts/audio_master.py <P>
  python3 <skill>/scripts/deliver_qa.py <P>
  ```

## 2. Automatic Hardware Fallbacks

| Engine | GPU | CPU Fallback |
| :--- | :--- | :--- |
| Remotion (`motion_graphic`) | Hardware WebGL | `REMOTION_GL=swangle` (auto-set) or Pillow + FFmpeg motion card |
| Three.js (`3d_anatomy`) | Headless Chrome ANGLE | SwiftShader (`--use-angle=swiftshader`) |
| Blender (`blender_bpy`) | CUDA / Metal / EEVEE | Headless Cycles-CPU (`16` preview / `32` final samples) — warn before >3 min renders |

## 3. Automated QA Gate (`deliver_qa.py`)

Checks and builds `<P>/build/contact_sheet_final.jpg`:
1. Exact resolution (`1920×1080` or `1080×1920`) and FPS check.
2. Duration matches `storyboard.json` sum (`±0.75 s`).
3. Audio matches `sound_mode`: **0 audio streams** when `silent`; **-14 ± 2.0 LUFS** when narrated (2-pass `loudnorm`).
4. Subtitles `.srt`/`.vtt` (and `captions_burned.ass` when burned-in) exist, non-empty, and glossary-locked.
5. WCAG contrast `>= 4.5:1` (primary text) and `>= 3.0:1` (accent); dark/black frame detection.
6. Unresolved `TODO`/`UNVERIFIED`/`TBD` check on `clinical_facts.md` and `assets_license.md`.
