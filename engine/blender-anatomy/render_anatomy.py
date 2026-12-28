#!/usr/bin/env python3
"""Blender Python (bpy) headless photorealistic 3D anatomy renderer for med-edu-video-studio.

Usage:
  blender -b -P render_anatomy.py -- --project <project_dir> --scene S01 --out <out.mp4|still.png> [--still]
"""

from __future__ import annotations

import json
import math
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


def main() -> int:
    import bpy  # type: ignore

    args = parse_blender_args()
    project_dir = Path(str(args["project"])).resolve()
    scene_id = str(args["scene"])
    out_path = Path(str(args["out"])).resolve()
    still_only = bool(args["still"])

    project = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    sb = json.loads((project_dir / "storyboard.json").read_text(encoding="utf-8"))
    sc = next((s for s in sb["scenes"] if s["scene_id"] == scene_id), None)
    if sc is None:
        raise ValueError(f"Scene {scene_id} not found in storyboard.json")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bscene = bpy.context.scene
    bscene.render.engine = "BLENDER_EEVEE_NEXT" if hasattr(bpy.types, "SceneEEVEE") else "CYCLES"
    if bscene.render.engine == "CYCLES":
        bscene.cycles.device = "CPU"
        bscene.cycles.samples = 32

    bscene.render.resolution_x = int(project["video"]["width"])
    bscene.render.resolution_y = int(project["video"]["height"])
    bscene.render.fps = int(project["video"]["fps"])
    total_frames = max(1, int(round(float(sc["duration_sec"]) * bscene.render.fps)))
    bscene.frame_start = 1
    bscene.frame_end = 1 if still_only else total_frames

    # Dark surgical studio world
    world = bpy.data.worlds.new("SurgicalStudio")
    bscene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.015, 0.022, 0.038, 1.0)
        bg.inputs[1].default_value = 0.6

    # Import open anatomical mesh (.glb/.gltf/.obj) or create stylized biological torus fallback
    asset_rel = sc.get("asset_path")
    imported = False
    if asset_rel:
        mesh_path = Path(asset_rel)
        if not mesh_path.is_absolute():
            mesh_path = project_dir / asset_rel
        if mesh_path.exists():
            ext = mesh_path.suffix.lower()
            if ext in (".glb", ".gltf"):
                bpy.ops.import_scene.gltf(filepath=str(mesh_path))
                imported = True
            elif ext == ".obj":
                bpy.ops.wm.obj_import(filepath=str(mesh_path))
                imported = True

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

    # 3-point surgical lighting
    for name, loc, energy, color in [
        ("KeyLight", (3.5, -3.5, 4.0), 450, (1.0, 0.98, 0.96)),
        ("FillLight", (-3.5, -2.0, 2.0), 160, (0.75, 0.88, 1.0)),
        ("RimLight", (0.0, 4.0, 3.0), 280, (0.15, 0.82, 0.95)),
    ]:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        bscene.collection.objects.link(lobj)
        lobj.location = loc

    # Camera orbit rig
    cam_data = bpy.data.cameras.new("AnatomyCam")
    cam_obj = bpy.data.objects.new("AnatomyCam", cam_data)
    bscene.collection.objects.link(cam_obj)
    bscene.camera = cam_obj

    pivot = bpy.data.objects.new("OrbitPivot", None)
    bscene.collection.objects.link(pivot)
    cam_obj.parent = pivot
    cam_obj.location = (0.0, -4.2, 1.2)
    cam_obj.rotation_euler = (math.radians(74), 0.0, 0.0)

    pivot.rotation_euler = (0.0, 0.0, math.radians(-18))
    pivot.keyframe_insert(data_path="rotation_euler", frame=1)
    pivot.rotation_euler = (0.0, 0.0, math.radians(28))
    pivot.keyframe_insert(data_path="rotation_euler", frame=max(2, total_frames))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if still_only:
        bscene.render.image_settings.file_format = "PNG"
        bscene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)
    else:
        bscene.render.image_settings.file_format = "FFMPEG"
        bscene.render.ffmpeg.format = "MPEG4"
        bscene.render.ffmpeg.codec = "H264"
        bscene.render.ffmpeg.constant_rate_factor = "HIGH"
        bscene.render.filepath = str(out_path)
        bpy.ops.render.render(animation=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
