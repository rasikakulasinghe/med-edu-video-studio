#!/usr/bin/env python3
"""Storyboard validation: everything that must be right before a scene is previewed, approved, rendered or delivered."""

from __future__ import annotations

import difflib
import functools
import math
import re
from pathlib import Path
from typing import Any

from anatomy_library import closest, is_reviewed, load_model, lookup, model_names, plain
from common import (
    SKILL_ROOT,
    STATUS_FIELDS,
    VOICE_MODES,
    callout_text,
    is_valid_scene_id,
    load_brand_kit,
    load_json,
    mesh_companion_refs,
    narration_text,
    probe_media_duration,
)
from overlay import build_frame, uncovered_chars

ORGAN_PRESETS = ("heart", "vessel", "biliary", "brain", "kidney", "lung", "synapse", "cell")
RETIRED_PRESETS = {
    "nephron": "the old 'nephron' preset showed a whole kidney. Use 'kidney' for the organ, or a mesh / custom scene script for a nephron.",
    "neuron": "the old 'neuron' preset showed a synapse. Use 'synapse', or a mesh / custom scene script for a whole neuron.",
}
ENGINES_3D = ("open_mesh_threejs", "procedural_threejs", "blender_bpy")
CAMERA_VIEWS = ("anterior", "posterior", "left_lateral", "right_lateral", "superior", "inferior", "oblique")
MESH_EXTS = {".glb", ".gltf", ".obj"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mpg", ".mpeg"}
MOTIONS = ("orbit", "static", "pulse", "turntable", "gentle_zoom")
MODEL_UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "um": 0.001, "µm": 0.001, "nm": 1e-6}
GRAPHIC_TYPES = ("line_chart", "loop_chart", "bar_chart", "pathway", "algorithm", "table")
SCALE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(nm|µm|μm|um|mm|cm|m)\s*$")
TEXT_FIELDS = ("title", "chapter", "narration", "subtitle_text", "on_screen_text", "visual_directive", "citation_tag", "clinical_teaching_point")
# Pictures that must not drift or be cropped unless the author asks for it.
STILL_SPECIALTIES = {"radiology", "pathology"}


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def scene_asset(scene: dict[str, Any], project_dir: Path) -> Path | None:
    raw = scene.get("asset_path")
    if not raw:
        return None
    p = Path(str(raw))
    return p if p.is_absolute() else project_dir / p


def custom_script(scene: dict[str, Any], project_dir: Path, ext: str) -> Path | None:
    raw = scene.get("custom_scene_script")
    if raw:
        p = project_dir / str(raw)
        return p if p.suffix.lower() in ({".mjs", ".js"} if ext == "mjs" else {".py"}) else None
    p = project_dir / "scenes" / f"{scene.get('scene_id')}.{ext}"
    return p if p.is_file() else None


def scene_engines(scene: dict[str, Any], project: dict[str, Any]) -> list[str]:
    if scene.get("engine_override"):
        return [scene["engine_override"]]
    return list(project["video"].get("engines_3d") or [])


@functools.lru_cache(maxsize=1)
def _known_fields() -> frozenset[str]:
    schema = load_json(SKILL_ROOT / "templates" / "project_schema.json")
    return frozenset(schema["properties"]["scenes"]["items"]["properties"]) | STATUS_FIELDS


def _merged(notes: list[str]) -> list[str]:
    """Say the same thing about several scenes once."""
    scenes: dict[str, list[str]] = {}
    for note in notes:
        head, sep, rest = note.partition(": ")
        if sep and head.startswith("Scene "):
            scenes.setdefault(rest, []).append(head[6:])
        else:
            scenes.setdefault(note, [])
    return [f"Scene{'s' if len(ids) > 1 else ''} {', '.join(ids)}: {text}" if ids else text for text, ids in scenes.items()]


def library_notes(scene: dict[str, Any]) -> tuple[str, ...]:
    """What the picture must say about a library model: the credit that its licence asks for, and a missing review."""
    library = load_model(scene.get("anatomy_model"))
    if library is None:
        return ()
    return (library["credit"],) if is_reviewed(library) else (library["credit"], "Model not yet reviewed by a clinician")


