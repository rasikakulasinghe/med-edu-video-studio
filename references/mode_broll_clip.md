# Mode 3 — B-Roll Clip Playbook (Clinical, Lab & Surgical Footage)

Use this mode when assembling clinical demonstration footage, endoscopy/laparoscopy clips, laboratory workflows, or stock healthcare visuals with postgraduate commentary and lower-thirds.

## Asset Sourcing Hierarchy
1. **User-supplied clips:** Register clinician-recorded or de-identified institutional clips via `asset_fetch.py <P> --source register --kind broll --file <clip.mp4>`.
2. **Free stock repositories:** Search Pexels (`PEXELS_API_KEY`) or Pixabay (`PIXABAY_API_KEY`) via `asset_fetch.py <P> --source pexels --query "..."`.
3. **Optional AI video APIs:** When `GEMINI_API_KEY` (Veo), `RUNWAY_API_KEY`, or `KLING_API_KEY` is configured, generate short 4–8 s B-roll clips for scenes where real footage is unavailable; inspect every clip for visual/clinical plausibility at Gate 2.

## Editorial Rules
- Cut to narration beats (`3–7 s` average shot length; longer for continuous procedural steps).
- Normalize frame rate (`30` or `60 fps`), aspect ratio (`16:9` or `9:16` center-weighted crop), and subtle exposure consistency across clips.
- Pair every clip with clean clinical lower-thirds or structured key-point callouts from `brand.json`.
- Record every clip's license and source in `assets_license.md`.
