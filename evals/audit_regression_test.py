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
import signal
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import anatomy_library  # noqa: E402
import audio_pipeline  # noqa: E402
import common  # noqa: E402
import overlay  # noqa: E402
from anatomy_library import is_reviewed, load_model, lookup, model_names, plain  # noqa: E402
from clinical_glossary import apply_spelling, correct_text_with_glossary  # noqa: E402
from common import approval_problem, audio_peak_db, load_json, probe_media_duration, save_json, scene_content_hash  # noqa: E402
from storyboard_checks import ORGAN_PRESETS, check_graphic, library_notes, validate_storyboard  # noqa: E402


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
    cli("project_init.py", p, "--title", name, "--mode", mode, "--resolution", "720p", "--subtitles", "off", "--sound", "silent", "--idea", "Test", *options)
    write_scenes(p, scenes)
    return p


def approve(p: Path, rc: int = 0) -> str:
    """Approve as a user who was shown planning cards, so that the check needs no drawing engine."""
    return cli("storyboard_build.py", p, "--approve", "--without-previews", rc=rc)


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


# --- Text and labels in the picture -------------------------------------------------------------------------------------

LAYOUT = {"video": {"mode": "still_image", "width": 1920, "height": 1080}, "clinical": {}, "subtitles": {"mode": "off"}}


def test_on_screen_text_is_drawn(root: Path) -> None:
    """It was left out of 3D, still and footage scenes without a word."""
    from PIL import Image, ImageChops
    brand = common.load_brand_kit(root)
    scene = {"scene_id": "S01", "title": "T", "on_screen_text": "Half of patients have no symptoms"}
    pics = []
    for i, sc in enumerate((scene, {**scene, "on_screen_text": ""})):
        overlay.build_frame(sc, LAYOUT, brand, root / f"{i}.png")
        pics.append(Image.open(root / f"{i}.png"))
    assert ImageChops.difference(*pics).getbbox()
    burned = {**LAYOUT, "subtitles": {"mode": "burned_in"}}
    assert overlay.frame_text(scene, burned) == "", "the captions already show these words"
    assert overlay.frame_text({**scene, "narration": "Other words"}, burned)


def test_text_is_never_cut_off(root: Path) -> None:
    """Long titles, labels and sources ended in an ellipsis. Now they get more lines, or the storyboard check says so."""
    long = "a long run of words that goes on "
    img = root / "a.png"
    from PIL import Image
    Image.new("RGB", (1600, 900)).save(img)
    ok = {"asset_path": str(img), "title": "Why the right main bronchus is where most inhaled foreign bodies come to rest in adults", "citation_tag": long * 5}
    assert not problems("still_image", ok, root)
    for bad, word in (({"title": long * 12}, "title"), ({"callouts": [long * 6]}, "label"), ({"citation_tag": long * 30}, "source"), ({"on_screen_text": long * 20}, "on_screen_text")):
        found = problems("still_image", {"asset_path": str(img), **bad}, root)
        assert word in found and "shorten" in found, (word, found)


def test_pointers_go_around_other_labels(root: Path) -> None:
    """In 9:16 and 1:1 a pointer from the lower row passed behind the upper row and seemed to start at another label."""
    brand = common.load_brand_kit(root)
    names = [{"text": f"Label {i}", "anchor": [0.5, 0.5]} for i in range(6)]
    for w, h in ((1080, 1920), (1080, 1080)):
        for labels in (names, [{**n, "text": n["text"] + " with a longer name that takes a row"} for n in names[:4]]):
            boxes = overlay.build_frame({"title": "T", "callouts": labels}, {**LAYOUT, "video": {"width": w, "height": h}}, brand, None).boxes
            for i, b in enumerate(boxes):
                line = b["path"]
                assert all(0 < x < w for x, _ in line)
                for (x0, y0), (x1, y1) in zip(line, line[1:]):
                    for k in range(21):
                        x, y = x0 + (x1 - x0) * k / 20, y0 + (y1 - y0) * k / 20
                        hit = [o["text"] for j, o in enumerate(boxes) if j != i and o["x0"] < x < o["x1"] and o["y0"] < y < o["y1"]]
                        assert not hit, (b["text"], hit)
                assert line[-1][1] <= min(o["y0"] for o in boxes)