def frame_notes(scene: dict[str, Any], project: dict[str, Any], project_dir: Path) -> tuple[bool, tuple[str, ...]]:
    """(schematic model, notes about the model) for the footer of a scene."""
    if project["video"]["mode"] != "3d_anatomy" or scene_asset(scene, project_dir) is not None or custom_script(scene, project_dir, "mjs") is not None:
        return False, ()
    notes = library_notes(scene)
    return bool(scene.get("anatomy_preset")) and not notes, notes


def _check_points(points: Any) -> bool:
    return isinstance(points, list) and len(points) >= 2 and all(
        isinstance(p, (list, tuple)) and len(p) == 2 and _num(p[0]) is not None and _num(p[1]) is not None for p in points
    )


def _outside(axis: dict[str, Any], values: list[float], name: str) -> list[str]:
    """A value beyond a fixed axis range would be drawn outside the chart, or not at all."""
    lo, hi = _num(axis.get("min")), _num(axis.get("max"))
    bad = [v for v in values if (lo is not None and v < lo) or (hi is not None and v > hi)]
    return [f"graphic.{name} runs from {axis.get('min', 'auto')} to {axis.get('max', 'auto')}, but the data has {bad[0]:g}; widen the range or leave min and max out."] if bad else []


def check_graphic(graphic: Any) -> list[str]:
    """Errors in a scene.graphic object (the data a motion graphic draws)."""
    if not isinstance(graphic, dict):
        return ["graphic must be an object with a 'type'."]
    kind = graphic.get("type")
    if kind not in GRAPHIC_TYPES:
        return [f"graphic.type '{kind}' is not supported; use one of {', '.join(GRAPHIC_TYPES)}."]
    errs: list[str] = []
    if kind in {"line_chart", "loop_chart"}:
        for ax in ("x", "y"):
            axis = graphic.get(ax)
            if not isinstance(axis, dict) or not axis.get("label"):
                errs.append(f"graphic.{ax} needs a label.")
                continue
            if "unit" not in axis:
                errs.append(f"graphic.{ax} needs a unit (use \"\" only for a quantity without one).")
            lo, hi = axis.get("min"), axis.get("max")
            if (lo is not None and _num(lo) is None) or (hi is not None and _num(hi) is None):
                errs.append(f"graphic.{ax} min and max must be numbers.")
            elif lo is not None and hi is not None and lo >= hi:
                errs.append(f"graphic.{ax} min must be below max.")
        series = graphic.get("series")
        if not isinstance(series, list) or not series:
            errs.append("graphic.series needs at least one entry.")
        for s in series if isinstance(series, list) else []:
            if not isinstance(s, dict) or not s.get("name") or not _check_points(s.get("points")):
                errs.append("each graphic.series entry needs a name and points as [[x, y], ...].")
        for m in graphic.get("markers") or []:
            if not isinstance(m, dict) or _num(m.get("x")) is None or _num(m.get("y")) is None or not m.get("label"):
                errs.append("each graphic.markers entry needs x, y and label.")
        if not errs:
            points = [p for s in series for p in s["points"]] + [[m["x"], m["y"]] for m in graphic.get("markers") or []]
            for i, ax in enumerate(("x", "y")):
                errs += _outside(graphic[ax], [p[i] for p in points], ax)
    elif kind == "bar_chart":
        axis = graphic.get("y")
        if not isinstance(axis, dict) or not axis.get("label") or "unit" not in axis:
            errs.append("graphic.y needs a label and a unit.")
        bars = graphic.get("bars")
        if not isinstance(bars, list) or not bars:
            errs.append("graphic.bars needs at least one bar.")
        for b in bars if isinstance(bars, list) else []:
            if not isinstance(b, dict) or not b.get("label") or _num(b.get("value")) is None:
                errs.append("each graphic.bars entry needs a label and a numeric value.")
            elif b.get("error") is not None and not graphic.get("error_label"):
                errs.append("error bars need graphic.error_label (SD, SE or 95% CI).")
            elif b.get("error") is not None and (_num(b["error"]) is None or b["error"] < 0):
                errs.append("the error of a bar must be a number, 0 or more.")
        if not errs:
            if (_num(axis.get("min")) or 0) > 0 or (_num(axis.get("max")) or 0) < 0:
                errs.append("bars are compared by their length, so the axis of a bar_chart must include 0; leave out graphic.y min and max.")
            errs += _outside(axis, [b["value"] + k * (b.get("error") or 0) for b in bars for k in (-1, 1)], "y")
    elif kind == "pathway":
        steps = graphic.get("steps")
        if not isinstance(steps, list) or not 2 <= len(steps) <= 8 or not all(isinstance(s, dict) and s.get("text") for s in steps):
            errs.append("graphic.steps needs 2 to 8 entries, each with text.")
        elif any(s.get("effect") not in (None, "increase", "decrease") for s in steps):
            errs.append("graphic.steps effect must be 'increase' or 'decrease'.")
    elif kind == "algorithm":
        nodes, edges = graphic.get("nodes"), graphic.get("edges")
        if not isinstance(nodes, list) or not 2 <= len(nodes) <= 12 or not all(isinstance(n, dict) and n.get("id") and n.get("text") for n in nodes):
            errs.append("graphic.nodes needs 2 to 12 entries, each with id and text.")
        elif not isinstance(edges, list) or not edges:
            errs.append("graphic.edges needs at least one entry.")
        else:
            ids = [n["id"] for n in nodes]
            if len(set(ids)) != len(ids):
                errs.append("graphic.nodes ids must be unique.")
            bad = [e for e in edges if not isinstance(e, dict) or e.get("from") not in ids or e.get("to") not in ids]
            if any(len(str(e.get("label") or "")) > 40 for e in edges if isinstance(e, dict)):
                errs.append("an edge label may have at most 40 characters; put the rest in the box.")
            if bad:
                errs.append("graphic.edges must join ids that exist in graphic.nodes.")
            else:
                for n in nodes:
                    outs = [e for e in edges if e["from"] == n["id"]]
                    if n.get("kind") == "decision" and (len(outs) < 2 or any(not e.get("label") for e in outs)):
                        errs.append(f"decision node '{n['id']}' needs at least two outgoing edges, each with a label (Yes / No).")
    elif kind == "table":
        cols, rows = graphic.get("columns"), graphic.get("rows")
        if not isinstance(cols, list) or not 2 <= len(cols) <= 5:
            errs.append("graphic.columns needs 2 to 5 entries.")
        elif not isinstance(rows, list) or not 1 <= len(rows) <= 8 or any(not isinstance(r, list) or len(r) != len(cols) for r in rows):
            errs.append("graphic.rows needs 1 to 8 rows, each with one cell per column.")
    return errs


