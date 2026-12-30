# Mode 4 — 3D Anatomy & Specialized Body Part Playbook

This mode supports a **user-selectable combination** of three 3D visualization engines (selected globally in `project.json -> video.engines_3d` or overridden per scene via `scene.engine_override`):

| Engine ID | Best For | Speed & Requirements |
| :--- | :--- | :--- |
| `open_mesh_threejs` | Postgraduate gross, surgical, neuro, vascular & musculoskeletal anatomy using real `.glb`/`.gltf`/`.obj`+`.mtl` meshes (**BodyParts3D**, **Z-Anatomy**, **NIH 3D**, or user scans) | Fast headless Chrome/WebGL (`engine/threejs-anatomy`); auto-batches multi-scene renders in one browser session; opt-in selective cutaway planes & callout HUD |
| `procedural_threejs` | Schematic teaching models (`heart`, `vessel`, `biliary`, `brain`, `kidney`/`nephron`, `lung`, `synapse`/`neuron`, `cell`) or custom `<P>/scenes/<SXX>.mjs` physiological simulations | Zero external model downloads; automatically displays `SCHEMATIC 3D MODEL (NOT DIAGNOSTIC MESH)` disclosure badge |
| `blender_bpy` | Photorealistic CGI anatomy, surgical lighting rigs, imported `.glb`/`.gltf`/`.obj` meshes, or custom `<P>/scenes/<SXX>.py` scripts | Highest realism (`engine/blender-anatomy/render_anatomy.py`); requires Blender CLI (`blender -b`); warn user about CPU Cycles render times |

## Anatomical Accuracy & Scene Controls (`storyboard.json`)

Every 3D scene supports explicit structural accuracy fields so real meshes are **never** blindly sliced, squashed, or deformed:
- **`camera`:** `{ "view": "anterior" | "posterior" | "left_lateral" | "right_lateral" | "superior" | "inferior" | "oblique", "distance": 3.4, "elevation": 0.45, "orbit_deg": 40, "target": [0, 0, 0] }` — lock exact anatomical viewpoints and preserve anterior/posterior, medial/lateral, superior/inferior orientation across adjacent cuts.
- **`model_rotation`:** `[rx_deg, ry_deg, rz_deg]` — correct Z-up vs Y-up or posterior-facing exports (common in BodyParts3D / DICOM / OBJ meshes).
- **`cutaway` (opt-in, default disabled):** `{ "enabled": true, "axis": "x" | "y" | "z", "start": 1.6, "end": 0.0, "target_meshes": ["outer_wall"] }` — apply selective clipping only to named outer sub-meshes rather than blindly slicing internal vessels/structures.
- **`motion`:** `"orbit"` (default intact orbital view), `"static"` (fixed diagnostic framing), `"turntable"`, or `"pulse"` (explicit opt-in for cardiac/vascular pulsation — never applied to rigid bones/brain/biliary meshes).
- **`preserve_scale` / `scale_factor` / `scale_bar`:** Maintain consistent physical scale across multi-scene sequences and display an on-screen scale bar (e.g. `"10 mm"` or `"Enlarged for clarity"`).
- **Custom per-scene code hooks:** Place `<P>/scenes/<SXX>.mjs` (exporting `buildCustomScene({ THREE, scene, rootGroup, config, clipPlane })`) or `<P>/scenes/<SXX>.py` (defining `build_scene(bpy, bscene, project, scene)`) for exact custom pathology or physiological animation.
- **Multi-file mesh staging:** Always register `.gltf` or `.obj` meshes via `asset_fetch.py <P> --source register --kind meshes --file <model.gltf|obj>` so companion `.bin`, `.mtl`, and texture files are staged alongside the model.
