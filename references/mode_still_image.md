# Still image

1. **The user's image** first: `asset_fetch.py <P> --source register --kind stills --file <file>`. Confirm that names, dates and numbers are removed, also from the edges of the picture.
2. **Open sources**: `--source openi` or `--source wikimedia` with `--query`. Public domain, CC0 and CC BY are taken; anything else is refused. Tell the user the licence, and add `--accept-licence` only if they agree. `--download-index 1` takes the second result. The licence is logged in `assets_license.md`.
3. **A generated illustration** only if you can check every structure against a reference. Never generate a scan, slide or ECG.

What is drawn: the whole image, never stretched or cropped, with title, labels, source and disclaimer around it. Side markers and scale bars stay visible.

- Scans and pathology stay still. Other images move in by 6% at most, always ending with the whole picture. `motion: "static"` stops that.
- `focus: [x, y]` with `focus_zoom` (for example 1.8) moves in on a finding, after the whole image has been seen.
- Point to a finding with `{ "text": "Air-fluid level", "anchor": [0.62, 0.41] }`: fractions from the left and top. Check it in the preview.
- Say what it is in the title or a label: "Axial CT with contrast", "H&E, ×400".