def test_label_of_a_removed_structure(root: Path) -> None:
    said = problems("3d_anatomy", {"anatomy_model": "kidney", "hide_structures": ["Renal medulla"], "callouts": ["Renal pyramid"]}, root)
    assert "hide_structures removes" in said, said
    assert not problems("3d_anatomy", {"anatomy_model": "kidney", "hide_structures": ["Renal medulla"], "callouts": ["Renal cortex"]}, root)
    assert "target_meshes" in problems("3d_anatomy", {"anatomy_model": "heart", "cutaway": {"enabled": True, "target_meshes": ["Banana"]}}, root)


def test_charts_show_all_their_data(root: Path) -> None:
    """A value beyond a fixed axis was drawn outside the chart, and bars could start above zero."""
    tight = copy.deepcopy(CHART)
    tight["y"]["max"] = 4
    assert any("5" in e and "widen" in e for e in check_graphic(tight))
    bars = {"type": "bar_chart", "y": {"label": "x", "unit": "%", "min": 40}, "bars": [{"label": "a", "value": 45}, {"label": "b", "value": 50}]}
    assert any("include 0" in e for e in check_graphic(bars))
    assert not check_graphic({**bars, "y": {"label": "x", "unit": "%", "min": 0, "max": 100}})


def test_wrong_storyboard_gets_a_message(root: Path) -> None:
    """These stopped with a Python traceback."""
    assert "in quotes" in problems("motion_graphic", {"title": 5}, root) and "in quotes" in problems("motion_graphic", {"citation_tag": ["a"]}, root)
    assert "object" in problems("3d_anatomy", {"anatomy_model": "heart", "cutaway": True}, root)
    assert "three numbers" in problems("3d_anatomy", {"anatomy_model": "heart", "model_rotation": 90}, root)
    p = new_project(root, "shape", "motion_graphic", [{"callout": ["x"]}])
    assert "did you mean 'callouts'" in cli("storyboard_build.py", p, rc=2)  # the label would be missing
    p = new_project(root, "merge", "3d_anatomy", [{"anatomy_model": "heart"}, {"anatomy_model": "heart"}])
    assert cli("storyboard_build.py", p).count("signed off") == 1, "the same warning is said once for all scenes"
    save_json(p / "storyboard.json", [{"scene_id": "S01"}])
    assert "list of scenes" in cli("storyboard_build.py", p, rc=2)


# --- Words -----------------------------------------------------------------------------------------------------------

def test_no_medical_word_is_replaced(root: Path) -> None:
    text = "Tube thoracostomy, supraspinous fascia, visual aids and flair. Hypocalcemia, not hypercalcemia. Dysphagia and dysphasia."
    terms = ["thoracotomy", "infraspinous", "AIDS", "FLAIR", "hypercalcaemia", "dysphasia", "hyperkalemia"]
    assert correct_text_with_glossary(text, terms)[0] == text
    british = apply_spelling("Hemoglobin and edema with schematic chemotherapy in the literature", "british")
    assert "Haemoglobin" in british and "oedema" in british and "schematic chemotherapy" in british and "literature" in british


# --- Approval --------------------------------------------------------------------------------------------------------

def test_approval_belongs_to_content(root: Path) -> None:
    p = new_project(root, "gate", "motion_graphic", [{"graphic": CHART}, {"on_screen_text": "Two"}])
    assert load_json(p / "project.json")["gates"]["idea_approved"] is True
    cli("render_orchestrator.py", p, rc=3)
    facts = p / "clinical_facts.md"
    clean = facts.read_text(encoding="utf-8")
    facts.write_text(clean + "\n- UNVERIFIED: half-life 6 h\n", encoding="utf-8")
    approve(p, rc=3)
    facts.write_text(clean, encoding="utf-8")
    approve(p)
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


def test_both_gates_are_needed(root: Path) -> None:
    """Approval was possible without a picked idea and without a single real preview."""
    p = root / "gates"
    cli("project_init.py", p, "--title", "G", "--mode", "motion_graphic")
    write_scenes(p, [{"graphic": CHART}])
    assert "Gate 1" in cli("storyboard_build.py", p, "--approve", rc=3)
    assert "S01" in cli("storyboard_build.py", p, "--idea", "Curves", "--approve", rc=3)
    out = render_without_node(p, "--preview")  # no engine: a planning card is not a preview
    assert "planning cards" in out, out
    assert "BLOCKED (Gate 2)" in cli("storyboard_build.py", p, "--approve", rc=3)
    project = load_json(p / "project.json")
    assert project["gates"]["idea_approved"] and not project["gates"]["storyboard_approved"]
    approve(p)


