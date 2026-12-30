# Rendering, Resumability & Final QA Gate Reference

## 1. Resumable Scene Caching & Single-Scene Revisions

Each scene tracks `content_hash` and `rendered_hash` (16-char SHA-256 over visual directive, chapter, duration, callouts, `fade_edges`, 3D `camera`/`cutaway`/`motion`/`model_rotation`/`preserve_scale`/`scale_bar`/`custom_scene_script`, `brand.json`, `asset_path` & `custom_scene_script` mtime/size, resolution, fps, and mode).

- **Crash resumability & shortcuts:** `render_orchestrator.py` renders `build/chunks/S01.mp4`, `S02.mp4`, … (using `--workers` parallel FFmpeg workers for independent `still_image`/`broll_clip` scenes, batched single-Chromium sessions for Three.js, and deferred bundle-once Remotion compilation) and persists state after each scene. Re-running skips unchanged rendered chunks automatically. Use `skill_ops.py --status <P> --compact` to inspect scene freshness, `--resume <P>` to continue an approved project through QA, or `--clean <P>` to reclaim intermediate `build/` space.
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
| Remotion (`motion_graphic`) | Hardware WebGL | `REMOTION_GL=swangle` (auto-set, deferred bundle-once) or scaled Pillow + FFmpeg motion card |
| Three.js (`3d_anatomy`) | Headless Chrome ANGLE | SwiftShader (`--use-angle=swiftshader`, batched single-Chromium session + stdin FFmpeg pipe) |
| Blender (`blender_bpy`) | CUDA / Metal / EEVEE | Headless Cycles-CPU (`16` preview / `32` final samples) — warn before >3 min renders |

## 3. Automated QA Gate (`deliver_qa.py`)

Checks and builds `<P>/build/contact_sheet_final.jpg`:
1. **CapCut Timeline Joinability:** H.264 High `yuv420p` video, square pixels (`SAR 1:1`), constant frame rate (`CFR`, 1 s GOP, BT.709, `+faststart`), clean full-frame clip edges (no forced fade-to-black unless `scene.fade_edges: true`), and `48 kHz` stereo AAC-LC audio (or clean `-an` silent track).
2. Exact resolution (`720p` / `1080p` / `4K` across `16:9`, `9:16`, or `1:1`) and FPS check.
3. Duration matches `storyboard.json` sum (`±0.75 s`).
4. Audio matches `sound_mode`: **0 audio streams** when `silent`; **-14 ± 2.0 LUFS** when narrated (2-pass `loudnorm`).
5. Subtitles `.srt`/`.vtt` (and `captions_burned.ass` when burned-in) exist, non-empty, and glossary-locked.
6. WCAG contrast `>= 4.5:1` (primary text) and `>= 3.0:1` (accent); dark/black frame detection.
7. Unresolved `TODO`/`UNVERIFIED`/`TBD` check on `clinical_facts.md` and `assets_license.md`.
