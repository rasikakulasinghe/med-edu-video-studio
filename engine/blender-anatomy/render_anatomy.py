#!/usr/bin/env python3
"""Blender Python (bpy) headless photorealistic 3D anatomy renderer for med-edu-video-studio.

Usage:
  blender -b -P render_anatomy.py -- --project <project_dir> --scene S01 --out <out.mp4|still.png> [--still]
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import platform
import sys
from pathlib import Path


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


def normalize_imported_meshes(
    bpy: object,
    objects: list[object],
    preserve_scale: bool = False,
    scale_factor: float | None = None,
    model_rotation: list[float] | None = None,
) -> object | None:
    """Center and normalize imported anatomical meshes with optional orientation & scale preservation."""
    from mathutils import Vector  # type: ignore

    mesh_objs = [o for o in objects if getattr(o, "type", None) == "MESH"]
    if not mesh_objs:
        return None

    root = bpy.data.objects.new("NormalizedAnatomyRoot", None)  # type: ignore[attr-defined]
    bpy.context.scene.collection.objects.link(root)  # type: ignore[attr-defined]
    top_level = [o for o in objects if o.parent is None]
    for obj in top_level:
        obj.parent = root

    if model_rotation and len(model_rotation) == 3:
        root.rotation_euler = tuple(math.radians(float(a)) for a in model_rotation)
        bpy.context.view_layer.update()  # type: ignore[attr-defined]

    min_v = Vector((float("inf"), float("inf"), float("inf")))
    max_v = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in mesh_objs:
        for corner in obj.bound_box:
            world_c = obj.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, world_c.x)
            min_v.y = min(min_v.y, world_c.y)
            min_v.z = min(min_v.z, world_c.z)
            max_v.x = max(max_v.x, world_c.x)
            max_v.y = max(max_v.y, world_c.y)
            max_v.z = max(max_v.z, world_c.z)
    center = (min_v + max_v) * 0.5
    extent = (max_v - min_v).length
    if extent <= 1e-6 or not math.isfinite(extent):
        return root

    if isinstance(scale_factor, (int, float)) and scale_factor > 0:
        scale = float(scale_factor)
    elif preserve_scale:
        scale = 1.0
    else:
        scale = 2.0 / extent

    root.scale = (scale, scale, scale)
    root.location = (-center.x * scale, -center.y * scale, -center.z * scale)
    return root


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
        bscene.cycles.samples = 16 if still_only else 32  # type: ignore[attr-defined]
        if hasattr(bscene.cycles, "use_denoising"):  # type: ignore[attr-defined]
            bscene.cycles.use_denoising = True  # type: ignore[attr-defined]


def camera_base_yaw_pitch(view: str) -> tuple[float, float]:
    mapping = {
        "anterior": (0.0, 74.0),
        "posterior": (180.0, 74.0),
        "left_lateral": (90.0, 78.0),
        "right_lateral": (-90.0, 78.0),
        "superior": (0.0, 15.0),
        "inferior": (0.0, 165.0),
        "oblique": (-25.0, 70.0),
    }
    return mapping.get((view or "anterior").lower(), (0.0, 74.0))


def main() -> int:
    import bpy  # type: ignore

    args = parse_blender_args()
    project_dir = Path(str(args["project"])).resolve()
    scene_id = str(args["scene"])
    out_path = Path(str(args["out"])).resolve()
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

    bscene.render.resolution_x = int(project["video"]["width"])
    bscene.render.resolution_y = int(project["video"]["height"])
    bscene.render.fps = int(project["video"]["fps"])
    total_frames = max(1, int(round(float(sc["duration_sec"]) * bscene.render.fps)))
    bscene.frame_start = 1
    bscene.frame_end = 1 if still_only else total_frames

    # Brand-aware surgical studio world
    pal = brand.get("palette", {})
    world = bpy.data.worlds.new("SurgicalStudio")
    bscene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_to_linear_rgba(pal.get("background", "#07090D"))
        bg.inputs[1].default_value = 0.7

    # Optional custom per-scene Blender hook (<P>/scenes/<SXX>.py defining build_scene(bpy, bscene, project, scene))
    custom_script_rel = sc.get("custom_scene_script") or f"scenes/{scene_id}.py"
    custom_script = (project_dir / custom_script_rel).resolve()
    built_custom = False
    try:
        custom_script.relative_to(project_dir)
    except ValueError:
        custom_script = Path("")
    if custom_script.is_file() and custom_script.suffix.lower() == ".py":
        spec = importlib.util.spec_from_file_location(f"med_custom_{scene_id}", str(custom_script))
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "build_scene"):
                mod.build_scene(bpy, bscene, project, sc)
                built_custom = True

    if not built_custom:
        asset_rel = sc.get("asset_path")
        imported = False
        if asset_rel:
            mesh_path = Path(asset_rel)
            if not mesh_path.is_absolute():
                mesh_path = (project_dir / asset_rel).resolve()
            if mesh_path.is_file():
                before_objs = set(bpy.data.objects)
                ext = mesh_path.suffix.lower()
                if ext in (".glb", ".gltf"):
                    bpy.ops.import_scene.gltf(filepath=str(mesh_path))
                    imported = True
                elif ext == ".obj":
                    if hasattr(bpy.ops.wm, "obj_import"):
                        bpy.ops.wm.obj_import(filepath=str(mesh_path))
                    else:
                        bpy.ops.import_scene.obj(filepath=str(mesh_path))
                    imported = True
                if imported:
                    new_objs = [o for o in bpy.data.objects if o not in before_objs]
                    normalize_imported_meshes(
                        bpy,
                        new_objs,
                        preserve_scale=bool(sc.get("preserve_scale", False)),
                        scale_factor=sc.get("scale_factor"),
                        model_rotation=sc.get("model_rotation"),
                    )

        if not imported:
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=1.0, location=(0, 0, 0))
            obj = bpy.context.active_object
            mat = bpy.data.materials.new("TissueMaterial")
            mat.use_nodes = True
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (0.62, 0.12, 0.14, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.35
            obj.data.materials.append(mat)

        # 3-point surgical lighting tinted with brand accent rim
        rim_rgba = hex_to_linear_rgba(pal.get("accent_primary", "#22D3EE"), (0.15, 0.82, 0.95, 1.0))
        for name, loc, energy, color in [
            ("KeyLight", (3.5, -3.5, 4.0), 450, (1.0, 0.98, 0.96)),
            ("FillLight", (-3.5, -2.0, 2.0), 160, (0.75, 0.88, 1.0)),
            ("RimLight", (0.0, 4.0, 3.0), 280, rim_rgba[:3]),
        ]:
            ldata = bpy.data.lights.new(name=name, type="AREA")
            ldata.energy = energy
            ldata.color = color
            lobj = bpy.data.objects.new(name=name, object_data=ldata)
            bscene.collection.objects.link(lobj)
            lobj.location = loc

        # Anatomical camera viewpoint & opt-in motion
        cam_cfg = sc.get("camera") or {}
        base_yaw_deg, pitch_deg = camera_base_yaw_pitch(str(cam_cfg.get("view", "anterior")))
        dist = float(cam_cfg.get("distance", 4.2))
        elev = float(cam_cfg.get("elevation", 1.2))
        motion = str(sc.get("motion") or "orbit").lower()
        orbit_deg = float(cam_cfg.get("orbit_deg", 360.0 if motion == "turntable" else (0.0 if motion == "static" else 42.0)))

        cam_data = bpy.data.cameras.new("AnatomyCam")
        cam_obj = bpy.data.objects.new("AnatomyCam", cam_data)
        bscene.collection.objects.link(cam_obj)
        bscene.camera = cam_obj

        pivot = bpy.data.objects.new("OrbitPivot", None)
        bscene.collection.objects.link(pivot)
        target = cam_cfg.get("target")
        if isinstance(target, list) and len(target) == 3:
            pivot.location = tuple(float(v) for v in target)
        cam_obj.parent = pivot
        cam_obj.location = (0.0, -dist, elev)
        cam_obj.rotation_euler = (math.radians(pitch_deg), 0.0, 0.0)

        start_yaw = base_yaw_deg - orbit_deg * 0.4
        end_yaw = start_yaw + orbit_deg
        pivot.rotation_euler = (0.0, 0.0, math.radians(start_yaw))
        pivot.keyframe_insert(data_path="rotation_euler", frame=1)
        pivot.rotation_euler = (0.0, 0.0, math.radians(end_yaw))
        pivot.keyframe_insert(data_path="rotation_euler", frame=max(2, total_frames))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bscene.render.use_file_extension = False
    if still_only:
        bscene.render.image_settings.file_format = "PNG"
        bscene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)
    else:
        bscene.render.image_settings.file_format = "FFMPEG"
        bscene.render.ffmpeg.format = "MPEG4"
        bscene.render.ffmpeg.codec = "H264"
        bscene.render.ffmpeg.audio_codec = "NONE"
        bscene.render.ffmpeg.constant_rate_factor = "HIGH"
        bscene.render.ffmpeg.gopsize = max(1, bscene.render.fps)
        bscene.render.filepath = str(out_path)
        bpy.ops.render.render(animation=True)
        if not out_path.exists():
            candidates = sorted(out_path.parent.glob(f"{out_path.stem}*{out_path.suffix}"))
            if candidates:
                candidates[-1].replace(out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