def test_settings_say_who_chose_them(root: Path) -> None:
    p = root / "who"
    out = cli("project_init.py", p, "--title", "W", "--mode", "still_image", "--asked", "visuals,length", "--idea", "x")
    project = load_json(p / "project.json")
    assert project["audio"]["sound_mode"] == "silent" and project["subtitles"]["mode"] == "off", "the defaults that SKILL.md states"
    assert project["decisions"]["length"] == "user" and project["decisions"]["sound"] == "default"
    assert "Not asked" in out and "sound: silent" in out and "length" not in out.split("Not asked")[1]
    cli("project_init.py", root / "x", "--title", "W", "--mode", "still_image", "--asked", "nonsense", rc=2)
    free = cli("project_init.py", root / "free", "--title", "W", "--mode", "still_image", "--asked", "visuals", "--user-delegated")
    assert "Not asked" not in free


def test_unchanged_previews_are_kept(root: Path) -> None:
    from PIL import Image
    img = root / "a.png"
    Image.new("RGB", (640, 400), (90, 90, 90)).save(img)
    p = new_project(root, "kept", "still_image", [{"asset_path": str(img)}, {"asset_path": str(img)}])
    assert "2 scene still(s) written" in cli("render_orchestrator.py", p, "--preview")
    sb = load_json(p / "storyboard.json")
    sb["scenes"][1]["title"] = "Another title"
    sb["scenes"][0]["duration_sec"] = 3  # the length does not change a still picture
    save_json(p / "storyboard.json", sb)
    assert "1 scene still(s) written, 1 unchanged" in cli("render_orchestrator.py", p, "--preview")
    cli("storyboard_build.py", p, "--approve")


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
    approve(p)
    out = render_without_node(p)
    assert "text card" in out, out[-1500:]
    cli("audio_master.py", p, rc=None)
    assert "QA RESULT: FAIL" in cli("deliver_qa.py", p, rc=None), "a chart replaced by a text card must not be delivered"
    render_without_node(p, "--accept-fallback")
    cli("audio_master.py", p)
    assert "QA RESULT: PASS" in cli("deliver_qa.py", p)
    # Agreeing to one card is not agreeing to the next one.
    sb = load_json(p / "storyboard.json")
    sb["scenes"][0]["title"] = "A different scene"
    save_json(p / "storyboard.json", sb)
    approve(p)
    render_without_node(p)
    assert "QA RESULT: FAIL" in cli("deliver_qa.py", p, rc=None)


