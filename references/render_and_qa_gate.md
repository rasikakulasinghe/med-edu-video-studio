# Stage 4 and 5: render, finish, check

## Order after approval

```bash
audio_pipeline.py <P> --tts <provider>   # only for a generated voice
render_orchestrator.py <P>               # finished scenes are reused
subtitle_engine.py <P>                   # if subtitles are on
audio_master.py <P>                      # output/final.mp4
deliver_qa.py <P>
```

`skill_ops.py --status <P>` says what is out of date and `--resume <P>` runs what remains. After an edit to an approved scene: check, preview, ask, `--approve`, then `--resume`.

## When a scene cannot be drawn

| Message | Do |
| :--- | :--- |
| Engine is missing | `skill_ops.py --install`, or offer another kind of visual |
| Text or labels do not fit | shorten or split the scene |
| No pointer for a label | the structure is cut away or out of view: change the view or section, or remove the label |
| Structure not found | use a name from the list in the message |
| Engine failed | read the message, fix the model or script, render that scene again |

The renderer then puts a plain text card in place and QA fails. Only if the user accepts the card, run `render_orchestrator.py <P> --scenes S02 --accept-fallback`.

A graphics card is used when there is one. Without it, 3D takes several seconds per second of video and Blender much longer: say so before a long render and offer 720p. For a clip over a minute, start the render in the background if you can. It prints a line for each finished scene with the time left. A stopped render loses only the scenes in work: run the same command again.

## QA

`deliver_qa.py` prints `QA RESULT: PASS`, `PASS (with warnings)` or `FAIL`. It fails for an unapproved or changed storyboard, an out-of-date video, voice or subtitles, text cards the user did not accept, `TODO` / `TBD` / `UNVERIFIED`, wrong size, frame rate or length, silent or cut-off audio, and loudness far from target.

On a pass it writes `output/credits.md`: sources by scene, model and picture licences, what is schematic, hidden or not reviewed.

QA cannot judge medicine. Look at `build/contact_sheet_final.jpg` (it has every scene) yourself for wrong sides, labels on the wrong structure and unreadable text, and ask the clinician to watch the clip before it is published.
