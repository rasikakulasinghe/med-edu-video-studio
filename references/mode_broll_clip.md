# Clinical footage

1. **The user's footage** first: `asset_fetch.py <P> --source register --kind broll --file <clip>`. Confirm consent and that faces, names and voices of patients are removed. The original sound is not used.
2. **Stock**: `--source pexels` (`PEXELS_API_KEY`) or `pixabay` (`PIXABAY_API_KEY`) with `--query`. Their own licences are not CC: tell the user, and add `--accept-licence` only if they agree.
3. **Generated**: `--source runway --file <start image>` (`RUNWAY_API_KEY`) or `kling` (`KLING_API_KEY`). Use only for general scenes, never for anatomy, procedures or findings.

- The whole frame is shown. `"fit": "cover"` fills the frame and crops; do not use it when a finding, ruler or side marker is near the edge.
- A clip shorter than its scene holds its last frame. `"loop_clip": true` repeats it (ultrasound loops).
- Labels and anchors work as for images; an anchor is a fixed place on the picture, so use it only for steady shots.
- 3 to 7 seconds per shot; longer for a procedure step.