def test_stopped_render_is_not_taken_for_finished(root: Path) -> None:
    """A forced render that was stopped left half a file with the mark of a finished scene."""
    from PIL import Image
    img = root / "a.png"
    Image.effect_noise((1900, 1000), 90).convert("RGB").save(img)
    p = new_project(root, "stop", "still_image", [{"asset_path": str(img), "duration_sec": 20, "motion": "gentle_zoom"}])
    approve(p)
    save_state = lambda: load_json(p / "storyboard.json")["scenes"][0]
    sb = load_json(p / "storyboard.json")
    sb["scenes"][0].update(render_status="rendered", chunk_path="build/chunks/S01.mp4",
                           rendered_hash=scene_content_hash(sb["scenes"][0], load_json(p / "project.json"), p))
    save_json(p / "storyboard.json", sb)
    (p / "build/chunks/S01.mp4").write_bytes(b"old")
    proc = subprocess.Popen([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(p), "--force"], stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert proc.stdout is not None and "finished scenes are kept" in proc.stdout.readline()
    end = time.monotonic() + 20
    while save_state().get("rendered_hash") and time.monotonic() < end:
        time.sleep(0.05)
    os.killpg(proc.pid, signal.SIGKILL) if hasattr(os, "killpg") else proc.kill()
    proc.wait()
    assert save_state()["render_status"] != "rendered" and not save_state()["rendered_hash"]


def test_every_scene_is_in_the_contact_sheet(root: Path) -> None:
    import deliver_qa
    scenes = [{"scene_id": f"S{i:02d}", "duration_sec": 20 if i == 1 else 1} for i in range(1, 11)]
    assert {n for n, _ in deliver_qa.sample_times(scenes, 29)} == {s["scene_id"] for s in scenes}
    assert len(deliver_qa.sample_times(scenes[:1], 20)) == 6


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
    approve(p)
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
    approve(p)
    assert "QA RESULT: FAIL" in cli("deliver_qa.py", p, rc=None)
    said.clear()
    assert _voice(p, synth) == 0 and said == ["The second scene, corrected."]


def test_recording_is_never_dropped(root: Path) -> None:
    """A recording given to a silent project was ignored. Its sentence times are written in a short file."""
    p = new_project(root, "late", "motion_graphic", [{"narration": "One two three. Four five six.", "duration_sec": 4}])
    _tone(root / "v.wav", 4)
    assert "now 'narration_only'" in cli("audio_pipeline.py", p, "--audio", root / "v.wav")
    assert load_json(p / "project.json")["audio"]["sound_mode"] == "narration_only"
    rows = (p / "build/voice_timing.txt").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 2 and rows[1].endswith("Four five six.") and float(rows[1].split(" - ")[0]) > 1


def test_silent_recording_is_refused(root: Path) -> None:
    p = new_project(root, "mute", "motion_graphic", [{"narration": "Words"}], "--sound", "narration_only")
    _tone(root / "mute.wav", 2, 0.0)
    assert "silent" in cli("audio_pipeline.py", p, "--audio", root / "mute.wav", rc=2)


def test_music_without_voice(root: Path) -> None:
    clip = root / "c.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=1", "-pix_fmt", "yuv420p", str(clip))
    p = new_project(root, "music", "broll_clip", [{"asset_path": str(clip), "duration_sec": 4}], "--sound", "music_only", "--bg-music", "ambient_bed")
    approve(p)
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
        approve(p)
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


# --- Files, licences and credits ---------------------------------------------------------------------------------------

def test_two_models_with_one_name(root: Path) -> None:
    """The second femur.stl replaced the first one, and two OBJ files shared one material file."""
    p = new_project(root, "mesh", "3d_anatomy", [{"anatomy_preset": "heart"}])
    for side, x in (("left", 1), ("right", 2)):
        (root / side).mkdir()
        (root / side / "femur.stl").write_text(f"solid\nvertex 0 0 0\nvertex {x} 0 0\nvertex 0 1 0\nendsolid", encoding="utf-8")
        (root / side / "tibia.obj").write_text(f"mtllib m.mtl\nv {x} 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8")
        (root / side / "m.mtl").write_text(f"newmtl {side}\n", encoding="utf-8")
        for name in ("femur.stl", "tibia.obj"):
            cli("asset_fetch.py", p, "--source", "register", "--kind", "meshes", "--file", root / side / name)
    meshes = p / "assets/meshes"
    assert len(list(meshes.glob("*/femur.obj"))) == 2
    assert {f.read_text(encoding="utf-8").strip() for f in meshes.glob("*/m.mtl")} == {"newmtl left", "newmtl right"}


def test_only_free_licences(root: Path) -> None:
    from asset_fetch import licence_status
    for text in ("CC BY 4.0", "CC0 1.0", "Public domain", "CC-BY-3.0", "cc-by"):
        assert licence_status(text) == "free", text
    for text in ("CC BY-SA 4.0", "CC-BY-NC 2.0", "CC BY-NC-ND 4.0", "GFDL", "Attribution-ShareAlike"):
        assert licence_status(text) == "restricted", text
    for text in ("not stated", "Pexels License (Free Stock)", ""):
        assert licence_status(text) == "unclear", text
    out = cli("asset_fetch.py", root, "--source", "nih3d")
    assert "Not suitable: Z-Anatomy" in out and "SA 2.1" not in out


def test_unusable_file_gets_help(root: Path) -> None:
    for ext, word in (("dcm", "DICOM"), ("heic", "JPEG"), ("pptx", "slide"), ("pdf", "page")):
        (root / f"x.{ext}").write_bytes(b"x")
        assert word in cli("asset_fetch.py", root, "--source", "register", "--kind", "stills", "--file", root / f"x.{ext}", rc=2)


