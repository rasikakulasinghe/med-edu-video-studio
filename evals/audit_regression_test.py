#!/usr/bin/env python3
"""One check for each problem found in the skill audit. Needs FFmpeg and Pillow; no network, no paid service.

  python3 evals/audit_regression_test.py            # everything that runs without the Node engines, under a minute
  python3 evals/audit_regression_test.py --live     # also draws every built-in organ and every kind of chart
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import anatomy_library  # noqa: E402
import audio_pipeline  # noqa: E402
from anatomy_library import is_reviewed, load_model, lookup, model_names, plain  # noqa: E402
from clinical_glossary import apply_spelling, correct_text_with_glossary  # noqa: E402
from common import approval_problem, audio_peak_db, load_json, probe_media_duration, save_json, scene_content_hash  # noqa: E402
from render_orchestrator import library_notes  # noqa: E402
from storyboard_checks import ORGAN_PRESETS, check_graphic, validate_storyboard  # noqa: E402


def cli(script: str, *args: Any, rc: int | None = 0) -> str:
    res = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)
    out = res.stdout + res.stderr
    assert rc is None or res.returncode == rc, f"{script} {args} returned {res.returncode}, expected {rc}:\n{out[-3000:]}"
    return out


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def render_without_node(p: Path, *args: str) -> str:
    """Render with only FFmpeg on the PATH, as on a computer without Node.js."""
    tools = p / "tools"
    tools.mkdir(exist_ok=True)
    for name in ("ffmpeg", "ffprobe"):
        if not (tools / name).exists():
            (tools / name).symlink_to(shutil.which(name) or name)
    res = subprocess.run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(p), *args], capture_output=True, text=True,
                         env={**os.environ, "PATH": str(tools)})
    return res.stdout + res.stderr


def new_project(root: Path, name: str, mode: str, scenes: list[dict[str, Any]], *options: str) -> Path:
    p = root / name
    cli("project_init.py", p, "--title", name, "--mode", mode, "--resolution", "720p", "--subtitles", "off", "--sound", "silent", *options)
    write_scenes(p, scenes)
    return p


def write_scenes(p: Path, scenes: list[dict[str, Any]]) -> None:
    for i, s in enumerate(scenes, 1):
        for k, v in {"scene_id": f"S{i:02d}", "title": f"Scene {i}", "duration_sec": 1.0, "visual_directive": "x"}.items():
            s.setdefault(k, v)
    save_json(p / "storyboard.json", {"scenes": scenes})


def problems(mode: str, scene: dict[str, Any], root: Path, **video: Any) -> str:
    sc = {"scene_id": "S01", "title": "T", "visual_directive": "x", "duration_sec": 2, **scene}
    project = {"video": {"mode": mode, "width": 1280, "height": 720, "fps": 30, "engines_3d": ["open_mesh_threejs", "procedural_threejs"], **video},
               "clinical": {"specialty": "general"}, "audio": {"sound_mode": "silent"}, "subtitles": {}}
    return " | ".join(validate_storyboard(project, [sc], root)[0])


CHART = {"type": "line_chart", "x": {"label": "Time", "unit": "h"}, "y": {"label": "Level", "unit": "mg/L"},
         "series": [{"name": "A", "points": [[0, 0], [1, 5], [2, 3]]}, {"name": "B", "points": [[0, 4], [1, 2], [2, 1]]}], "markers": [{"x": 1, "y": 5, "label": "Peak"}]}
GRAPHICS = [
    CHART,
    {**CHART, "type": "loop_chart"},
    {"type": "bar_chart", "y": {"label": "Mortality", "unit": "%"}, "bars": [{"label": "A", "value": 12, "error": 2}, {"label": "B", "value": -4}], "error_label": "95% CI"},
    {"type": "pathway", "steps": [{"text": "Renin", "effect": "increase"}, {"text": "Angiotensin II", "link": "ACE"}, {"text": "Aldosterone", "detail": "Adrenal cortex"}]},
    {"type": "algorithm", "nodes": [{"id": "a", "text": "Shock?", "kind": "decision"}, {"id": "b", "text": "CTPA"}, {"id": "c", "text": "D-dimer"}],
     "edges": [{"from": "a", "to": "b", "label": "Yes"}, {"from": "a", "to": "c", "label": "No"}, {"from": "c", "to": "a"}]},
    {"type": "table", "columns": ["Type", "SVR"], "rows": [["Septic", "↓"], ["Cardiogenic", "↑"]]},
]


# --- Checks before rendering ----------------------------------------------------------------------------------------

def test_organ_is_never_guessed(root: Path) -> None:
    assert "never guessed" in problems("3d_anatomy", {"title": "Nephron of the kidney"}, root)
    assert "no built-in" in problems("3d_anatomy", {"anatomy_preset": "spleen"}, root)
    assert problems("3d_anatomy", {"anatomy_preset": "nephron"}, root)
    assert not problems("3d_anatomy", {"anatomy_preset": "kidney"}, root)


def test_unphysiological_or_false_3d_is_refused(root: Path) -> None:
    assert "pulse" in problems("3d_anatomy", {"anatomy_preset": "brain", "motion": "pulse"}, root)
    assert not problems("3d_anatomy", {"anatomy_preset": "heart", "motion": "pulse", "heart_rate_bpm": 60}, root)
    assert "no real size" in problems("3d_anatomy", {"anatomy_preset": "heart", "scale_bar": "10 mm"}, root)
    (root / "m.obj").write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    assert "model_units" in problems("3d_anatomy", {"asset_path": "m.obj", "scale_bar": "10 mm"}, root)
    assert "does not exist" in problems("3d_anatomy", {"asset_path": "gone.glb"}, root) or problems("3d_anatomy", {"asset_path": "gone.glb"}, root)


def test_graphic_schema(root: Path) -> None:
    for g in GRAPHICS:
        assert not check_graphic(g), (g["type"], check_graphic(g))
    no_unit = copy.deepcopy(CHART)
    del no_unit["y"]["unit"]
    assert any("unit" in e for e in check_graphic(no_unit))
    assert check_graphic({"type": "bar_chart", "y": {"label": "x", "unit": "%"}, "bars": [{"label": "a", "value": 1, "error": 1}]})
    assert check_graphic({"type": "algorithm", "nodes": [{"id": "a", "text": "?", "kind": "decision"}, {"id": "b", "text": "x"}], "edges": [{"from": "a", "to": "b"}]})


def test_schema_file_matches_code(root: Path) -> None:
    scene = load_json(ROOT / "templates" / "project_schema.json")["properties"]["scenes"]["items"]["properties"]
    assert {x for x in scene["anatomy_preset"]["enum"] if x} == set(ORGAN_PRESETS)
    built = re.search(r"export const PRESETS = \{(.*?)\}", (ROOT / "engine/threejs-anatomy/presets.mjs").read_text(encoding="utf-8"), re.S)
    assert set(re.findall(r"(\w+):", built.group(1))) == set(ORGAN_PRESETS)


# --- Library of real models ------------------------------------------------------------------------------------------

def glb_document(path: Path) -> dict:
    raw = path.read_bytes()
    return json.loads(raw[20:20 + int.from_bytes(raw[12:16], "little")])


def test_library_records_match_the_models(root: Path) -> None:
    assert set(model_names()) == {"heart", "kidney", "liver", "lungs", "brain"}
    schema = load_json(ROOT / "templates" / "project_schema.json")["properties"]["scenes"]["items"]["properties"]
    assert {x for x in schema["anatomy_model"]["enum"] if x} == set(model_names())
    for name in model_names():
        info = load_model(name)
        # Allowed: free for any use, with credit.
        assert info["licence"]["name"] in {"CC BY 4.0", "CC0 1.0", "Public domain"}, name
        assert info["credit"] and info["licence"]["name"] in info["credit"] and info["source"]["url"].startswith("https://") and info["changes"], name
        path = anatomy_library.model_file(name)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == info["sha256"], name
        doc = glb_document(path)
        assert len(doc["nodes"]) == len({n["name"] for n in doc["nodes"]}), name
        assert {n["name"] for n in doc["nodes"]} == {s["name"] for s in info["structures"]}, name


def test_library_names_are_unambiguous(root: Path) -> None:
    for name in model_names():
        info = load_model(name)
        own = {plain(s["name"]) for s in info["structures"]}
        seen: dict[str, str] = {}
        for s in info["structures"]:
            for other in map(plain, s.get("synonyms", [])):
                assert other not in own and seen.setdefault(other, s["name"]) == s["name"], (name, other, s["name"], seen.get(other))
    heart = lookup(load_model("heart"))
    assert heart["lad"] == heart["left anterior descending artery"] == "Anterior interventricular artery"
    assert lookup(load_model("lungs"))["rml"] == "Middle lobe of right lung"


def test_library_left_and_right(root: Path) -> None:
    """+x is the patient's left. Two of the sources had sides exchanged."""
    for name, least in {"heart": 3, "liver": 2, "lungs": 8, "brain": 90}.items():
        doc = glb_document(anatomy_library.model_file(name))
        middle = {}
        for n in doc["nodes"]:
            if "mesh" in n:
                a = doc["accessors"][doc["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
                middle[n["name"]] = (a["min"][0] + a["max"][0]) / 2
        pairs = [(k, "Right " + k[5:]) for k in middle if k.startswith("Left ") and "Right " + k[5:] in middle]
        assert len(pairs) >= least, (name, len(pairs))
        wrong = [k for k, r in pairs if middle[k] <= middle[r]]
        assert not wrong, (name, wrong)


def test_library_scene_is_checked(root: Path) -> None:
    scene = {"anatomy_model": "heart", "scale_bar": "10 mm", "callouts": ["LAD", {"text": "Main artery", "anchor": "Pulmonary trunk"}]}
    assert not problems("3d_anatomy", scene, root)
    assert "similar: Mitral valve" in problems("3d_anatomy", {"anatomy_model": "heart", "callouts": [{"text": "x", "anchor": "mitral vlave"}]}, root)
    assert "no 'spleen'" in problems("3d_anatomy", {"anatomy_model": "spleen"}, root)
    assert "one model only" in problems("3d_anatomy", {"anatomy_model": "heart", "anatomy_preset": "heart"}, root)
    assert "pulse" in problems("3d_anatomy", {"anatomy_model": "heart", "motion": "pulse"}, root)
    assert "hide_structures" in problems("3d_anatomy", {"anatomy_model": "liver", "hide_structures": ["Spleen"]}, root)
    assert not problems("3d_anatomy", {"anatomy_model": "liver", "hide_structures": ["Liver"], "see_through_structures": ["Pancreas"]}, root)


def test_library_sign_off_belongs_to_one_file(root: Path) -> None:
    kept = anatomy_library.LIBRARY
    try:
        shutil.copytree(kept / "kidney", root / "library" / "kidney")
        anatomy_library.LIBRARY = root / "library"
        record = root / "library" / "kidney" / "model.json"
        data = json.loads(record.read_text(encoding="utf-8"))
        data["review"] = {"status": "not_reviewed", "reviewer": None, "date": None, "sha256": None, "notes": ""}
        record.write_text(json.dumps(data), encoding="utf-8")
        assert not is_reviewed(load_model("kidney"))
        assert any("not yet reviewed" in n for n in library_notes({"anatomy_model": "kidney"}))
        data["review"] = {"status": "signed_off", "reviewer": "A. Tester, nephrologist", "date": "2026-01-01", "sha256": data["sha256"], "notes": ""}
        record.write_text(json.dumps(data) + " ", encoding="utf-8")
        assert is_reviewed(load_model("kidney"))
        assert library_notes({"anatomy_model": "kidney"}) == (data["credit"],)  # the credit always stays
        with open(root / "library" / "kidney" / "model.glb", "ab") as fh:
            fh.write(b"\0")
        assert not is_reviewed(load_model("kidney"))
    finally:
        anatomy_library.LIBRARY = kept


# --- Words -----------------------------------------------------------------------------------------------------------

def test_no_medical_word_is_replaced(root: Path) -> None:
    text = "Tube thoracostomy, supraspinous fascia, visual aids and flair. Hypocalcemia, not hypercalcemia. Dysphagia and dysphasia."
    terms = ["thoracotomy", "infraspinous", "AIDS", "FLAIR", "hypercalcaemia", "dysphasia", "hyperkalemia"]
    assert correct_text_with_glossary(text, terms)[0] == text
    british = apply_spelling("Hemoglobin and edema with schematic chemotherapy in the literature", "british")
    assert "Haemoglobin" in british and "oedema" in british and "schematic chemotherapy" in british and "literature" in british


# --- Approval --------------------------------------------------------------------------------------------------------

def test_approval_belongs_to_content(root: Path) -> None:
    p = new_project(root, "gate", "motion_graphic", [{"graphic": CHART}, {"on_screen_text": "Two"}], "--idea", "Curves")
    assert load_json(p / "project.json")["gates"]["idea_approved"] is True
    cli("render_orchestrator.py", p, rc=3)
    facts = p / "clinical_facts.md"
    clean = facts.read_text(encoding="utf-8")
    facts.write_text(clean + "\n- UNVERIFIED: half-life 6 h\n", encoding="utf-8")
    cli("storyboard_build.py", p, "--approve", rc=3)
    facts.write_text(clean, encoding="utf-8")
    cli("storyboard_build.py", p, "--approve")
    state = lambda: approval_problem(load_json(p / "project.json"), load_json(p / "storyboard.json")["scenes"], p)
    assert state() is None
    sb = load_json(p / "storyboard.json")
    sb["scenes"][0]["duration_sec"] = 1.5  # timing alone keeps the approval
    save_json(p / "storyboard.json", sb)
    assert state() is None
    sb["scenes"][0]["graphic"]["series"][0]["points"][1][1] = 50  # a changed value reopens it, and is named
    save_json(p / "storyboard.json", sb)
    assert "S01" in state() and "S02" not in state()
    cli("render_orchestrator.py", p, rc=3)


def test_every_visual_field_changes_the_cache(root: Path) -> None:
    project = {"video": {"mode": "3d_anatomy", "width": 1, "height": 1, "fps": 30}, "clinical": {}, "subtitles": {}, "brand_kit": "clinical-dark-studio"}
    base = {"scene_id": "S01", "title": "T", "duration_sec": 1}
    seen = {scene_content_hash(base, project, root)}
    for k, v in {"citation_tag": "X", "on_screen_text": "X", "graphic": CHART, "heart_rate_bpm": 60, "focus": [0, 0], "fit": "cover", "loop_clip": True,
                 "model_units": "mm", "camera": {"view": "superior"}, "callouts": [{"text": "a", "anchor": [0, 0]}], "chapter": "c", "frame": False}.items():
        seen.add(scene_content_hash({**base, k: v}, project, root))
    assert len(seen) == 13


def test_text_card_is_never_delivered_silently(root: Path) -> None:
    p = new_project(root, "fallback", "motion_graphic", [{"graphic": CHART}])
    cli("storyboard_build.py", p, "--approve")
    out = render_without_node(p)
    assert "text card" in out, out[-1500:]
    cli("audio_master.py", p, rc=None)
    assert "QA RESULT: FAIL" in cli("deliver_qa.py", p, rc=None), "a chart replaced by a text card must not be delivered"
    render_without_node(p, "--accept-fallback")
    cli("audio_master.py", p)
    assert "QA RESULT: PASS" in cli("deliver_qa.py", p)


def test_existing_project_is_kept(root: Path) -> None:
    p = new_project(root, "keep", "motion_graphic", [{}])
    before = (p / "project.json").read_text(encoding="utf-8")
    cli("project_init.py", p, "--title", "Other", "--mode", "still_image", rc=None)
    assert (p / "project.json").read_text(encoding="utf-8") == before


# --- Voice and sound ------------------------------------------------------------------------------------------------

def _tone(path: Path, seconds: float, volume: float = 0.4) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(b"".join(int(32000 * volume * math.sin(i * 0.06)).to_bytes(2, "little", signed=True) for i in range(int(24000 * seconds))))


def _voice(p: Path, synth: Callable[..., None]) -> int:
    old = audio_pipeline.synthesize_tts, audio_pipeline.transcribe_with_whisper, sys.argv
    audio_pipeline.synthesize_tts, audio_pipeline.transcribe_with_whisper = synth, lambda wav: None
    sys.argv = ["audio_pipeline.py", str(p), "--tts", "kokoro"]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return audio_pipeline.main()
    finally:
        audio_pipeline.synthesize_tts, audio_pipeline.transcribe_with_whisper, sys.argv = old


def test_generated_voice(root: Path) -> None:
    img = root / "scan.png"
    from PIL import Image
    Image.new("RGB", (640, 400), (90, 90, 90)).save(img)
    p = new_project(root, "voice", "still_image", [
        {"asset_path": str(img), "narration": "The first scene speaks for quite some time.", "duration_sec": 1},
        {"asset_path": str(img), "narration": "The second scene.", "duration_sec": 6},
    ], "--sound", "narration_only", "--tts", "kokoro")
    (p / "script.txt").write_text("An older text that must not be spoken.\n", encoding="utf-8")
    said: list[str] = []

    def synth(provider: str, text: str, out: Path, voice_id: str = "") -> None:
        said.append(text)
        _tone(out, 3.0 if "first" in text else 1.2)

    assert _voice(p, synth) == 3 and not said, "no voice may be made before approval"
    cli("storyboard_build.py", p, "--approve")
    assert _voice(p, synth) == 0
    assert said == ["The first scene speaks for quite some time.", "The second scene."]
    scenes = load_json(p / "storyboard.json")["scenes"]
    assert scenes[0]["duration_sec"] >= 3.6, "the scene must be long enough for its speech"
    assert abs(probe_media_duration(p / "build/voice.wav") - sum(s["duration_sec"] for s in scenes)) < 0.05
    cli("render_orchestrator.py", p)  # fitting the time to the voice keeps the approval
    cli("audio_master.py", p)
    assert "QA RESULT: PASS" in cli("deliver_qa.py", p)
    # One edited scene: approval again, and only that scene is spoken again. The old voice cannot be delivered.
    sb = load_json(p / "storyboard.json")
    sb["scenes"][1]["narration"] = "The second scene, corrected."
    save_json(p / "storyboard.json", sb)
    cli("storyboard_build.py", p, "--approve")
    assert "QA RESULT: FAIL" in cli("deliver_qa.py", p, rc=None)
    said.clear()
    assert _voice(p, synth) == 0 and said == ["The second scene, corrected."]


def test_silent_recording_is_refused(root: Path) -> None:
    p = new_project(root, "mute", "motion_graphic", [{"narration": "Words"}], "--sound", "narration_only")
    _tone(root / "mute.wav", 2, 0.0)
    assert "silent" in cli("audio_pipeline.py", p, "--audio", root / "mute.wav", rc=2)


def test_music_without_voice(root: Path) -> None:
    clip = root / "c.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=1", "-pix_fmt", "yuv420p", str(clip))
    p = new_project(root, "music", "broll_clip", [{"asset_path": str(clip), "duration_sec": 4}], "--sound", "music_only", "--bg-music", "ambient_bed")
    cli("storyboard_build.py", p, "--approve")
    cli("render_orchestrator.py", p)
    cli("audio_master.py", p)
    assert audio_peak_db(p / "output/final.mp4") > -40
    assert abs(probe_media_duration(p / "output/final.mp4") - 4) < 0.1, "a short clip must hold its last picture"
    assert "QA RESULT: PASS" in cli("deliver_qa.py", p)


# --- Pictures ----------------------------------------------------------------------------------------------------------

def test_scan_keeps_its_edges(root: Path) -> None:
    """The side marker in the corner of a scan stays visible in the first, middle and last frame, in every shape."""
    from PIL import Image, ImageDraw
    img = root / "xray.png"
    im = Image.new("RGB", (900, 1100), (70, 70, 70))
    d = ImageDraw.Draw(im)
    for box in ((0, 0, 60, 60), (840, 1040, 900, 1100)):
        d.rectangle(box, fill=(255, 0, 0))
    im.save(img)
    for aspect in ("16:9", "9:16"):
        p = new_project(root, "edges" + aspect[0], "still_image", [{"asset_path": str(img), "callouts": [{"text": "Air", "anchor": [0.5, 0.5]}], "citation_tag": "Src"}],
                        "--aspect", aspect, "--specialty", "radiology")
        cli("storyboard_build.py", p, "--approve")
        cli("render_orchestrator.py", p)
        for t in ("0", "0.5", "0.9"):
            f = root / "f.png"
            ffmpeg("-ss", t, "-i", str(p / "build/chunks/S01.mp4"), "-frames:v", "1", str(f))
            with Image.open(f) as fr:
                w, h = fr.size
                red = [(x, y) for x in range(0, w, 4) for y in range(0, h, 4) if fr.getpixel((x, y))[0] > 180 and max(fr.getpixel((x, y))[1:]) < 90]
            xs, ys = [q[0] for q in red], [q[1] for q in red]
            assert red and max(xs) - min(xs) > 0.55 * (max(ys) - min(ys)), f"a corner marker is missing at {t} s in {aspect}"


def test_scripts_and_symbols_have_glyphs(root: Path) -> None:
    from overlay import uncovered_chars
    assert uncovered_chars("PaCO₂ ≥ 45 µmol/L β₁ → ↑ හෘදය இதயம் ½ °C ±") == ""
    assert uncovered_chars("心") == "心"


# --- Instructions -----------------------------------------------------------------------------------------------------

def test_instructions(root: Path) -> None:
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    front = skill.split("---")[1]
    desc = " ".join(front.split("description: >-")[1].split("metadata:")[0].split())
    assert len(desc) <= 1024 and "<" not in desc
    assert "AskUserQuestion" in skill and "ask_question" in skill
    assert len(skill) < 8000, "SKILL.md is read in every session; keep it short"
    for name in set(re.findall(r"references/([\w<>]+\.md)", skill)):
        if "<" not in name:
            assert (ROOT / "references" / name).is_file(), name
    text = skill + "".join(f.read_text(encoding="utf-8") for f in (ROOT / "references").glob("*.md"))
    for script, flags in re.findall(r"(\w+\.py) <P>((?: --[\w-]+)+)", text):
        usage = cli(script, "--help")
        for flag in flags.split():
            assert flag in usage, f"{script} has no {flag}"
    # Every table of card options keeps to the limit of four.
    intake = (ROOT / "references/intake_and_ideas.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `(\w+)` \|[^|]+\|([^|]+)\|", intake, re.M)
    assert 1 <= len(rows) <= 4
    for header, options in rows:
        assert len(header) <= 12 and 2 <= len(options.split("·")) <= 4, header


# --- Real engines -------------------------------------------------------------------------------------------------------

def documented_names() -> dict[str, list[str]]:
    """The structure names that references/mode_3d_anatomy.md promises for each built-in organ."""
    text = (ROOT / "references/mode_3d_anatomy.md").read_text(encoding="utf-8")
    out = {}
    for organ, line in re.findall(r"^- `(\w+)`(?: \(\w+\))?: (.+)$", text, re.M):
        if organ not in ORGAN_PRESETS:  # an alias
            continue
        names: list[str] = []
        for item in line.split(", "):
            parts = item.split(" / ")
            tail = parts[-1].split(" ", 1)[1] if len(parts) > 1 else ""
            names += [f"{x} {tail}" for x in parts[:-1]] + [parts[-1]]
        out[organ] = [n for n in names if n != "the five lobes"]
    return out


def live_every_named_structure(root: Path) -> None:
    scenes = []
    for organ, names in documented_names().items():
        assert len(names) >= 5, organ
        for i in range(0, len(names), 6):
            scenes.append({"scene_id": f"S{len(scenes) + 1:02d}", "anatomy_preset": organ, "title": organ, "motion": "static",
                           "callouts": [{"text": n, "anchor": n} for n in names[i:i + 6]]})
    assert {s["anatomy_preset"] for s in scenes} == set(ORGAN_PRESETS)
    p = new_project(root, "names", "3d_anatomy", scenes)
    out = cli("render_orchestrator.py", p, "--preview")
    assert "pillow" not in out and "text_card" not in out, out[-1500:]
    assert out.count("3d_viewport_still") == len(scenes), out[-1500:]


def live_every_library_name(root: Path) -> None:
    scenes = []
    for model in model_names():
        info = load_model(model)
        names = [s["name"] for s in info["structures"]] + list(info["landmarks"]) + list(info["either_side"])[:12]
        for i in range(0, len(names), 7):
            scenes.append({"scene_id": f"S{len(scenes) + 1:02d}", "anatomy_model": model, "title": model, "motion": "static",
                           "callouts": [{"text": f"{i + k}", "anchor": n} for k, n in enumerate(names[i:i + 7])]})
    p = new_project(root, "library", "3d_anatomy", scenes)
    out = cli("render_orchestrator.py", p, "--preview")
    assert out.count("3d_viewport_still") == len(scenes), out[-1500:]


def live_library_section(root: Path) -> None:
    """The cut face of a real model is filled, and hidden or glass parts change the picture."""
    from PIL import Image, ImageChops
    cut = {"enabled": True}
    p = new_project(root, "cut", "3d_anatomy", [
        {"anatomy_model": "brain", "camera": {"view": "anterior"}, "cutaway": {**cut, "axis": "z", "end": 0.1}, "motion": "static"},
        {"anatomy_model": "liver", "motion": "static"},
        {"anatomy_model": "liver", "motion": "static", "hide_structures": ["Liver"], "callouts": ["Common bile duct"]},
        {"anatomy_model": "liver", "motion": "static", "see_through_structures": ["Liver"], "callouts": ["Common bile duct"]},
    ])
    cli("render_orchestrator.py", p, "--preview")
    pics = [Image.open(p / f"build/previews/S0{i}.png").convert("RGB") for i in (1, 2, 3, 4)]
    white = sum(n for n, (r, g, b) in pics[0].getcolors(1 << 24) if r > 225 and 210 < g < 245 and 195 < b < 235)
    assert white > 0.02 * pics[0].width * pics[0].height, white  # white matter shows only on a filled cut face
    assert ImageChops.difference(pics[1], pics[2]).getbbox() and ImageChops.difference(pics[1], pics[3]).getbbox()


def live_wrong_structure_is_refused(root: Path) -> None:
    p = new_project(root, "wrong", "3d_anatomy", [{"anatomy_preset": "heart", "callouts": [{"text": "x", "anchor": "tibia"}]}])
    assert "no structure called" in cli("render_orchestrator.py", p, "--preview", rc=None)


def live_heart_beats(root: Path) -> None:
    from PIL import Image, ImageChops
    p = new_project(root, "beat", "3d_anatomy", [{"anatomy_preset": "heart", "motion": "pulse", "heart_rate_bpm": 60}])
    cli("storyboard_build.py", p, "--approve")
    cli("render_orchestrator.py", p)
    frames = []
    for i, t in enumerate(("0", "0.38")):
        f = root / f"beat{i}.png"
        ffmpeg("-ss", t, "-i", str(p / "build/chunks/S01.mp4"), "-frames:v", "1", str(f))
        frames.append(Image.open(f).convert("L"))
    box = ImageChops.difference(*frames).point(lambda v: 255 if v > 30 else 0).getbbox()
    assert box and box[2] - box[0] > 100, "diastole and systole look the same"


def live_every_graphic(root: Path) -> None:
    p = new_project(root, "graphics", "motion_graphic", [{"graphic": copy.deepcopy(g), "duration_sec": 2} for g in GRAPHICS])
    out = cli("render_orchestrator.py", p, "--preview")
    assert out.count("remotion_still") == len(GRAPHICS), out[-1500:]


def _whole_project(root: Path, name: str, mode: str, scene: dict[str, Any]) -> None:
    """From storyboard to QA with the real engine: joins cleanly, one keyframe a second, fades only where asked."""
    p = new_project(root, name, mode, [{**copy.deepcopy(scene), "duration_sec": 2, "fade_edges": True}, {**copy.deepcopy(scene), "duration_sec": 1}])
    cli("storyboard_build.py", p, "--approve")
    cli("render_orchestrator.py", p)
    cli("audio_master.py", p)
    assert "QA RESULT: PASS" in cli("deliver_qa.py", p)
    final = str(p / "output/final.mp4")
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=pix_fmt,color_space,color_range:packet=flags",
                            "-of", "csv", final], capture_output=True, text=True).stdout
    assert "yuv420p,tv,bt709" in probe, probe[-200:]
    assert probe.count("packet,K") >= 3, "one keyframe a second is needed to cut the clip in an editor"
    from PIL import Image, ImageStat
    light = []
    for i, t in enumerate(("0", "1", "2.05")):
        f = root / f"{name}{i}.png"
        ffmpeg("-ss", t, "-i", final, "-frames:v", "1", str(f))
        light.append(ImageStat.Stat(Image.open(f).convert("L")).mean[0])
    assert light[0] < 2 and light[1] > 5 and light[2] > 5, f"fades: {light}"


