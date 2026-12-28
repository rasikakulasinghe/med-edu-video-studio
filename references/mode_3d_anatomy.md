# Mode 4 — 3D Anatomy & Specialized Body Part Playbook

This mode supports a **user-selectable combination** of three 3D visualization engines (selected globally in `project.json -> video.engines_3d` or overridden per scene via `scene.engine_override`):

| Engine ID | Best For | Speed & Requirements |
| :--- | :--- | :--- |
| `open_mesh_threejs` | Postgraduate gross, surgical, neuro, vascular & musculoskeletal anatomy using real open `.glb`/`.gltf` meshes (**BodyParts3D**, **Z-Anatomy**, **NIH 3D**) | Fast headless Chrome/WebGL (`engine/threejs-anatomy`); supports cutaway clipping planes & 3D leader labels |
| `procedural_threejs` | Cellular, synaptic, ion-channel, alveolar, nephron, and molecular physiological mechanisms built directly in Three.js code | Zero external model downloads; smooth mathematical fluid/particle/conduction animations |
| `blender_bpy` | Cinema-grade photorealistic CGI anatomy, subsurface tissue scattering, surgical lighting rigs, and complex boolean cutaways | Highest realism (`engine/blender-anatomy/render_anatomy.py`); requires Blender CLI (`blender -b`); warn user about CPU Cycles render times |

## Anatomical Accuracy & Continuity Controls
- **Real spatial landmarks:** Preserve anterior/posterior, medial/lateral, superior/inferior orientation across adjacent cuts. Lock camera roll so learners never lose anatomical orientation.
- **Selective cutaways only:** Reveal internal chambers, valves, tracts, or vessels using a crisp clipping plane or windowed dissection — never make the entire body ghost-transparent.
- **Physiological motion:** Animate real biological action (systole/diastole, valve coaptation, peristalsis, axonal action potential, gas diffusion) rather than passive spinning turntables alone.
- **Scale honesty:** Whenever zooming from organ scale to cellular/molecular scale, display an explicit scale bar or disclosure badge (e.g., `Cross-section — enlarged for clarity`).