def test_credits_go_with_the_clip(root: Path) -> None:
    from deliver_qa import write_credits
    p = new_project(root, "credit", "3d_anatomy", [{"anatomy_model": "heart", "citation_tag": "Gray's Anatomy", "hide_structures": ["Aorta"]}, {"anatomy_preset": "cell"}])
    text = write_credits(load_json(p / "project.json"), load_json(p / "storyboard.json")["scenes"], p).read_text(encoding="utf-8")
    for word in ("Gray's Anatomy", "S02 Scene 2: no source given", "CC BY 4.0", "NOT YET REVIEWED", "Schematic model, not to scale: S02", "S01 (Aorta)"):
        assert word in text, (word, text)


def test_viewer_never_says_approved_by_itself(root: Path) -> None:
    """The copied review said APPROVED for scenes that nobody had looked at."""
    page = (ROOT / "templates/storyboard_viewer.html").read_text(encoding="utf-8")
    assert '|| { status: "approved"' not in page and "NOT APPROVED YET" in page and "notices" in page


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
    # Each card keeps to the limits of both apps: 1 to 4 questions, 2 to 4 options, short headers.
    intake = (ROOT / "references/intake_and_ideas.md").read_text(encoding="utf-8")
    cards = intake.split("### Card ")[1:]
    assert len(cards) >= 2
    for card in cards:
        rows = re.findall(r"^\| `(\w+)` \|[^|]+\|([^|]+)\|", card, re.M)
        assert 1 <= len(rows) <= 4, card[:40]
        for header, options in rows:
            assert len(header) <= 12 and 2 <= len(options.split("·")) <= 4, header
    # Every setting a person can choose has a name that --asked accepts, and the guide lists all of them.
    from common import SETTINGS
    for key, _, _ in SETTINGS:
        assert f"`{key}`" in intake, key


def test_captions_have_even_lines(root: Path) -> None:
    from subtitle_engine import balanced_lines

    text = "Seen from the front, the right ventricle forms most of the anterior surface."
    lines = balanced_lines(text, 42)
    assert " ".join(lines) == text and len(lines) == 2 and abs(len(lines[0]) - len(lines[1])) < 12, lines
    assert balanced_lines("", 42) == [] and balanced_lines("Hyperparathyroidism", 10)


def test_picture_sheets(root: Path) -> None:
    """All previews in a few pictures that can be read on a phone; old sheets do not stay behind."""
    from PIL import Image

    p = new_project(root, "sheets", "motion_graphic", [{"title": f"Scene {i}", "labels": ["A"]} for i in range(1, 8)])
    (p / "storyboard_sheet_9.jpg").write_bytes(b"old")
    out = cli("storyboard_build.py", p)
    assert "storyboard_sheet_1.jpg" in out and "storyboard_sheet_2.jpg" in out, out[-800:]
    assert not (p / "storyboard_sheet_9.jpg").exists()
    with Image.open(p / "storyboard_sheet_1.jpg") as im:
        assert im.width == 1520 and im.height > 1200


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


def live_bad_scene_does_not_stop_the_others(root: Path) -> None:
    """One wrong scene stopped the whole batch, and every scene was drawn again one by one."""
    p = new_project(root, "mixed", "3d_anatomy", [{"anatomy_preset": "cell"}, {"anatomy_preset": "heart", "callouts": [{"text": "x", "anchor": "tibia"}]}, {"anatomy_preset": "vessel"}])
    out = cli("render_orchestrator.py", p, "--preview", rc=1)
    assert out.count("3d_viewport_still") == 2 and "1 scene(s) failed: S02" in out, out[-1500:]


def live_section_that_removes_nothing_is_refused(root: Path) -> None:
    """A section plane in front of the model left it whole without any notice."""
    p = new_project(root, "miss", "3d_anatomy", [{"anatomy_model": "heart", "cutaway": {"enabled": True, "axis": "z", "end": end}} for end in (0.9, 0.0, -0.9)])
    out = cli("render_orchestrator.py", p, "--preview", rc=1)
    assert "cut away nothing" in out and "cut away everything" in out and out.count("3d_viewport_still") == 1, out[-1500:]


