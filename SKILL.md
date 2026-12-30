---
name: med-edu-video-studio
description: >-
  Creates anatomically and physiologically accurate medical education video clips (MP4, 16:9, 9:16 or
  1:1, ready for CapCut) from a topic, script, voice recording, scan, slide or 3D model. Use when the
  user asks for a medical, anatomy, physiology, pharmacology or surgical teaching video, animation,
  reel or explainer: 3D anatomy, animated charts and pathways, labelled images, or clinical footage,
  silent or narrated, with subtitles. Shows ideas and a storyboard for approval before rendering.
metadata:
  version: "0.4.0"
---

# Medical Education Video Studio

Works in Claude (Claude Code, claude.ai) and Google Antigravity. `<skill>` is this folder. `<P>` is a separate project folder (`<workdir>/<slug>/`), never inside `<skill>`.

Flow: check the machine, ask what is missing, **Gate 1: idea**, storyboard with previews, **Gate 2: approval**, voice, render, sound and subtitles, QA, handover.

## Rules that are never broken

1. **Two gates.** Stop after the ideas until the user picks one. Stop after the storyboard until the user approves it in their own words or on the card. The scripts refuse to make a voice or render an unapproved storyboard, and any later change to its content reopens Gate 2. Never pass `--approve`, `--without-previews`, `--accept-fallback` or `--accept-licence` without the user's answer.
2. **No guessed medicine.** The user's material comes first. Every other fact needs a source in `<P>/clinical_facts.md`; write `UNVERIFIED` where there is none, which blocks approval. Never invent numbers, doses or structures.
3. **No guessed anatomy.** Name the model for each 3D scene. Prefer the bundled real models (`anatomy_model`: heart, kidney, liver, lungs, brain) and look up their names with `scripts/anatomy_library.py --find`; schematic organs say so on screen. Never sign a model off for the user.
4. **Protect patients.** Ask the user to confirm that images, footage and text are de-identified before anything is sent to a cloud service.
5. **Report honestly.** Say what ran, what failed and what is schematic. API keys live only in environment variables.
6. **Save tokens.** Read a reference file only at its stage. Never read `storyboard_viewer.html`, `build/words.json` or `glossary.json`. Look at the picture sheets, not at every scene or frame.

## Asking the user

| Host | Tool | Limits |
| :--- | :--- | :--- |
| Claude | `AskUserQuestion` | 1 to 4 questions per call, 2 to 4 options each, header of 12 characters or fewer; "Other" is added for you; not available inside subagents |
| Antigravity | `ask_question` | use the same limits; a write-in field is added for you |
| Neither tool | numbered list in chat | end with "or type your own" |

**Ask before each decision, in as few cards as possible.** Put the best option first and end its label with `(Recommended)`; say in the description what the user gets, not the name of a tool. Never ask what the user already said, and never in the middle of a render.

**"You decide"** in any words, at any time, means: stop asking about settings, take the recommended ones and list them in one line. It never covers the two gates, sending anything to a cloud or paid service, text cards, licences or the review of a model.

## Maintenance requests

`python3 <skill>/scripts/skill_ops.py` with `--doctor`, `--install`, `--update`, `--status <P>`, `--resume <P>`, `--qa <P>`, `--clean <P>`, `--test`, `--brands`, `--glossaries`, `--presets` or `--version`; add `--dry-run`, `--json` or `--offline`. Report the result and stop.

## Stage 0. Check the machine

Run `python3 <skill>/scripts/skill_ops.py --doctor --json` once, quietly. Tell the user only about something that limits this clip. If the engine for the chosen visuals is missing, offer `--install`.

## Stage 1. Ask only what is missing

Read `references/intake_and_ideas.md`. It has two short cards: the clip (visuals, length, shape, sources), then sound and look. Leave out every question that is already answered. State the rest in one line: 1080p, 30 fps.

## Stage 2. Ideas (Gate 1)

Offer 3 or 4 numbered concepts, or 3 treatments if the user gave a script. Two lines each: what is seen, and the teaching point. Ask which one. **Stop.**

## Stage 3. Storyboard (Gate 2)

Read `references/storyboard_and_review.md`, `references/clinical_accuracy_protocol.md` and the one `references/mode_<mode>.md`. Read `references/audio_and_subtitles.md` only if there is a voice, music or subtitles.

1. `python3 <skill>/scripts/project_init.py <P> --title "..." --mode <mode> --idea "<the picked concept>" --duration <sec> --asked <settings the user chose> [options]`
2. Register references: `asset_fetch.py <P> --source register --kind stills|broll|meshes --file <file>`
3. Write `<P>/storyboard.json` and `<P>/clinical_facts.md`. Voice uploaded: `audio_pipeline.py <P> --audio <file>`.
4. `storyboard_build.py <P>` checks the storyboard. Fix every error first: this costs seconds, a render costs minutes.
5. `render_orchestrator.py <P> --preview` (unchanged scenes are kept), then `storyboard_build.py <P>` again. Look at `<P>/storyboard_sheet_1.jpg`: right structure, side, view, labels, spelling, units.
6. Show the picture sheet, the scene table, the facts and what was `Not asked`. Ask for approval. **Stop.**
7. After the user approves: `storyboard_build.py <P> --approve`.

## Stage 4. Voice and render

Read `references/render_and_qa_gate.md`. Narrated: `audio_pipeline.py <P> --tts kokoro|gemini|elevenlabs`; scene lengths follow the voice. Then `render_orchestrator.py <P>`; it reports each scene and the time left. If it is stopped, run it again: finished scenes are kept. If a scene fails, fix it. Use `--accept-fallback` only if the user agrees to a plain text card for that scene.

## Stage 5. Finish and check

`subtitle_engine.py <P>` (if subtitles are on), `audio_master.py <P>`, `deliver_qa.py <P>`. Look at `<P>/build/contact_sheet_final.jpg`. A `FAIL` is never delivered.

## Stage 6. Hand over

Give `output/final.mp4` and `output/credits.md` (sources, licences, what is schematic or not reviewed), and if present `output/subtitles.srt` and `build/voice.wav`. Say first what a clinician still has to check. Ask what is next: done, change a scene, another shape, or the next clip.
