# Storyboard Preview, Pedagogical Guardrails & Gate 2 Review Protocol

## 1. Mandatory 4-Beat Clinical Teaching Arc (Topic-Generated Scripts)

Unless the user supplied an explicit script structure, organize scenes along a crisp postgraduate teaching arc:
1. **Clinical Hook (first 3–5 s):** Diagnostic dilemma, bedside paradox, or high-stakes surgical landmark.
2. **Mechanism / Anatomy:** Causal pathophysiology, pharmacokinetic curve, or layered 3D anatomical progression.
3. **Clinical / Diagnostic Correlation:** Imaging/lab correlation, decision thresholds, or red-flag pitfalls.
4. **High-Yield Takeaway & Disclaimer:** 1–3 recall anchors, guideline citation tag, and subtle educational disclaimer.

## 2. Cognitive Load & Pacing Guardrails (Checked Automatically)

`storyboard_build.py` and `skill_ops.py --qa` automatically run `lint_storyboard_pedagogy()` and flag warnings before Gate 2:
- **Narrated pacing:** `130–165 WPM` per scene (warns if `> 165 WPM` rushed or `< 95 WPM` on scenes `>= 5 s`).
- **Silent pacing:** `<= 190 WPM` for on-screen text (preserving visual absorption buffer).
- **Slide clarity:** `<= 18 words` in `on_screen_text`, `<= 4 callouts` per scene, and **1 core teaching concept** per scene.

## 3. Storyboard JSON Schema (`<P>/storyboard.json`)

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

## 4. Mode-Specific Preview Stills (`<P>/build/previews/SXX.png`)

Run `python3 <skill>/scripts/render_orchestrator.py <P> --preview` before `storyboard_build.py <P>`:
- **`motion_graphic`:** Remotion mid-scene `--still` (falls back to branded Pillow preview card).
- **`still_image`:** Stage plates in `assets/stills/` and set `scene.asset_path`; `storyboard_build.py` composites them directly.
- **`broll_clip`:** Extracts a normalized keyframe PNG from `scene.asset_path`.
- **`3d_anatomy`:** Renders a fast Three.js or Blender `--still` viewport frame showing framing & cutaway.

## 5. Standardized Gate 2 Review Card & Shorthand Revision Loop

1. Run `python3 <skill>/scripts/storyboard_build.py <P>` to generate `storyboard.md` (with pacing/density checks) and `storyboard_viewer.html` (**never** read `storyboard_viewer.html` into LLM context — copy it directly to the conversation artifact directory in Antigravity).
2. Present a **compact Gate 2 Review Card**:
   - **Summary Strip:** Scene count, total duration, pacing/density status (`OK` / warnings), TTS status (`deferred until approval` or `locked to uploaded audio`), and any CPU fallback disclosure.
   - **Compact Scene Table:** `ID | Time | Title | Visual / Asset / Preset | Callouts | Citation`
   - **Clinical Fact Diff:** Separate `User-Supplied Ground Truth` vs `Supplemental Verified Claims (PMID / Guideline)` and highlight any `UNVERIFIED` items at the top.
   - **Interactive Viewer Link:** `storyboard_viewer.html` + `storyboard.md`.
   - **Standardized Action Footer:**
     > Reply `APPROVE` (or `OK` / `LGTM`) to lock Gate 2 and render, or send quick edits: `S02: 6s`, `S03: callout -> AVA < 1.0 cm²`, `S04: preset heart`, `swap S02 S03`, `drop S05`, `brand: academic-journal-light`, or `silent`. **Stopping here until approved.**
3. On edits: update only affected scenes in `storyboard.json`, re-run `render_orchestrator.py <P> --preview --scenes S0X` and `storyboard_build.py <P>`.
4. On explicit approval: run `python3 <skill>/scripts/storyboard_build.py <P> --approve` to unlock Stage 4.
