# Storyboard Preview & Scene-Level Revision Protocol

## 1. Storyboard JSON Structure (`<P>/storyboard.json`)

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
      "clinical_teaching_point": "Demonstrate elevated systolic pressure peak and rightward shift of EDPVR.",
      "visual_directive": "Animated PV loop comparing normal (dashed) vs severe AS (solid cyan); highlight isovolumetric contraction phase.",
      "engine_override": null,
      "asset_path": null,
      "asset_source": "generated_code",
      "callouts": ["Peak LVP > 180 mmHg", "Concentric Hypertrophy", "Impaired Relaxation"],
      "citation_tag": "ACC/AHA VHD Guideline"
    }
  ]
}
```

## 2. Generating Real Preview Stills per Mode

Before calling `storyboard_build.py`, place real mode-specific preview frames at `<P>/build/previews/S0X.png`:
- **`motion_graphic`:** Render frame 50% of each Remotion scene via `--still` (or use `storyboard_build.py` branded frame cards for quick structural review).
- **`still_image`:** Download/stage actual medical plates (user upload, NIH Open-i, Wikimedia, or AI medical art) into `assets/stills/` and point `scene.asset_path` to them so `storyboard_build.py` composites them directly into the preview frame.
- **`broll_clip`:** Extract a mid-clip keyframe with `ffmpeg -ss <mid> -i clip.mp4 -frames:v 1 build/previews/S0X.png`.
- **`3d_anatomy`:** Render a fast low-res viewport still (`--still`) from Three.js (`engine/threejs-anatomy`) or Blender (`engine/blender-anatomy`) showing exact anatomical framing, lighting, and cutaway.

## 3. Presenting Gate 2 (Text + Image View)

1. Run `python3 <skill>/scripts/storyboard_build.py <P>`.
2. Share the Markdown scene summary (`storyboard.md`) and present the self-contained interactive HTML viewer (`storyboard_viewer.html` — copy to the conversation artifact directory if running in Antigravity so the user can inspect every preview still interactively).
3. **STOP** and wait for explicit approval or scene-specific edit instructions.

## 4. Scene-Level Revision Loop

When the user requests edits (e.g., *"In S03, show posterior cranial fossa instead of anterior; shorten S05 to 6 s"*):
1. Update only the affected entries in `storyboard.json` (and regenerate only those preview stills).
2. Re-run `storyboard_build.py <P>` and re-confirm.
3. Once approved, run `storyboard_build.py <P> --approve` to unlock Stage 4 rendering.