def _graphic_strings(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for k, v in node.items() if k not in {"type", "id", "from", "to", "kind", "effect"} for s in _graphic_strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _graphic_strings(v)]
    return []


def _check_library(sc: dict[str, Any], library: dict[str, Any], errors: list[str], warnings: list[str]) -> None:
    """Names are checked against the model's own list, so a wrong label is found before anything is drawn."""
    names = lookup(library)
    parts = {s["name"]: s.get("part_of") for s in library["structures"]}
    hidden = {names.get(plain(n)) for n in (sc.get("hide_structures") or []) if isinstance(sc.get("hide_structures"), list)}

    def is_hidden(target: str) -> bool:
        def gone(name: str | None) -> bool:
            return name is not None and (name in hidden or gone(parts.get(name)))

        return all(any(gone(n) for n in (t, target)) for t in target.split(" / "))

    def missing(name: str) -> str:
        near = closest(library, name)
        return f"the {library['id']} model has no '{name}'" + (f"; similar: {', '.join(near)}." if near else ".")

    for c in sc.get("callouts") or []:
        anchor = c.get("anchor") if isinstance(c, dict) else None
        text = callout_text(c)
        named = [plain(anchor)] if isinstance(anchor, str) and anchor else [] if anchor else [plain(t) for t in (text, re.sub(r"\(.*?\)", "", text), text.split(":")[0])]
        target = next((names[n] for n in named if n in names), None)
        if target and is_hidden(target):
            errors.append(f"label '{text}' names a structure that hide_structures removes.")
        elif isinstance(anchor, str) and anchor and plain(anchor) not in names:
            errors.append(missing(anchor))
        elif not anchor and target is None:
            warnings.append(f"label '{text}' gets no pointer: {missing(text)}")
    for key in ("hide_structures", "see_through_structures"):
        wanted = sc.get(key) or []
        if not isinstance(wanted, list):
            errors.append(f"{key} must be a list of names.")
            continue
        errors += [f"{key}: {missing(str(n))}" for n in wanted if plain(n) not in names or plain(n) in map(plain, library["landmarks"])]
    cut = sc.get("cutaway") if isinstance(sc.get("cutaway"), dict) else {}
    for n in cut.get("target_meshes") or [] if isinstance(cut.get("target_meshes") or [], list) else []:
        # The engine also takes a part of a name, so "ventricle" cuts both ventricles.
        if not any(plain(n) in plain(s) for s in parts):
            errors.append(f"cutaway.target_meshes: {missing(str(n))} Use the structure's own name.")
    if (sc.get("model_units") or "mm") != "mm":
        errors.append("library models are in mm; leave model_units out.")
    if not is_reviewed(library):
        warnings.append(f"the {library['id']} model is not yet signed off by a clinician; the video says so on screen.")


