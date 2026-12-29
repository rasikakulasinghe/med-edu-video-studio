# Storyboard Preview & Scene-Level Revision Protocol

## 1. Storyboard JSON Schema (`<P>/storyboard.json`)

```json
{
  "scenes": [
    {
      "scene_id": "S01",
      "chapter": "Hemodynamic Mechanism",
      "title": "Left Ventricular Pressure-Volume Loop",
      "start_sec": 0.0,
      "duration_sec": 8.0,
      "narration": "In severe aortic stenosis, concentric hypertrophy preserves wall stress...",
      "on_screen_text": "Severe Aortic Stenosis: Concentric Hypertrophy & PV Loop Shift",
      "subtitle_text": "In severe aortic stenosis, concentric hypertrophy preserves wall stress...",
      "clinical_teaching_point": "Show elevated systolic pressure peak and rightward EDPVR shift.",
      "visual_directive": "Animated PV loop comparing normal (dashed) vs severe AS (solid cyan).",
      "engine_override": null,
      "anatomy_preset": null,
      "asset_path": null,
      "asset_source": "generated_code",
      "callouts": ["Peak LVP > 180 mmHg", "Concentric Hypertrophy", "Impaired Relaxation"],
      "citation_tag": "ACC/AHA VHD Guideline"
    }
  ]
}
```

## 2. Mode-Specific Preview Stills (`<P>/build/previews/SXX.png`)

Run `python3 <skill>/scripts/render_orchestrator.py <P> --preview` before `storyboard_build.py <P>`:
- **`motion_graphic`:** Remotion mid-scene `--still` (falls back to branded Pillow preview card).
- **`still_image`:** Stage plates in `assets/stills/` and set `scene.asset_path`; `storyboard_build.py` composites them directly.
- **`broll_clip`:** Extracts a normalized keyframe PNG from `scene.asset_path`.
- **`3d_anatomy`:** Renders a fast Three.js or Blender `--still` viewport frame showing framing & cutaway.

## 3. Gate 2 Review & Targeted Revision Loop

1. Run `python3 <skill>/scripts/storyboard_build.py <P>` to generate `storyboard.md` and self-contained `storyboard_viewer.html` (do **not** read `storyboard_viewer.html` into context — copy it directly to the artifact directory if in Antigravity).
2. Share `storyboard.md` + `storyboard_viewer.html` and **STOP** for approval.
3. On edits: update only affected scenes in `storyboard.json`, re-run `render_orchestrator.py <P> --preview --scenes S0X` and `storyboard_build.py <P>`.
4. On explicit approval: run `python3 <skill>/scripts/storyboard_build.py <P> --approve` to unlock Stage 4.