def live_motion_graphic_to_qa(root: Path) -> None:
    _whole_project(root, "wholemg", "motion_graphic", {"graphic": CHART})


def live_3d_to_qa(root: Path) -> None:
    _whole_project(root, "whole3d", "3d_anatomy", {"anatomy_preset": "kidney"})


def live_overfull_slide_is_refused(root: Path) -> None:
    long = "Very long callout text that goes on and on about nothing in particular " * 14
    p = new_project(root, "overfull", "motion_graphic", [{"callouts": [long] * 6}])
    assert "does not fit" in cli("render_orchestrator.py", p, "--preview", rc=None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="Also draw with Three.js and Remotion (must be installed).")
    ap.add_argument("--only", default="", help="Run only the tests whose name contains this text.")
    args = ap.parse_args()
    tests = [(n, f) for n, f in globals().items() if callable(f) and (n.startswith("test_") or (args.live and n.startswith("live_"))) and args.only in n]
    failed = []
    for name, fn in tests:
        root = Path(tempfile.mkdtemp(prefix="med_edu_audit_"))
        try:
            fn(root)
            print(f"[PASS] {name}", flush=True)
        except Exception as exc:  # noqa: BLE001 - every test runs, and all failures are listed
            failed.append(name)
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}", flush=True)
        finally:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{len(tests) - len(failed)} of {len(tests)} passed." + (f" Failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