def _check_3d(sc: dict[str, Any], project: dict[str, Any], project_dir: Path, errors: list[str], warnings: list[str]) -> None:
    engines = scene_engines(sc, project)
    unknown = [e for e in engines if e not in ENGINES_3D]
    if unknown:
        errors.append(f"unknown 3D engine {unknown}; use one of {', '.join(ENGINES_3D)}.")
        return
    asset = scene_asset(sc, project_dir)
    has_mesh = False
    if asset is not None:
        ext = asset.suffix.lower()
        if not asset.is_file():
            errors.append(f"the 3D model {sc['asset_path']} does not exist. Nothing is drawn in its place.")
        elif ext not in MESH_EXTS:
            hint = " Register it with asset_fetch.py --source register --kind meshes, which converts STL to OBJ." if ext == ".stl" else ""
            errors.append(f"'{ext}' models are not supported; use GLB, glTF or OBJ.{hint}")
        else:
            has_mesh = True
            missing = [r for r in mesh_companion_refs(asset) if not (asset.parent / r).is_file()]
            needed = [r for r in missing if Path(r).suffix.lower() == ".bin"]
            if needed:
                errors.append(f"the model needs {', '.join(needed)}, which is missing beside it.")
            elif missing:
                warnings.append(f"the model's material files are missing ({', '.join(missing[:4])}); it will be drawn in plain colours.")
    three = any(e != "blender_bpy" for e in engines) or not engines
    script_js, script_py = custom_script(sc, project_dir, "mjs"), custom_script(sc, project_dir, "py")
    raw_script = sc.get("custom_scene_script")
    if raw_script and not (project_dir / str(raw_script)).is_file():
        errors.append(f"custom_scene_script {raw_script} does not exist.")
    has_script = bool((three and script_js) or ("blender_bpy" in engines and script_py))
    preset = sc.get("anatomy_preset")
    model = sc.get("anatomy_model")
    library = load_model(model)
    if model and library is None:
        errors.append(f"the library has no '{model}' model; choose from {', '.join(model_names())}, or use anatomy_preset or asset_path.")
    elif model and (asset is not None or preset or has_script or raw_script):
        errors.append("name one model only: anatomy_model, anatomy_preset, asset_path or a scene script.")
    elif model and not three:
        errors.append("library models are drawn by Three.js; use open_mesh_threejs.")
    if preset in RETIRED_PRESETS:
        errors.append(RETIRED_PRESETS[preset])
    elif preset and preset not in ORGAN_PRESETS:
        errors.append(f"there is no built-in '{preset}' model; choose from {', '.join(ORGAN_PRESETS)}, or supply a mesh.")
    if asset is None and not has_script and not raw_script:
        if not three:
            errors.append("Blender has no built-in organs: give asset_path (a model) or scenes/<ID>.py.")
        elif not preset and not model:
            errors.append(
                f"no model is named. Set anatomy_model ({', '.join(model_names())}), anatomy_preset ({', '.join(ORGAN_PRESETS)}) "
                "or asset_path; the organ is never guessed from the text."
            )
    uses_preset = not has_mesh and not has_script and asset is None and not model
    if library is not None:
        _check_library(sc, library, errors, warnings)

    motion = str(sc.get("motion") or "orbit")
    if motion == "pulse" and not (uses_preset and preset in {"heart", "vessel"}):
        errors.append("motion 'pulse' only exists for the built-in heart and vessel; other models would swell unphysiologically.")
    bpm = sc.get("heart_rate_bpm")
    if bpm is not None and not 20 <= (_num(bpm) or 0) <= 250:
        errors.append("heart_rate_bpm must be between 20 and 250.")

    cam = sc.get("camera") or {}
    if not isinstance(cam, dict):
        errors.append("camera must be an object.")
        cam = {}
    if cam.get("view") and cam["view"] not in CAMERA_VIEWS:
        errors.append(f"camera.view '{cam['view']}' is unknown; use one of {', '.join(CAMERA_VIEWS)}.")
    for key in ("distance", "elevation", "elevation_deg", "orbit_deg"):
        if cam.get(key) is not None and _num(cam[key]) is None:
            errors.append(f"camera.{key} must be a number.")
    if _num(cam.get("distance")) is not None and cam["distance"] <= 0:
        errors.append("camera.distance must be above 0.")
    for name, value in (("camera.target", cam.get("target")), ("model_rotation", sc.get("model_rotation"))):
        if value is not None and not (isinstance(value, list) and len(value) == 3 and all(_num(v) is not None for v in value)):
            errors.append(f"{name} must be three numbers [x, y, z].")

    cut = sc.get("cutaway") or {}
    if not isinstance(cut, dict):
        errors.append('cutaway must be an object such as { "enabled": true }.')
        cut = {}
    if cut.get("target_meshes") is not None and not isinstance(cut["target_meshes"], list):
        errors.append("cutaway.target_meshes must be a list of names.")
    if cut.get("enabled"):
        if cut.get("axis", "x") not in ("x", "y", "z"):
            errors.append("cutaway.axis must be x, y or z.")
        for key in ("start", "end"):
            if cut.get(key) is not None and _num(cut[key]) is None:
                errors.append(f"cutaway.{key} must be a number.")

    bar = sc.get("scale_bar")
    if bar:
        match = SCALE_RE.match(str(bar))
        if match and uses_preset:
            errors.append("the built-in models have no real size, so a measured scale_bar would be false. Remove it.")
        elif match and library is None and sc.get("model_units") not in MODEL_UNITS:
            errors.append(f"scale_bar '{bar}' needs model_units (mm, cm, m, um or nm) so that its length can be measured from the model.")
        elif match and "blender_bpy" in engines and sc.get("engine_override") == "blender_bpy":
            errors.append("measured scale bars are drawn by the Three.js engine only; use open_mesh_threejs or remove scale_bar.")
        elif not match and re.search(r"\d", str(bar)):
            errors.append(f"scale_bar '{bar}' is not a length such as '10 mm'.")


