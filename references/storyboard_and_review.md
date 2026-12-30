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
Optional per-scene fields: `"fade_edges": true` (default `false` for clean CapCut joins) and 3D accuracy controls (`camera`, `cutaway`, `motion`, `model_rotation`, `preserve_scale`, `scale_factor`, `scale_bar`, `custom_scene_script` — see `references/mode_3d_anatomy.md`).

## 4. Mode-Specific Preview Stills (`<P>/build/previews/SXX.png`)

Run `python3 <skill>/scripts/render_orchestrator.py <P> --preview` before `storyboard_build.py <P>`:
- **`motion_graphic`:** Remotion mid-scene `--still` (falls back to branded Pillow preview card).
- **`still_image`:** Stage plates in `assets/stills/` and set `scene.asset_path`; `storyboard_build.py` composites them directly.
- **`broll_clip`:** Extracts a normalized keyframe PNG from `scene.asset_path`.
- **`3d_anatomy`:** Renders a fast Three.js or Blender `--still` viewport frame showing framing & cutaway.

## 5. Standardized Gate 2 Review Card & Clickable Approval Picker

1. Run `python3 <skill>/scripts/storyboard_build.py <P>` to generate `storyboard.md` (with pacing/density checks) and `storyboard_viewer.html` (**never** read `storyboard_viewer.html` into LLM context — copy it directly to the conversation artifact directory in Antigravity).
2. Present a **compact Gate 2 Review Card** in chat:
   - **Summary Strip:** Scene count, total duration, pacing/density status (`OK` / warnings), TTS status (`deferred until approval` or `locked to uploaded audio`), and any CPU fallback disclosure.
   - **Compact Scene Table:** `ID | Time | Title | Visual / Asset / Preset | Callouts | Citation`
   - **Clinical Fact Diff:** Separate `User-Supplied Ground Truth` vs `Supplemental Verified Claims (PMID / Guideline)` and highlight any `UNVERIFIED` items at the top.
   - **Interactive Viewer Link:** `storyboard_viewer.html` + `storyboard.md`.
3. **Immediately open a 1-tab clickable card (`ask_question`):**
   - Question: `Approve this storyboard to unlock rendering, or request edits?`
   - Options (`(Recommended)` first, built-in write-in last for exact edits like `S02: 6s; S03: AVA < 1.0 cm²`):
     - `(Recommended) Approve storyboard & start rendering`
     - `Edit specific scene(s) (specify scene IDs & changes)`
     - `Adjust global settings (brand kit, sound, subtitles, pacing)`
     - `Regenerate preview stills`
   - *(In plain-text fallback hosts without a card UI, include a final custom write-in line supporting `APPROVE`, `S02: 6s`, `swap S02 S03`, `drop S05`, `brand: ...`.)*
4. On edits: if the user selected an edit choice without details, ask 1 focused follow-up tab (e.g., which global setting to change, or scene edits via write-in). Update only affected scenes in `storyboard.json`, re-run `render_orchestrator.py <P> --preview --scenes S0X` and `storyboard_build.py <P>`, and present the updated Gate 2 card + picker.
5. On explicit approval: run `python3 <skill>/scripts/storyboard_build.py <P> --approve` to unlock Stage 4. **STOP until approved.**

## 6. Stage 6 CapCut-Ready Handover Clickable Next-Action Card

After presenting the Deliverables Table (`output/final.mp4`, CapCut-ready `output/subtitles.srt` if enabled, separate `build/voice.wav` stem if narrated, `clinical_facts.md`, `assets_license.md`, `contact_sheet_final.jpg`) and Honest Disclosures, offer a **1-tab clickable card (`ask_question`)**:
- Question: `How would you like to proceed with this CapCut-ready clip?`
- Options:
  - `(Recommended) Done — clip is ready to import into CapCut`
  - `Create the next clip / section for this video`
  - `Revise specific scene(s) & re-render incrementally`
  - `Export alternate aspect ratio or resolution`
  - `Clean intermediate build files (keep final MP4 & assets)`
  - *(built-in custom write-in last)*
