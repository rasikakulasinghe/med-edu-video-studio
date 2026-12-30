# Mode 2 — Still Image Playbook (Medical Art, Radiology & Histology)

Use this mode when teaching with clinical slides, CT/MRI/ultrasound images, histology photomicrographs, open anatomical plates, or custom medical illustrations.

## Asset Sourcing Hierarchy (Local-First + Optional AI)
1. **User-supplied images:** Register clinical slides, anonymized radiology/histology plates, or institutional illustrations via `asset_fetch.py <P> --source register --kind stills --file <img.png>`. Confirm patient PHI is fully de-identified.
2. **Open medical repositories:** Search and download open-access biomedical figures from NIH Open-i (`--source openi`) or Wikimedia Commons (`--source wikimedia`). Every download automatically logs attribution in `assets_license.md`.
3. **AI medical illustrations:** Generate consistent visual plates via built-in image generation or optional `GEMINI_API_KEY` (Imagen) when open plates do not cover a niche mechanism. Always inspect generated plates during Gate 2 (Storyboard Preview) for anatomical accuracy before approving.

## Animation & Composition Rules
- Never display dead frozen images: apply gentle progress-based Ken Burns zoom/pan (`1.00× → 1.08×`), spotlight zoom onto key pathology, and crisp callout labels with leader lines.
- Preserve original radiology/histology aspect ratios across `16:9`, `9:16`, and `1:1` (`720p`/`1080p`/`4K`) by padding onto `brand.json` background — never distort or stretch diagnostic scans.
- Keep clean CapCut join edges (`fade_edges: false` by default; opt-in per scene) and include scale bars or modality tags (`Axial CT w/ IV contrast`, `H&E ×400`) whenever relevant. Independent still chunks render in parallel via `--workers`.