def live_pointer_moves_with_its_label(root: Path) -> None:
    """During the cut, the pointer of a label that is lost at the end stayed behind and ended on another label."""
    from PIL import Image

    p = new_project(root, "drift", "3d_anatomy", [{"anatomy_model": "heart", "duration_sec": 2, "motion": "static", "cutaway": {"enabled": True},
                    "callouts": ["Mitral valve", "Tricuspid valve", "Interventricular septum"]}], "--aspect", "9:16", "--resolution", "720p")
    approve(p)
    cli("render_orchestrator.py", p)
    ffmpeg("-ss", "0.3", "-i", str(p / load_json(p / "storyboard.json")["scenes"][0]["chunk_path"]), "-frames:v", "1", str(root / "drift.png"))
    im = Image.open(root / "drift.png").convert("RGB")
    # The tricuspid label is in the lower row. Its pointer must pass the upper row in the margin, not end on a label there.
    orange = [(x, y) for y in range(im.height) for x in range(im.width) if (lambda r, g, b: r > 180 and 110 < g < 190 and b < 70)(*im.getpixel((x, y)))]
    box_top = min(y for x, y in orange if x == 45 and im.getpixel((45, y + 12))[0] > 180)
    passing = [x for x, y in orange if box_top - 62 <= y < box_top]
    assert passing and max(passing) < 60, (box_top, sorted(set(passing)))


def live_label_without_pointer_is_reported(root: Path) -> None:
    """The usual section takes the pulmonary valve away; its label stayed without any notice."""
    p = new_project(root, "lost", "3d_anatomy", [{"anatomy_model": "heart", "cutaway": {"enabled": True}, "callouts": ["Pulmonary valve", "Left ventricle"]}])
    assert "no pointer for Pulmonary valve" in cli("render_orchestrator.py", p, "--preview")
    assert load_json(p / "storyboard.json")["scenes"][0]["unpointed_labels"] == ["Pulmonary valve"]
    assert "no pointer for Pulmonary valve" in cli("storyboard_build.py", p)


def live_stopped_batch_keeps_finished_scenes(root: Path) -> None:
    """All scenes of a stopped 3D render were lost, because results were saved only at the end."""
    p = new_project(root, "halt", "3d_anatomy", [{"anatomy_preset": "cell", "duration_sec": 3} for _ in range(4)])
    approve(p)
    proc = subprocess.Popen([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(p)], stdout=subprocess.PIPE, text=True)
    assert proc.stdout is not None
    assert any(" ready (1 of 4" in line for line in proc.stdout)
    proc.kill()
    proc.wait()
    scenes = load_json(p / "storyboard.json")["scenes"]
    ready = [s["scene_id"] for s in scenes if s["render_status"] == "rendered"]
    assert ready and len(ready) < 4, [s["render_status"] for s in scenes]
    for s in scenes:  # a half file never has the final name
        chunk = p / f"build/chunks/{s['scene_id']}.mp4"
        assert abs((probe_media_duration(chunk) or 0) - 3) < 0.1 if chunk.exists() else s["scene_id"] not in ready


def live_heart_beats(root: Path) -> None:
    from PIL import Image, ImageChops
    p = new_project(root, "beat", "3d_anatomy", [{"anatomy_preset": "heart", "motion": "pulse", "heart_rate_bpm": 60}])
    approve(p)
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
    approve(p)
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


def live_long_chart_words(root: Path) -> None:
    """Long names ran out of the picture or over each other. They now get room, or the render stops."""
    series = [{"name": n, "points": [[0, 1], [1, i]]} for i, n in enumerate(("Intravenous bolus with loading dose", "Oral modified-release preparation", "Transdermal system", "Subcutaneous depot"))]
    wide = {**copy.deepcopy(CHART), "series": series, "markers": [{"x": 1, "y": 3, "label": "Peak at the very end of the curve"}]}
    links = {"type": "pathway", "steps": [{"text": "Angiotensinogen"}, {"text": "Angiotensin I", "link": "Renin"}, {"text": "Angiotensin II", "link": "Angiotensin-converting enzyme"}]}
    big = {**copy.deepcopy(CHART), "series": [{"name": "A", "points": [[0, 150000000000], [1, 90000000000]]}], "markers": []}
    no_room = {**copy.deepcopy(CHART), "y": {"label": "An axis label that is far too long to fit on one line of the picture " * 4, "unit": "mg/L"}}
    p = new_project(root, "words", "motion_graphic", [{"graphic": g, "duration_sec": 2} for g in (wide, links, big, no_room)])
    out = cli("render_orchestrator.py", p, "--preview", rc=1)
    assert out.count("remotion_still") == 3 and "S04" in out and "does not fit" in out, out[-1500:]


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
