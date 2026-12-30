#!/usr/bin/env python3
"""Blender (bpy) renderer for a 3D file or a custom Blender scene.

Called by scripts/render_orchestrator.py, which adds the title, labels and source around the picture:
  blender -b --python-exit-code 1 -P render_anatomy.py -- --project <dir> --scene S01 --frames-dir <dir> --width W --height H [--still]

Writes f_00001.png, f_00002.png ... (one picture with --still). Works with Blender 3.x, 4.x and 5.x.
Storyboard axes are the same as in the Three.js engine: +x patient's left, +y superior, +z anterior. Blender itself uses
+z up and -y forward, which is also how it imports glTF and OBJ files.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import platform
import re
import sys
from pathlib import Path

FOV_DEG = 32.0
VIEWS = {
    "anterior": (0.0, 0.0), "posterior": (180.0, 0.0), "left_lateral": (90.0, 0.0), "right_lateral": (-90.0, 0.0),
    "superior": (180.0, 90.0), "inferior": (0.0, -90.0), "oblique": (-30.0, 20.0),
}


def parse_blender_args() -> dict[str, str | bool]:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parsed: dict[str, str | bool] = {"still": False}
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--still":
            parsed["still"] = True
            i += 1
        elif tok.startswith("--") and i + 1 < len(argv):
            parsed[tok[2:]] = argv[i + 1]
            i += 2
        else:
            i += 1
    return parsed


def hex_to_linear_rgba(hex_color: str, fallback: tuple[float, float, float, float] = (0.015, 0.022, 0.038, 1.0)) -> tuple[float, float, float, float]:
    c = (hex_color or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return fallback
    try:
        r, g, b = int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0
    except ValueError:
        return fallback
    def _lin(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return (_lin(r), _lin(g), _lin(b), 1.0)


def to_blender(v):
    """Storyboard axes to Blender axes."""
    from mathutils import Vector  # type: ignore

    return Vector((float(v[0]), -float(v[2]), float(v[1])))


def view_direction(yaw_deg: float, el_deg: float):
    """Unit vectors towards the camera and up, in Blender axes."""
    y, e = math.radians(yaw_deg), math.radians(el_deg)
    toward = (math.sin(y) * math.cos(e), math.sin(e), math.cos(y) * math.cos(e))
    up = (-math.sin(y) * math.sin(e), math.cos(e), -math.cos(y) * math.sin(e))
    return to_blender(toward), to_blender(up)


def import_model(bpy, path: Path) -> list:
    """Import a 3D file and return its mesh objects."""
    before = set(bpy.data.objects)
    ext = path.suffix.lower()
    if ext in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=str(path))
        else:
            bpy.ops.import_scene.obj(filepath=str(path))
    else:
        raise ValueError(f"Blender scenes need a .glb, .gltf or .obj file, not {path.name}")
    meshes = [o for o in bpy.data.objects if o not in before and o.type == "MESH" and len(o.data.vertices)]
    if not meshes:
        raise ValueError(f"{path.name} loaded but has no surfaces in it")
    return meshes


def place_model(bpy, meshes: list, sc: dict) -> None:
    """Rotate, centre and scale the model exactly as the Three.js engine does (longest diagonal = 2)."""
    from mathutils import Matrix  # type: ignore

    rot = [math.radians(float(a)) for a in (sc.get("model_rotation") or [0, 0, 0])]
    axes = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    turn = Matrix.Rotation(rot[0], 3, "X") @ Matrix.Rotation(rot[1], 3, "Y") @ Matrix.Rotation(rot[2], 3, "Z")
    turn = (axes @ turn @ axes.transposed()).to_4x4()
    roots = {o for o in meshes}
    for o in list(roots):
        roots.discard(o)
        while o.parent is not None:
            o = o.parent
        roots.add(o)
    for o in roots:
        o.matrix_world = turn @ o.matrix_world
    bpy.context.view_layer.update()
    lo, hi = bounds(meshes)
    size = (hi - lo).length
    if not (size > 0 and math.isfinite(size)):
        raise ValueError("The 3D file has no measurable size")
    factor = sc.get("scale_factor")
    scale = float(factor) if isinstance(factor, (int, float)) and factor > 0 else (1.0 if sc.get("preserve_scale") else 2.0 / size)
    fit = Matrix.Scale(scale, 4) @ Matrix.Translation(-(lo + hi) / 2)
    for o in roots:
        o.matrix_world = fit @ o.matrix_world
    bpy.context.view_layer.update()


def corner_points(meshes: list, limit: int = 6000) -> list:
    total = sum(len(o.data.vertices) for o in meshes)
    step = max(1, total // limit)
    return [o.matrix_world @ o.data.vertices[i].co for o in meshes for i in range(0, len(o.data.vertices), min(step, max(1, len(o.data.vertices) // 12)))]


def bounds(meshes: list):
    from mathutils import Vector  # type: ignore

    pts = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices]
    return Vector([min(p[i] for p in pts) for i in range(3)]), Vector([max(p[i] for p in pts) for i in range(3)])


def add_default_material(bpy, meshes: list) -> None:
    plain = None
    for o in meshes:
        if any(slot.material for slot in o.material_slots):
            continue
        if plain is None:
            plain = bpy.data.materials.new("Tissue")
            plain.use_nodes = True
            bsdf = plain.node_tree.nodes.get("Principled BSDF")
            bsdf.inputs["Base Color"].default_value = (0.69, 0.55, 0.45, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.5
        o.data.materials.clear()
        o.data.materials.append(plain)


def _norm(name: str) -> str:
    return re.sub(r"[\W_]+", " ", str(name).lower()).strip()


def section_material(bpy, source, normal, constants: list):
    """A copy of the material that is invisible beyond a plane and paints the inner side in one flat colour."""
    mat = source.copy()
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    elif hasattr(mat, "blend_method"):
        mat.blend_method = "CLIP"
    tree = mat.node_tree
    out = next((n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if out is None or not out.inputs["Surface"].links:
        return mat
    surface = out.inputs["Surface"].links[0].from_socket
    geo = tree.nodes.new("ShaderNodeNewGeometry")
    dot = tree.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = normal
    tree.links.new(geo.outputs["Position"], dot.inputs[0])
    beyond = tree.nodes.new("ShaderNodeMath")
    beyond.operation = "GREATER_THAN"
    tree.links.new(dot.outputs["Value"], beyond.inputs[0])
    constants.append(beyond.inputs[1])
    bsdf = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    base = bsdf.inputs["Base Color"].default_value if bsdf else (0.6, 0.4, 0.35, 1.0)
    cap = tree.nodes.new("ShaderNodeEmission")
    cap.inputs["Color"].default_value = tuple(c + (1.0 - c) * 0.28 for c in base[:3]) + (1.0,)
    inside = tree.nodes.new("ShaderNodeMixShader")
    tree.links.new(geo.outputs["Backfacing"], inside.inputs[0])
    tree.links.new(surface, inside.inputs[1])
    tree.links.new(cap.outputs[0], inside.inputs[2])
    clear = tree.nodes.new("ShaderNodeBsdfTransparent")
    result = tree.nodes.new("ShaderNodeMixShader")
    tree.links.new(beyond.outputs[0], result.inputs[0])
    tree.links.new(inside.outputs[0], result.inputs[1])
    tree.links.new(clear.outputs[0], result.inputs[2])
    tree.links.new(result.outputs[0], out.inputs["Surface"])
    return mat


def set_up_cutaway(bpy, meshes: list, cutaway: dict, yaw: float, el: float):
    """Return (shader inputs to move, start, end), or None without a cutaway."""
    if not cutaway.get("enabled"):
        return None
    axis = str(cutaway.get("axis") or "x").lower()
    if axis not in {"x", "y", "z"}:
        raise ValueError('cutaway.axis must be "x", "y" or "z"')
    i = "xyz".index(axis)
    unit = to_blender([1.0 if k == i else 0.0 for k in range(3)])
    facing = view_direction(yaw, el)[0].dot(unit)
    sign = -1.0 if facing < -0.2 else 1.0  # take away the part nearer the camera
    normal = unit * sign
    targets = [_norm(t) for t in cutaway.get("target_meshes") or [] if _norm(t)]
    missing = set(targets)
    chosen = []
    for o in meshes:
        names, p = [_norm(o.data.name)], o
        while p is not None:
            names.append(_norm(p.name))
            p = p.parent
        found = {t for t in targets if any(t in n for n in names)}
        missing -= found
        if found or not targets:
            chosen.append(o)
    if missing:
        raise ValueError(f"cutaway.target_meshes not found: {', '.join(sorted(missing))}. The model has: {', '.join(o.name for o in meshes[:40])}")
    constants: list = []
    made: dict = {}
    for o in chosen:
        o.data = o.data.copy()
        for k, m in enumerate(o.data.materials):
            if m is not None:
                if m.name not in made:
                    made[m.name] = section_material(bpy, m, normal, constants)
                o.data.materials[k] = made[m.name]
    edge = max((o.matrix_world @ v.co).dot(normal) for o in chosen for v in o.data.vertices) + 0.02
    end = sign * float(cutaway.get("end") or 0.0)
    start = min(edge, float(cutaway["start"])) if sign > 0 and isinstance(cutaway.get("start"), (int, float)) else edge
    return constants, start, end


def select_render_engine(bpy: object, bscene: object, still_only: bool) -> None:
    """Safely select Blender 3.x/4.x/5.x render engine with headless Linux Cycles fallback."""
    available = {item.identifier for item in bscene.render.bl_rna.properties["engine"].enum_items}  # type: ignore[attr-defined]
    is_headless_linux = platform.system().lower() == "linux" and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    )

    if not is_headless_linux:
        for eevee_id in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            if eevee_id in available:
                bscene.render.engine = eevee_id  # type: ignore[attr-defined]
                return

    bscene.render.engine = "CYCLES" if "CYCLES" in available else next(iter(available))  # type: ignore[attr-defined]
    if bscene.render.engine == "CYCLES":  # type: ignore[attr-defined]
        bscene.cycles.device = "CPU"  # type: ignore[attr-defined]
        bscene.cycles.samples = 32 if still_only else 24  # type: ignore[attr-defined]
        if hasattr(bscene.cycles, "use_denoising"):  # type: ignore[attr-defined]
            bscene.cycles.use_denoising = True  # type: ignore[attr-defined]


def set_up_world(bpy, bscene, background: str) -> None:
    """The camera sees the exact brand background; the model is lit by neutral light, so tissue colours stay true."""
    world = bpy.data.worlds.new("Studio")
    bscene.world = world
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    seen, light = tree.nodes.new("ShaderNodeBackground"), tree.nodes.new("ShaderNodeBackground")
    seen.inputs[0].default_value = hex_to_linear_rgba(background)
    light.inputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
    light.inputs[1].default_value = 0.45
    ray, mix, out = tree.nodes.new("ShaderNodeLightPath"), tree.nodes.new("ShaderNodeMixShader"), tree.nodes.new("ShaderNodeOutputWorld")
    tree.links.new(ray.outputs["Is Camera Ray"], mix.inputs[0])
    tree.links.new(light.outputs[0], mix.inputs[1])
    tree.links.new(seen.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], out.inputs[0])
    try:
        bscene.view_settings.view_transform = "Standard"
    except TypeError:
        pass


def main() -> int:
    import bpy  # type: ignore
    from mathutils import Matrix, Vector  # type: ignore

    args = parse_blender_args()
    project_dir = Path(str(args["project"])).resolve()
    scene_id = str(args["scene"])
    frames_dir = Path(str(args["frames-dir"])).resolve()
    still_only = bool(args["still"])
    project = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    sb = json.loads((project_dir / "storyboard.json").read_text(encoding="utf-8"))
    brand_path = project_dir / "brand.json"
    brand = json.loads(brand_path.read_text(encoding="utf-8")) if brand_path.exists() else {}
    sc = next((s for s in sb["scenes"] if s["scene_id"] == scene_id), None)
    if sc is None:
        raise ValueError(f"Scene {scene_id} not found in storyboard.json")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bscene = bpy.context.scene
    select_render_engine(bpy, bscene, still_only)
    if bscene.render.engine == "CYCLES":
        bscene.cycles.transparent_max_bounces = 64
    fps = int(project["video"]["fps"])
    total = max(1, int(round(float(sc["duration_sec"]) * fps)))
    bscene.render.resolution_x = int(str(args.get("width") or project["video"]["width"]))
    bscene.render.resolution_y = int(str(args.get("height") or project["video"]["height"]))
    bscene.render.resolution_percentage = 100
    bscene.render.fps = fps
    bscene.frame_start, bscene.frame_end = 1, total
    set_up_world(bpy, bscene, brand.get("palette", {}).get("background", "#07090D"))

    # Optional Blender script for this scene: <P>/scenes/<SXX>.py with build_scene(bpy, bscene, project, scene)
    custom = (project_dir / str(sc.get("custom_scene_script") or f"scenes/{scene_id}.py")).resolve()
    if custom.suffix.lower() == ".py" and custom.is_file():
        if project_dir not in custom.parents:
            raise ValueError("custom_scene_script must be inside the project folder")
        spec = importlib.util.spec_from_file_location(f"med_custom_{scene_id}", str(custom))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not hasattr(mod, "build_scene"):
            raise ValueError(f"{custom.name} must define build_scene(bpy, bscene, project, scene)")
        mod.build_scene(bpy, bscene, project, sc)
        meshes = [o for o in bscene.objects if o.type == "MESH" and len(o.data.vertices)]
        bpy.context.view_layer.update()
    elif sc.get("asset_path"):
        mesh_path = (project_dir / str(sc["asset_path"])).resolve()
        if not mesh_path.is_file():
            raise FileNotFoundError(f"3D file not found: {sc['asset_path']}")
        meshes = import_model(bpy, mesh_path)
        place_model(bpy, meshes, sc)
        add_default_material(bpy, meshes)
    else:
        raise ValueError("Blender has no built-in organs. Give this scene a 3D file, or set engine_override to threejs.")

    cam_cfg = sc.get("camera") or {}
    view = str(cam_cfg.get("view") or "anterior").lower()
    if view not in VIEWS:
        raise ValueError(f"Unknown camera view {view!r}. Use one of: {', '.join(VIEWS)}")
    base_yaw, el = VIEWS[view]
    if isinstance(cam_cfg.get("elevation_deg"), (int, float)):
        el = float(cam_cfg["elevation_deg"])
    elif isinstance(cam_cfg.get("elevation"), (int, float)):
        el = math.degrees(math.atan2(float(cam_cfg["elevation"]), float(cam_cfg.get("distance") or 3.4)))
    el = max(-90.0, min(90.0, el))
    motion = str(sc.get("motion") or "orbit").lower()
    span = cam_cfg.get("orbit_deg")
    if not isinstance(span, (int, float)):
        span = 360.0 if motion == "turntable" else 40.0 if motion == "orbit" and abs(el) <= 85 else 0.0

    def yaw_at(t: float) -> float:
        return base_yaw + span * (t if motion == "turntable" else t - 0.5)

    cut = set_up_cutaway(bpy, meshes, sc.get("cutaway") or {}, base_yaw, el) if meshes else None

    lights = []
    own_camera = bscene.camera is not None
    if not own_camera:
        cam_data = bpy.data.cameras.new("AnatomyCam")
        cam_data.sensor_fit = "VERTICAL"
        cam_data.angle = math.radians(FOV_DEG)
        cam = bpy.data.objects.new("AnatomyCam", cam_data)
        bscene.collection.objects.link(cam)
        bscene.camera = cam
        points = corner_points(meshes) if meshes else [Vector((0, 0, 0))]
        centre = Vector([(min(p[i] for p in points) + max(p[i] for p in points)) / 2 for i in range(3)])
        radius = max(0.05, max((p - centre).length for p in points))
        ty = math.tan(math.radians(FOV_DEG / 2)) * 0.94
        tx = ty * bscene.render.resolution_x / bscene.render.resolution_y
        dist = 0.1
        steps = max(8, math.ceil(abs(span) / 15)) if span else 0
        for i in range(steps + 1):
            toward, up = view_direction(yaw_at(i / steps if steps else 0.5), el)
            right = up.cross(toward)
            for p in points:
                q = p - centre
                f = q.dot(toward)
                dist = max(dist, abs(q.dot(right)) / tx + f, abs(q.dot(up)) / ty + f)
        given = cam_cfg.get("distance")
        if isinstance(given, (int, float)) and given > 0:
            absolute = sc.get("preserve_scale") or sc.get("scale_factor")
            dist = float(given) if absolute else dist * float(given) / 3.4
        target = to_blender(cam_cfg["target"]) if isinstance(cam_cfg.get("target"), list) and len(cam_cfg["target"]) == 3 else centre
        cam_data.clip_start = max(0.001, dist * 0.01)
        cam_data.clip_end = dist + 20 * radius
        if not any(o.type == "LIGHT" for o in bscene.objects):
            # The lights move with the camera, so that views from behind or below are lit as well.
            for name, offset, watts, size in (("Key", (1.6, 2.4, 1.2), 62.0, 1.5), ("Fill", (-2.6, 0.3, 1.2), 22.0, 2.0), ("Back", (0.0, 1.8, -2.6), 40.0, 1.5)):
                data = bpy.data.lights.new(name, "AREA")
                data.energy, data.size = watts * radius * radius, size * radius
                lamp = bpy.data.objects.new(name, data)
                bscene.collection.objects.link(lamp)
                lights.append((lamp, offset))

    def look(obj, position, aim, up) -> None:
        back = (position - aim).normalized()
        side = up.cross(back).normalized() if up.cross(back).length > 1e-6 else Vector((1, 0, 0))
        top = back.cross(side)
        obj.matrix_world = Matrix.Translation(position) @ Matrix((side, top, back)).transposed().to_4x4()

    frames_dir.mkdir(parents=True, exist_ok=True)
    bscene.render.image_settings.file_format = "PNG"
    bscene.render.image_settings.color_mode = "RGB"
    if still_only:
        wanted = [round((total - 1) * (0.65 if cut else 0.5)) + 1]
    else:
        wanted = range(1, total + 1)
    for frame in wanted:
        bscene.frame_set(frame)
        t = (frame - 1) / (total - 1) if total > 1 else 0.5
        if not own_camera:
            toward, up = view_direction(yaw_at(t), el)
            ease = t * t * (3 - 2 * t)
            d = dist * (1.14 - 0.14 * ease if motion == "gentle_zoom" else 1.0)
            look(bscene.camera, target + toward * d, target, up)
            right = up.cross(toward)
            for lamp, (a, b, c) in lights:
                look(lamp, target + (right * a + up * b + toward * c) * radius, target, up)
        if cut:
            constants, start, end = cut
            k = min(1.0, t / 0.6)
            for socket in constants:
                socket.default_value = start + (end - start) * k * k * (3 - 2 * k)
        bscene.render.filepath = str(frames_dir / f"f_{frame:05d}.png")
        bpy.ops.render.render(write_still=True)
    return 0


if __name__ == "__main__":
    main()