def _check_still(sc: dict[str, Any], project: dict[str, Any], project_dir: Path, errors: list[str], warnings: list[str]) -> None:
    asset = scene_asset(sc, project_dir)
    if asset is None or not asset.is_file():
        errors.append(f"the image {sc.get('asset_path') or '(none given)'} does not exist. Add it with asset_fetch.py.")
        return
    if asset.suffix.lower() not in IMAGE_EXTS:
        errors.append(f"'{asset.suffix}' is not a supported image.")
        return
    try:
        from PIL import Image

        with Image.open(asset) as im:
            iw, ih = im.size
            im.verify()
    except Exception as exc:
        errors.append(f"the image {sc['asset_path']} cannot be read ({exc.__class__.__name__}).")
        return
    w, h = int(project["video"]["width"]), int(project["video"]["height"])
    grow = min(w / iw, h / ih)
    if grow > 1.6:
        warnings.append(f"the image is only {iw}x{ih} and will be enlarged about {grow:.1f} times; fine detail will look soft.")


def _check_broll(sc: dict[str, Any], project_dir: Path, errors: list[str], warnings: list[str]) -> None:
    asset = scene_asset(sc, project_dir)
    if asset is None or not asset.is_file():
        errors.append(f"the clip {sc.get('asset_path') or '(none given)'} does not exist. Add it with asset_fetch.py.")
        return
    if asset.suffix.lower() not in VIDEO_EXTS:
        errors.append(f"'{asset.suffix}' is not a supported video clip.")
        return
    length = probe_media_duration(asset)
    want = _num(sc.get("duration_sec")) or 0
    if length is None or length <= 0:
        errors.append(f"the clip {sc['asset_path']} cannot be read.")
    elif length < want - 0.05:
        how = "it will repeat from the start (loop_clip)" if sc.get("loop_clip") else "its last frame will be held; shorten the scene, or set loop_clip to repeat it"
        warnings.append(f"the clip lasts {length:.1f} s but the scene lasts {want:g} s; {how}.")


