# Mode 1 — Motion Graphic Playbook (Remotion + Clinical Data Visualization)

Use this mode when the video teaches pathophysiology pathways, pharmacology PK/PD curves, diagnostic algorithms, differential diagnosis tables, or clinical trial evidence.

## Design Grammar
- **Progressive disclosure on screen:** Reveal one causal step, pathway arrow, table row, or curve segment at a time synchronized to `words.json` or silent reading beats. Never drop a wall of static bullet points.
- **High-yield medical layouts:**
  1. *Pathway Flow* (ligand → receptor → intracellular cascade → physiological effect)
  2. *PK/PD & Hemodynamic Plots* (labeled SI axes, normal reference dashed line vs pathological solid line)
  3. *Differential Comparison Matrix* (highlight active cell row-by-row)
  4. *Diagnostic / Management Algorithm* (decision diamonds with explicit thresholds & guideline tags)
- **Color & contrast:** Use `brand.json -> palette.data_series` (Okabe-Ito colorblind-safe). Never encode clinical meaning by red/green hue alone.
- **Aspect & resolution scaling:** `engine/remotion-template` provides `MedicalScene` (`16:9`), `MedicalSceneVertical` (`9:16`), and `MedicalSceneSquare` (`1:1`) with proportional scaling across `720p`, `1080p`, and `4K`.
- **CPU fallback & deferred bundling:** On headless Linux without GPU, Remotion runs with `REMOTION_GL=swangle` and defers bundle-once compilation until after Gate 2 approval and cache checks. If `engine/remotion-template/node_modules` is not yet installed, `render_orchestrator.py` automatically falls back to proportionally scaled TrueType Pillow + FFmpeg animated clinical motion cards.
