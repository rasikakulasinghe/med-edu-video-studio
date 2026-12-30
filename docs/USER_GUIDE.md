# User Guide: `med-edu-video-studio` (`v0.4.0`)

For clinicians and teachers who want accurate teaching clips, in Claude or Google Antigravity. In the commands, `<skill>` is the skill folder and `<P>` is your project folder.

1. [How it works](#1-how-it-works)
2. [Install](#2-install)
3. [Optional parts and keys](#3-optional-parts-and-keys)
4. [What you choose](#4-what-you-choose)
5. [The two approvals](#5-the-two-approvals)
6. [Examples](#6-examples)
7. [Commands](#7-commands)
8. [Questions and problems](#8-questions-and-problems)

## 1. How it works

Ask in plain words: "Make a 45 second clip on the bundle branches for final year students." The app then:

1. asks only for what is missing, on two short cards with a recommended choice for each question. Say "you decide" at any time to skip them;
2. offers three or four ideas. **You pick one (first approval).**
3. writes the storyboard, checks it, and draws a real preview of every scene, all on one picture that you can read on a phone;
4. shows the storyboard, the facts and their sources. **You approve it (second approval).**
5. makes the voice, renders, adds sound and subtitles, and runs the quality check;
6. gives you the video, the subtitles, the voice file and `credits.md` with sources and licences.

### What protects accuracy, and what does not

- A fact that you did not supply needs a source in `clinical_facts.md`. Anything marked `UNVERIFIED` blocks approval.
- Your approval belongs to the exact content. If words, pictures or labels change afterwards, you are asked again.
- A 3D scene names its organ or model. Nothing is guessed from the title.
- Subtitles use the words you approved. Possible misspellings are listed, never changed.
- **Watch the clip before you publish it.** The program checks files, sizes, sound and consistency. It cannot judge medicine, and the schematic 3D organs are drawings, not specimens. The real models come from single donors, so they do not show normal variation.

## 2. Install

### 2.1 What the computer needs

| Program | For | Ubuntu or Debian | macOS | Windows |
| :--- | :--- | :--- | :--- | :--- |
| Python 3.10+ with Pillow | everything | `sudo apt install python3 python3-pil` | `brew install python && pip3 install pillow` | `winget install Python.Python.3.12`, then `pip install pillow` |
| FFmpeg with libass | everything | `sudo apt install ffmpeg` | `brew install ffmpeg` | `winget install Gyan.FFmpeg` |
| Node.js 20+ | 3D and motion graphics | `sudo apt install nodejs npm` | `brew install node` | `winget install OpenJS.NodeJS` |
| Chrome, Edge or Chromium | 3D and motion graphics | `chromium` | Chrome or Edge | Chrome or Edge |
| Blender 4.5 or 5.x | optional, realistic 3D | [blender.org](https://www.blender.org/download/) | `brew install --cask blender` | `winget install BlenderFoundation.Blender` |

Still images and video footage need only the first two.

### 2.2 Put the skill where your app looks

```bash
git clone https://github.com/rasikakulasinghe/med-edu-video-studio.git <folder>/med-edu-video-studio
```

| App | `<folder>` for one project | `<folder>` for all projects |
| :--- | :--- | :--- |
| Claude Code | `<your project>/.claude/skills` | `~/.claude/skills` |
| Antigravity | `<your project>/.agents/skills` | `~/.gemini/config/skills` |

In claude.ai, upload the folder as a zip file in the skills settings.

### 2.3 Check and update

```bash
python3 <skill>/scripts/skill_ops.py --doctor      # what works on this computer
python3 <skill>/scripts/skill_ops.py --install     # adds the 3D and motion graphics engines
python3 <skill>/scripts/skill_ops.py --update --dry-run
```

You can also ask in the chat: "Run the doctor of med-edu-video-studio."

## 3. Optional parts and keys

Everything can be done without a paid service.

- **Free offline voice:** `pip install kokoro soundfile numpy`
- **Exact word timing for a recording:** `pip install faster-whisper`. Without it the timing is estimated.

Keys are read only from environment variables. Never paste a key into the chat.

| Variable | For |
| :--- | :--- |
| `GEMINI_API_KEY` | Gemini voice |
| `ELEVENLABS_API_KEY` | ElevenLabs voice |
| `PEXELS_API_KEY`, `PIXABAY_API_KEY` | stock footage and pictures |
| `RUNWAY_API_KEY` | generated footage that starts from a picture you give |
| `KLING_API_KEY` | generated footage |

**Patients:** remove names, numbers, dates and faces before a cloud service sees text or images. The program warns about some patterns in text, but it cannot see what is written inside a picture. `--offline` stops all network use.

## 4. What you choose

You are asked about each of these, unless your message already says it. If you say "you decide", the choice in the last column is used and named, and you can still change it at the storyboard. Three things are always asked: the two approvals, sending anything to a cloud service, and pictures with a restrictive licence.

| Choice | Options | If you say "you decide" |
| :--- | :--- | :--- |
| Visuals, one kind for each clip | 3D anatomy, charts and pathways, image or scan, footage | the kind that fits the topic |
| Length | under 15 s to 3 min; your recording sets it if you have one | 30 to 60 s |
| Shape | 16:9, 9:16, 1:1 | 16:9 |
| Size | 720p, 1080p, 4K | 1080p |
| Sound | silent, voice, voice with music or cues, music only | silent (your recording, if you gave one) |
| Subtitles | off, file for CapCut, burned in, both | off |
| Theme | dark clinical, high contrast, light journal, or your own | dark clinical |
| Level | undergraduate to specialist | postgraduate |
| References | your files, or cited guidelines and papers | cited guidelines and papers |

### 3D anatomy

Three choices:

- **Real models**, included: heart, left kidney, liver with biliary tree, lungs, brain. They come from open anatomy libraries, and their source is shown on screen. You can remove parts, make parts see-through, cut a section and show a scale bar in millimetres.
- **Your own model** (GLB, glTF, OBJ, STL).
- **Schematic organs**: heart (can beat), vessel, biliary tree, brain, kidney, lung, synapse, cell.

`python3 <skill>/scripts/anatomy_library.py` lists the real models, `--show heart` lists the structures of one, and `--find "cystic duct"` searches all of them. Each clip says "Model not yet reviewed by a clinician" until a clinician has looked at the model. To record that review: `anatomy_library.py --sign-off heart --reviewer "Name, role"`. It lapses if the model file changes.

 Labels point to the structure they name; a dashed line means that it lies behind something. You can ask for a view (front, back, left, right, above, below), a section, or a beating heart at a given rate. A scale bar for your own model needs its unit.

### Charts and pathways

Line charts, loops, bar charts with error bars, pathways, decision algorithms and tables. Every chart needs units, and curves that are not measured data say "Schematic".

### Images and footage

A scan is never cropped, stretched or turned, so its side marker stays visible. Labels can point to a spot.

## 5. The two approvals

**Idea.** You see three or four ideas, each with what is shown and what it teaches. Pick one, mix them, or ask for more.

**Storyboard.** You see one preview for each scene (together on `storyboard_sheet_1.jpg`), the words, the labels, the facts with sources, the settings nobody asked you about, and a file `storyboard_viewer.html` that you can open in a browser. There you can approve all scenes or mark some to change, then copy your notes into the chat. Check above all:

- side: from the front, the patient's left is on the right of the picture;
- that each label points to the right structure;
- numbers, units, doses and spelling.

No voice is made and nothing is rendered before you approve. The program refuses an approval while no idea is recorded or a scene has no real preview of its present version. Scene lengths that follow the voice do not need a new approval.

## 6. Examples

**Cardiology lecture from a recording.**
> Use med-edu-video-studio. Make a widescreen clip on pressure-volume loops in aortic stenosis from my recording `as.mp3` and script `as.txt`. Light journal theme, subtitles as a file.

The length follows the recording. You are offered three ways to show it, then a storyboard with the loop drawn from the values you gave, labelled "Schematic" unless they are data.

**Surgical anatomy, vertical.**
> A 40 second vertical clip on the hepatocystic triangle for surgical trainees, narrated with the free voice, with soft music.

The real liver model shows the ducts, gallbladder and portal structures of one person, without the cystic artery; the schematic biliary model shows that artery in its usual place. For variant anatomy or an operative view, give a real model, images or video.

**Silent radiology clip.**
> A silent 60 second clip comparing UIP and NSIP from my two CT images. Point to the honeycombing. Burn in the subtitles.

**Change one scene later.**
> In scene 4 change the target to MAP 65 mmHg or more.

Only that scene is checked, previewed, approved and rendered again.

**Your own theme.**
```bash
python3 <skill>/scripts/brand_kit.py new "Surgery Teaching" --base clinical-dark-studio --institution "Department of Surgery" --accent "#22D3EE" --accent2 "#F59E0B" --logo crest.png
python3 <skill>/scripts/brand_kit.py preview surgery-teaching --out preview.png
python3 <skill>/scripts/brand_kit.py apply surgery-teaching <P>
```

## 7. Commands

The app runs these for you. To work by hand, use this order:

```bash
cd <skill>/scripts
python3 project_init.py <P> --title "SGLT2 inhibitors in heart failure" --mode motion_graphic --idea "From tubule to ventricle" --duration 45 --sound narration_only --tts kokoro --subtitles soft_srt_vtt --specialty pharmacology
python3 asset_fetch.py <P> --source register --kind stills --file figure.png     # your files
python3 asset_fetch.py <P> --source openi --query "aortic stenosis echocardiography" --limit 5
# write <P>/storyboard.json and <P>/clinical_facts.md
python3 storyboard_build.py <P>                    # checks everything first
python3 render_orchestrator.py <P> --preview       # one picture for each scene
python3 storyboard_build.py <P>                    # storyboard.md and storyboard_viewer.html
python3 storyboard_build.py <P> --approve          # after a person has looked
python3 audio_pipeline.py <P> --tts kokoro         # or --audio voice.mp3, right after project_init
python3 render_orchestrator.py <P>
python3 clinical_glossary.py build <P>
python3 subtitle_engine.py <P>
python3 audio_master.py <P>
python3 deliver_qa.py <P>
```

| `skill_ops.py` | Does |
| :--- | :--- |
| `--status <P>` | shows what is finished and what is out of date |
| `--resume <P>` | runs what remains, after approval |
| `--qa <P>` | checks the project and the finished video |
| `--clean <P> --dry-run` | shows which working files could be deleted |
| `--brands`, `--glossaries`, `--presets` | lists what is built in |
| `--test` | runs the automatic tests |

| `anatomy_library.py` | Does |
| :--- | :--- |
| (nothing) | lists the real models and whether they are reviewed |
| `--show <model>` | names, source, licence, changes, and what is missing from the model |
| `--find "<structure>"` | finds a structure in every model |
| `--sign-off <model> --reviewer "Name, role"` | records a clinician's review; `--withdraw <model>` removes it |

`project_init.py --asked visuals,length` records what you chose, and `--user-delegated` that you left the rest to the app. `storyboard_build.py --idea "..."` records an idea later. `--without-previews`, `--accept-fallback` and `asset_fetch.py --accept-licence` are for your explicit yes only.

Less common options:

| Option | Does |
| :--- | :--- |
| `project_init.py --resolution 720p\|1080p\|4k`, `--fps 24\|30\|60` | size and frame rate |
| `project_init.py --script-file`, `--audio-file`, `--reference-file`, `--music-file`, `--sfx-file` | takes your own files along |
| `project_init.py --no-citations`, `--no-disclaimer` | leaves out the source line or the education notice |
| `project_init.py --force` | replaces the settings of a project and keeps a copy |
| `asset_fetch.py --license`, `--attribution` | records the licence and credit of your own file |
| `asset_fetch.py --download-index 1` | takes the second search result instead of the first |
| `audio_pipeline.py --voice` | names another voice of the chosen service |
| `render_orchestrator.py --scenes S02,S04`, `--force` | draws only these scenes, or draws them again |
| `render_orchestrator.py --workers 2` | uses less of the computer for pictures and footage |
| `skill_ops.py --clean <P> --all` | also deletes the voice and its timing |

Two more environment variables: `MED_EDU_BROWSER` gives the path of the browser for 3D when its own is not installed, and `MED_EDU_MAX_DOWNLOAD_MB` the largest download (500).

Add `--json`, `--dry-run` or `--offline` where they apply. The scene fields are in [`references/`](../references/).

## 8. Questions and problems

**It says that the storyboard is not approved, but I approved it.** Something changed since. The message names the scenes. Look at them and approve again. Projects made with an earlier version also need one new approval.

**It says that text or labels do not fit.** The scene has too much on it. Shorten it or split it into two scenes.

**A label has no line.** Its structure is cut away, hidden or out of view, and the storyboard says so. Change the view or the section, or remove the label.

**It refuses a picture because of its licence.** Only public domain, CC0 and CC BY are taken without asking. Choose another picture, or say that you accept the licence; some forbid commercial use or changes.

**It does not read my file.** DICOM, HEIC, PDF, PowerPoint and SVG files must be converted first; the message says to what. Export a DICOM image without patient details.

**The update says that files were changed.** Signing off a model is stored inside the skill folder. Run `--update --force`: it sets the change aside, updates, and puts it back. Look at the model list afterwards.

**The render stopped half way.** Run it again. Finished scenes are kept.

**It says that the model has no such structure.** The message lists the names that the model has. In your own model these are the names of its parts.

**A plain text card appeared, and QA failed.** The engine for that scene is missing or failed. Run `--doctor`, then `--install`. If a card is good enough, render with `--accept-fallback`.

**My model is lying down or facing away.** Ask to turn it (`model_rotation`). The head should be up and the front should face you in the anterior view.

**3D is slow.** Without a graphics card it takes several seconds for each second of video, and Blender takes much longer. Preview first, and use 720p for drafts. While it runs, it shows how many scenes are ready and about how long the rest will take.

**Subtitles have a wrong word.** Correct it in the storyboard. `build/subtitle_checks.txt` lists doubtful words.

**Why is there no fade at the start and end?** So that clips join cleanly in CapCut. Ask for fades on a scene if you want them.

**Where is my video?** `<P>/output/final.mp4`, with `output/subtitles.srt`, `build/voice.wav`, `output/credits.md`, `clinical_facts.md` and `assets_license.md`.

**Windows.** Keep the folder path short, for example `C:\skills\med-edu-video-studio`. Installed Chrome or Edge is found automatically.