def validate_storyboard(
    project: dict[str, Any], scenes: Any, project_dir: Path, need_media: bool = True
) -> tuple[list[str], list[str]]:
    """Return (errors, warnings), each naming its scene. Errors stop previews, approval, rendering and delivery."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(scenes, list) or not scenes:
        return ["storyboard.json contains no scenes."], []
    mode = project["video"]["mode"]
    try:
        brand = load_brand_kit(project_dir)
    except (FileNotFoundError, ValueError):
        brand = load_brand_kit(project_dir, "clinical-dark-studio")
    seen: set[str] = set()
    for idx, sc in enumerate(scenes, 1):
        if not isinstance(sc, dict):
            errors.append(f"Scene {idx} is not an object.")
            continue
        sid = str(sc.get("scene_id") or "")
        label = f"Scene {sid or idx}"
        e: list[str] = []
        w: list[str] = []
        if not is_valid_scene_id(sid):
            e.append(f"scene_id '{sid}' must be S and two or three digits (S01).")
        elif sid in seen:
            e.append("this scene_id is used twice; each scene needs its own.")
        seen.add(sid)
        wrong = [k for k in TEXT_FIELDS if sc.get(k) is not None and not isinstance(sc[k], str)]
        if wrong:
            errors.append(f"{label}: {', '.join(wrong)} must be text in quotes.")
            continue
        for key in sorted(set(sc) - _known_fields()):
            near = difflib.get_close_matches(key, _known_fields(), n=1, cutoff=0.7)
            # Words or labels under a misspelt name would be missing from the clip.
            lost = near and sc[key] and not sc.get(near[0])
            (e if lost else w).append(f"'{key}' is not a known field and does nothing" + (f"; did you mean '{near[0]}'?" if near else "."))
        if not str(sc.get("title") or "").strip():
            e.append("title is missing.")
        if not str(sc.get("visual_directive") or "").strip():
            e.append("visual_directive is missing.")
        dur = _num(sc.get("duration_sec"))
        if dur is None:
            e.append(f"duration_sec must be a number of seconds (got {sc.get('duration_sec')!r}).")
        elif not 0.2 <= dur <= 3600:
            e.append(f"duration_sec must be between 0.2 and 3600 (got {dur:g}).")

        callouts = sc.get("callouts") or []
        if not isinstance(callouts, list):
            e.append("callouts must be a list.")
            callouts = []
        for c in callouts:
            if not isinstance(c, (str, dict)) or not callout_text(c):
                e.append("each callout must be text, or an object with 'text'.")
                continue
            anchor = c.get("anchor") if isinstance(c, dict) else None
            if anchor is None:
                continue
            if mode == "3d_anatomy":
                ok = isinstance(anchor, str) or (isinstance(anchor, list) and len(anchor) == 3 and all(_num(v) is not None for v in anchor))
                if not ok:
                    e.append(f"the anchor of '{callout_text(c)}' must be a structure name or [x, y, z].")
            elif mode in {"still_image", "broll_clip"}:
                ok = isinstance(anchor, list) and len(anchor) == 2 and all(_num(v) is not None and 0 <= v <= 1 for v in anchor)
                if not ok:
                    e.append(f"the anchor of '{callout_text(c)}' must be [x, y] as fractions of the picture (0 to 1).")

        if mode == "3d_anatomy" and any(isinstance(c, dict) and c.get("anchor") for c in callouts) and scene_engines(sc, project) == ["blender_bpy"]:
            w.append("Blender scenes show labels without pointer lines, so the anchors are not used. Use open_mesh_threejs if a label must point.")

        motion = sc.get("motion")
        if motion is not None and motion not in MOTIONS:
            e.append(f"motion '{motion}' is unknown; use one of {', '.join(MOTIONS)}.")
        focus = sc.get("focus")
        if focus is not None and not (isinstance(focus, list) and len(focus) == 2 and all(_num(v) is not None and 0 <= v <= 1 for v in focus)):
            e.append("focus must be [x, y] as fractions of the picture (0 to 1).")
        elif focus is not None and any(isinstance(c, dict) and c.get("anchor") for c in callouts):
            w.append("focus is not used, because labels with an anchor keep the picture still.")
        fz = sc.get("focus_zoom")
        if fz is not None and not 1 <= (_num(fz) or 0) <= 4:
            e.append("focus_zoom must be between 1 and 4.")

        if sc.get("graphic") is not None:
            if mode != "motion_graphic":
                w.append("graphic is only drawn in motion_graphic mode and is ignored here.")
            else:
                e.extend(check_graphic(sc["graphic"]))
        elif mode == "motion_graphic":
            w.append(
                "it shows a title, text and callouts only: visual_directive is a note, not an instruction to the renderer. "
                f"To draw something, add graphic ({', '.join(GRAPHIC_TYPES)})."
            )

        shown = [str(sc.get(k) or "") for k in ("title", "chapter", "on_screen_text", "citation_tag")]
        shown += [callout_text(c) for c in callouts] + _graphic_strings(sc.get("graphic"))
        boxes = uncovered_chars(" ".join(shown))
        if boxes:
            msg = f"no available font can draw {' '.join(boxes[:12])}; install a font for that script."
            (e if mode in {"still_image", "broll_clip"} else w).append(msg)

        if not e and mode != "motion_graphic" and sc.get("frame") is not False:
            # Lay the frame out without drawing it, so that a text that does not fit is found now and not after a render.
            schematic, notes = frame_notes(sc, project, project_dir)
            try:
                build_frame(sc, project, brand, None, schematic=schematic, model_notes=notes)
            except ValueError as exc:
                e.append(str(exc))
        elif mode != "motion_graphic" and sc.get("frame") is False and (sc.get("on_screen_text") or callouts):
            w.append("with \"frame\": false no text or label is drawn; on_screen_text and callouts are ignored.")

        if need_media and dur is not None:
            if mode == "3d_anatomy":
                _check_3d(sc, project, project_dir, e, w)
            elif mode == "still_image":
                _check_still(sc, project, project_dir, e, w)
            elif mode == "broll_clip":
                _check_broll(sc, project_dir, e, w)
        errors.extend(f"{label}: {m}" for m in e)
        warnings.extend(f"{label}: {m}" for m in w)
    if project["audio"]["sound_mode"] in VOICE_MODES and not any(narration_text(s) for s in scenes if isinstance(s, dict)):
        warnings.append("No scene has narration, although the project is set to have a voice.")
    return errors, _merged(warnings)
