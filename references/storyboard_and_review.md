# Stage 3: storyboard and approval

## Teaching shape

Unless the user gave a script: hook (3 to 5 s), mechanism or anatomy, clinical meaning, one or two points to remember. One idea per scene. Narration 130 to 165 words a minute; silent text at most 18 words and 4 callouts per scene. `storyboard_build.py` warns when a scene breaks these.

## `storyboard.json`

```json
{ "scenes": [ {
  "scene_id": "S01", "chapter": "Anatomy", "title": "The left coronary artery divides in two",
  "duration_sec": 8,
  "narration": "The left main coronary artery divides into the anterior descending and circumflex arteries.",
  "on_screen_text": "",
  "visual_directive": "Heart from the front and left; both branches labelled",
  "clinical_teaching_point": "Left main disease threatens both territories",
  "callouts": ["LAD", { "text": "Circumflex artery", "anchor": "circumflex_artery" }],
  "citation_tag": "Gray's Anatomy, 42nd ed.",
  "anatomy_preset": "heart", "camera": { "view": "oblique" }
} ] }
```

- `narration` in the storyboard is what is spoken. `script.txt` is only the user's original.
- `callouts` are strings, or `{ "text", "anchor" }`. An anchor makes the label point: `[x, y]` as fractions of a picture or clip (from the left and top), or a structure name or `[x, y, z]` in a 3D scene (names of the real models: `anatomy_library.py --find`).
- `title` has room for 2 lines (3 in vertical and square), a label for about 5, `on_screen_text` for 3. Words are never cut off: the check says what to shorten.
- `on_screen_text` is drawn under the title in every kind of clip. In a silent clip it carries the message. It is left out only when burned-in captions show the same words.
- `citation_tag` is shown as "Source: ...". `subtitle_text` replaces the narration in subtitles.
- `"frame": false` lets a picture fill the frame without title or labels. `"fade_edges": true` fades in and out.
- The fields of each kind of visual are in its `mode_*.md`.

## Choices inside the scenes

Ask once for the whole clip, before the previews, and only if more than one answer fits:

- **3D:** header `Model`: Real model (Recommended) · Schematic model · My own file. Recommend schematic for a beating heart or for a structure that the real model lacks, and say which one it lacks. Header `View` if a section or an outside view would both teach the point.
- **Removed or see-through parts:** name them and ask.
- **A number, dose or cut-off that sources give differently:** show both with their sources and ask which to teach.

## Check, preview, approve

1. `storyboard_build.py <P>` first. Errors stop you before any slow work: missing files, no model named, a chart without units, labels in a script no font can draw, text that does not fit, a label on a hidden structure, a chart value outside its axis.
2. `render_orchestrator.py <P> --preview` draws one picture per scene with the real engine; unchanged scenes are kept. A card marked `PLAN ONLY` means that the engine did not run.
3. Look at every preview (`storyboard_sheet_1.jpg`, six scenes to a sheet) against the facts. Check side (the patient's left is on the image right from the front), view, which structure each label points to, units and spelling.
4. `storyboard_build.py <P>` again, then show in chat:
   - the picture sheet, because it can be read on a phone;
   - one line: scenes, total length, voice, warnings, anything schematic or missing;
   - what was `Not asked`, in one line: "I chose 1080p and the dark theme. Tell me to change either.";
   - a table: scene, time, title, picture, labels, source;
   - facts: from the user, added by you with source, and `UNVERIFIED` ones on top;
   - the file `storyboard_viewer.html` (share it, do not read it).
5. Ask one question, header `Storyboard`: Approve and render (Recommended) · Change scenes · Change overall settings. **Stop.**
6. For changes, edit only those scenes and repeat from step 1 with `--preview --scenes S02`.
7. On approval: `storyboard_build.py <P> --approve`. It refuses while `TODO`, `TBD` or `UNVERIFIED` remains, while no idea is recorded (add `--idea "<title>"`), and while a scene has no real preview of its present version. Add `--without-previews` only if the engine cannot run here and the user agreed to approve from planning cards.

Approval belongs to the exact content. Changing words, pictures, labels or a source afterwards reopens it, and the script names the scenes that changed. Timing that follows the voice does not.
