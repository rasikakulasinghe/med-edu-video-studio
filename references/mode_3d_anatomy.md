# 3D anatomy

| Engine (`video.engines_3d`, or `engine_override` per scene) | Use for |
| :--- | :--- |
| `open_mesh_threejs` | the bundled real models, or a file: GLB, glTF or OBJ (STL is converted when registered) |
| `procedural_threejs` | the built-in organs, or your own `<P>/scenes/S01.mjs` |
| `blender_bpy` | realistic light on a real model, or your own `<P>/scenes/S01.py`; slow without a graphics card, no pointer lines |

**Name the model.** A scene needs one of `anatomy_model` (real, bundled), `asset_path` (the user's file) or `anatomy_preset` (schematic); nothing is guessed from the title.

## Real models

Prefer these for anatomy. `anatomy_model`: `heart`, `kidney` (left), `liver` (with biliary tree, pancreas, duodenum), `lungs`, `brain`.

- **Look names up, never guess:** `python3 <skill>/scripts/anatomy_library.py --find "cystic duct"` searches every model; `--show liver` lists its names, landmarks, source, and what is not in it (long for the brain, so prefer `--find`).
- Labels accept a listed name, its other accepted names, or a landmark. For a structure present on both sides, say "left" or "right".
- `hide_structures: ["Right lobe of liver"]` removes parts; `see_through_structures: [...]` makes them glass. A group name covers all its parts. Tell the viewer in the narration or a note that something was removed.
- `cutaway` with `enabled` alone uses the model's usual section. Sections show true cut faces.
- `scale_bar: "20 mm"` works without `model_units`. The size is that of one donor.
- `motion: "pulse"` is refused: the models are still. Use the schematic `heart` for the beating heart.
- The source credit is always drawn. "Model not yet reviewed by a clinician" is drawn until a clinician signs the model off. Never run `--sign-off` unless the reviewer told you so in their own words.

Use a schematic organ below for a beating heart, chordae tendineae, cystic artery, hepatocystic triangle, circle of Willis, vessel wall, synapse or cell.

## Schematic organs (`anatomy_preset`)

Schematic, marked "not to scale" on screen, no measured scale bar. Names that labels can point to:

- `heart`: left ventricle, right ventricle, left atrium, right atrium, interventricular septum, mitral / tricuspid / aortic / pulmonary valve, papillary muscles, chordae tendineae, apex, aortic arch, ascending aorta, pulmonary trunk, superior vena cava, inferior vena cava, LAD, circumflex artery, RCA, posterior interventricular artery
- `vessel`: intima, media, adventitia, lumen, plaque, lipid core, fibrous cap, red blood cell
- `biliary`: liver, gallbladder, cystic duct, common hepatic duct, common bile duct, right hepatic artery, cystic artery, portal vein, hepatocystic triangle
- `brain`: frontal / parietal / temporal / occipital lobe, cerebellum, midbrain, pons, medulla, corpus callosum, thalamus, circle of Willis, basilar / vertebral artery, middle / anterior / posterior cerebral artery
- `kidney` (right): renal cortex, renal pyramid, calyx, renal pelvis, ureter, renal artery, renal vein, hilum
- `lung`: trachea, carina, right / left main bronchus, the five lobes, oblique fissure, horizontal fissure, cardiac notch
- `synapse`: presynaptic membrane, synaptic vesicle, neurotransmitter, synaptic cleft, receptor, postsynaptic membrane, mitochondrion
- `cell`: cell membrane, nucleus, nucleolus, mitochondrion, endoplasmic reticulum, Golgi apparatus

A callout whose text is one of these names points by itself. Otherwise give an `anchor`. If its structure is hidden, cut away or out of view, the label gets no pointer and the renderer says so: fix it. A solid line means visible, a dashed line means behind something. There is no nephron or neuron model: use a real mesh or a motion graphic.

## Scene fields

- `camera`: `view` (`anterior`, `posterior`, `left_lateral`, `right_lateral`, `superior`, `inferior`, `oblique`), `elevation_deg`, `orbit_deg` (total swing around the view, default 40), `distance` (3.4 is fitted to the frame; smaller is closer), `target` `[x, y, z]`.
- `cutaway`: `{ "enabled": true, "axis": "z", "end": 0 }`. `x` left-right, `y` up-down, `z` front-back. The part nearer the camera is removed, complete at 60% of the scene, then held. `end` is the place of the cut on that axis (0 is the middle); a place outside the model is refused and the message gives the range. `target_meshes` cuts only the named parts. Good sections: heart, kidney, vessel, cell, synapse `z`; brain `x` with `left_lateral`.
- `motion`: `orbit`, `static`, `turntable`, `gentle_zoom`, or `pulse` for the heart (atria, then ventricles; valves open in phase) and vessel, with `heart_rate_bpm` (default 72).
- `model_rotation` `[x, y, z]` in degrees turns a model that is stored lying down. Check the preview: the head end is up and the front faces you.
- `model_units` (`mm`, `cm`, `m`, `um`, `nm`) with `scale_bar: "10 mm"` draws a bar measured on the model.
- `preserve_scale` or `scale_factor` with the same `camera.distance` keeps several models at one scale.

Axes for anchors, targets and cuts: +x patient's left, +y up, +z front; a model is fitted to a diagonal of 2 around 0.

Other models: BodyParts3D, NIH 3D, or the user's own segmentation. Check the licence (no share-alike or non-commercial ones), and register with `asset_fetch.py <P> --source register --kind meshes --file <file>` so that textures come along.

Own script: export `buildCustomScene({ THREE, scene, rootGroup, config, clipPlane })` and return `{ model, landmarks, updateFrame(t, frame, total) }`; the camera fits itself. In Blender define `build_scene(bpy, bscene, project, scene)`; a camera or lights that you add are kept.
