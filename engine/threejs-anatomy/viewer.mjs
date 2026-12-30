// Draws one 3D scene, frame by frame, inside the picture area that scripts/overlay.py laid out.
// Axes: +x is the patient's left, +y superior, +z anterior.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { PRESETS, tissue } from "./presets.mjs";
import { Section } from "./section.mjs";

const RAD = Math.PI / 180, FOV = 32, SVG = "http://www.w3.org/2000/svg";
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(FOV, 1, 0.05, 100);
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.localClippingEnabled = true;
document.getElementById("stage").appendChild(renderer.domElement);

// The lights travel with the camera, so every view, also from behind or below, is lit the same way. White light keeps tissue colours true.
const rig = new THREE.Group();
scene.add(rig, new THREE.HemisphereLight(0xffffff, 0xb9c3d3, 1.15));
for (const [x, y, z, k] of [[2.5, 4, 4, 2.0], [-4, 0.5, 3, 0.7], [0, 3, -4, 0.8]]) {
  const l = new THREE.DirectionalLight(0xffffff, k);
  l.position.set(x, y, z);
  rig.add(l, l.target);
}

const root = new THREE.Group();
scene.add(root);
const clipPlane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 1e6);
let S = null; // state of the loaded scene

const norm = (s) => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}\p{M}]+/gu, " ").trim();
const meshesOf = (obj) => { const out = []; obj.traverse((n) => n.isMesh && out.push(n)); return out; };

/** Yaw and elevation of each named view. */
const VIEWS = {
  anterior: [0, 0], posterior: [180, 0], left_lateral: [90, 0], right_lateral: [-90, 0], superior: [180, 90], inferior: [0, -90], oblique: [-30, 20],
};

function baseView(cam) {
  const view = VIEWS[String(cam.view || "anterior").toLowerCase()];
  if (!view) throw new Error(`Unknown camera view "${cam.view}". Use one of: ${Object.keys(VIEWS).join(", ")}.`);
  let el = view[1];
  if (typeof cam.elevation_deg === "number") el = cam.elevation_deg;
  else if (typeof cam.elevation === "number") el = Math.atan2(cam.elevation, cam.distance || 3.4) / RAD;
  return { yaw: view[0], el: Math.max(-90, Math.min(90, el)) };
}

function direction(yaw, el) {
  const y = yaw * RAD, e = el * RAD;
  return {
    toCamera: new THREE.Vector3(Math.sin(y) * Math.cos(e), Math.sin(e), Math.cos(y) * Math.cos(e)),
    up: new THREE.Vector3(-Math.sin(y) * Math.sin(e), Math.cos(e), -Math.cos(y) * Math.sin(e)),
  };
}

function yawAt(t) {
  if (S.motion === "turntable") return S.base.yaw + S.span * t;
  return S.base.yaw + S.span * (t - 0.5); // the named view is in the middle of the movement
}

/** Distance at which every point stays inside the picture during the whole movement. */
function fitDistance(points, target) {
  const ty = Math.tan((FOV / 2) * RAD) * 0.94, tx = ty * camera.aspect;
  let best = 0.1;
  const q = new THREE.Vector3();
  const steps = S.span ? Math.max(8, Math.ceil(Math.abs(S.span) / 15)) : 0;
  for (let i = 0; i <= steps; i++) {
    const { toCamera, up } = direction(yawAt(steps ? i / steps : 0.5), S.base.el);
    const right = up.clone().cross(toCamera);
    for (const p of points) {
      q.copy(p).sub(target);
      const f = q.dot(toCamera);
      best = Math.max(best, Math.abs(q.dot(right)) / tx + f, Math.abs(q.dot(up)) / ty + f);
    }
  }
  return best;
}

function samplePoints(obj, limit = 6000) {
  const list = meshesOf(obj), total = list.reduce((a, m) => a + m.geometry.getAttribute("position").count, 0);
  const every = Math.max(1, Math.floor(total / limit)), out = [];
  for (const m of list) {
    const pos = m.geometry.getAttribute("position");
    for (let i = 0; i < pos.count; i += Math.min(every, Math.max(1, Math.floor(pos.count / 12)))) out.push(new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(m.matrixWorld));
  }
  return out;
}

// --- Cutaway -------------------------------------------------------------------------------------------------------

function clipMaterial(source) {
  const m = source.clone();
  const cap = new THREE.Color(source.userData.cap ?? (source.color ? source.color.clone().lerp(new THREE.Color(0xffffff), 0.28).getHex() : 0xd9b8a8));
  m.clippingPlanes = [clipPlane];
  m.side = THREE.DoubleSide;
  // The inner side seen through the cut is painted in one flat colour: a closed solid then looks filled, not hollow.
  if (source.userData.shell) return m;
  m.onBeforeCompile = (shader) => {
    shader.uniforms.capColor = { value: cap };
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform vec3 capColor;")
      .replace("#include <opaque_fragment>", "#include <opaque_fragment>\nif (!gl_FrontFacing) gl_FragColor = vec4(capColor, max(diffuseColor.a, 0.85));");
  };
  m.customProgramCacheKey = () => "section";
  return m;
}

function setUpCutaway(cutaway) {
  S.cut = null;
  S.whole = [];
  clipPlane.constant = 1e6;
  if (!cutaway?.enabled) return;
  const axis = ["x", "y", "z"].includes(String(cutaway.axis || S.cutAxis || "x").toLowerCase()) ? String(cutaway.axis || S.cutAxis || "x").toLowerCase() : null;
  if (!axis) throw new Error('cutaway.axis must be "x", "y" or "z".');
  // The part nearer the camera is taken away. Without this a view from behind would hide the section.
  const facing = direction(S.base.yaw, S.base.el).toCamera[axis];
  const sign = facing < -0.2 ? -1 : 1;
  clipPlane.normal.set(0, 0, 0);
  clipPlane.normal[axis] = -sign;
  const box = new THREE.Box3().setFromObject(root);
  const edge = (sign > 0 ? box.max[axis] : -box.min[axis]) * 1 + 0.02;
  // A library model names a point that its usual section passes through.
  let usual = 0;
  const own = S.cfg.library?.section;
  if (own?.axis === axis) {
    const p = new THREE.Vector3(...own.through);
    if (own.mirror) p[axis] *= sign; // the other half is kept when it is seen from the other side
    usual = S.model.localToWorld(p)[axis];
  }
  const end = sign * (typeof cutaway.end === "number" ? cutaway.end : usual);
  const start = Math.min(edge, sign > 0 && typeof cutaway.start === "number" ? cutaway.start : edge);
  const targets = (Array.isArray(cutaway.target_meshes) ? cutaway.target_meshes : []).map(norm).filter(Boolean);
  S.cut = { start, end, axis, all: !targets.length };
  const chain = (n) => { const out = []; for (let o = n; o && o !== root; o = o.parent) out.push(norm(o.name)); return out; };
  let hit = 0;
  const solids = [], reach = new THREE.Box3();
  const unseen = new Set(targets);
  for (const m of meshesOf(root)) {
    const names = chain(m), found = targets.filter((t) => names.some((n) => n.includes(t)));
    found.forEach((t) => unseen.delete(t));
    if (!targets.length && m.userData.keepWhole) {
      // Small inner parts are never sliced; they go away together with the piece they sit in.
      S.whole.push([m, new THREE.Box3().setFromObject(m).getCenter(new THREE.Vector3())]);
      continue;
    }
    if (targets.length && !found.length) continue;
    hit++;
    reach.union(new THREE.Box3().setFromObject(m));
    if (S.cfg.meshUrl) { solids.push(m); continue; }
    m.material = Array.isArray(m.material) ? m.material.map(clipMaterial) : clipMaterial(m.material);
  }
  if (unseen.size) throw new Error(`cutaway.target_meshes not found in the model: ${[...unseen].join(", ")}. The model has: ${structureNames().join(", ")}.`);
  if (!hit) throw new Error("The cutaway does not touch any part of the model.");
  const [front, back] = sign > 0 ? [reach.max[axis], reach.min[axis]] : [-reach.min[axis], -reach.max[axis]];
  if (end >= front || end <= back) {
    throw new Error(`cutaway at ${axis} = ${(sign * end).toFixed(2)} would cut away ${end >= front ? "nothing" : "everything"}: use an end between ${reach.min[axis].toFixed(2)} and ${reach.max[axis].toFixed(2)}, or leave it out.`);
  }
  if (!solids.length) return;
  // Parts of a real model lie inside each other, so their cut faces are drawn in the plane itself.
  const all = meshesOf(root), first = (m) => [m.material].flat()[0];
  const left = new Set(solids.filter((m) => first(m).opacity >= 0.95)), parts = [];
  const add = (meshes, id) => parts.push({ meshes, id, always: Boolean(S.cfg.library), color: first(meshes[0]).color.clone().lerp(new THREE.Color(0xffffff), 0.22) });
  S.joined = [];
  for (const name of S.cfg.library?.solids || []) {
    // The parts of a lung lobe share one surface. The cut face belongs to the lobe, not to one of its segments.
    const own = findMeshes(name).filter((m) => left.delete(m));
    if (!own.length) continue;
    S.joined.push(own);
    add(own, all.length + S.joined.length);
  }
  left.forEach((m) => add([m], all.indexOf(m) + 1));
  S.section = new Section(parts, axis, sign, Math.max(1024, Math.min(4096, Math.round(1.6 * Math.max(S.media.w, S.media.h)))));
  const surfaces = new Set(S.section.unfilled); // an open surface has no inside: its back is painted instead
  for (const m of solids) {
    if (surfaces.has(m)) { m.material = Array.isArray(m.material) ? m.material.map(clipMaterial) : clipMaterial(m.material); continue; }
    m.material = [m.material].flat().map((x) => { const c = x.clone(); c.clippingPlanes = [clipPlane]; if (!S.cfg.library) c.side = THREE.DoubleSide; return c; });
    if (m.material.length === 1) m.material = m.material[0];
  }
  if (S.section.plane) scene.add(S.section.plane);
  // Parts that are cut away as a whole are not drawn at all.
  S.behind = solids.map((m) => [m, new THREE.Box3().setFromObject(m)]);
}

// --- Labels that point at structures ------------------------------------------------------------------------------

const structureNames = () => [...new Set([...meshesOf(root).map((m) => m.name || m.parent?.name).filter(Boolean), ...Object.keys(S.landmarks)])].slice(0, 60);

function findMeshes(name) {
  const key = norm(name), plain = (s) => norm(s).replace(/ \d+$/, "");
  const out = new Set();
  root.traverse((n) => { if (n !== root && n.name && (norm(n.name) === key || plain(n.name) === key)) meshesOf(n).forEach((m) => out.add(m)); });
  return [...out];
}

/**
 * A place such as a chamber may lie in the half that the section takes away. Its label must then point to the part of
 * the same structure that is left, never to whatever shows behind it.
 */
function keptPoint(key, hit) {
  if (!S.cut?.all) return hit;
  const rest = (p) => clipPlane.normal.dot(S.model.localToWorld(new THREE.Vector3(...p))) + S.cut.end;
  for (const [names, inside, lo, hi] of S.regions) {
    if (!names.includes(key)) continue;
    let best = null, top = -Infinity;
    const N = 44, at = (i, k) => lo[k] + ((hi[k] - lo[k]) * i) / N;
    for (let i = 0; i <= N; i++) for (let j = 0; j <= N; j++) for (let k = 0; k <= N; k++) {
      const p = [at(i, 0), at(j, 1), at(k, 2)], d = inside(...p);
      if (d > -0.012) continue;
      const r = rest(p);
      if (r < 0.01) continue;
      const score = Math.min(-d, 0.12) - 0.35 * r;
      if (score > top) { top = score; best = p; }
    }
    if (best) return [...best, hit[3]];
  }
  if (rest(hit) > 0.01) return hit;
  if (S.mirrored && S.cut.axis === "x") return [-hit[0], ...hit.slice(1)];
  return hit;
}

function resolve(name) {
  const key = norm(name);
  let hit = null;
  for (const [k, v] of Object.entries({ ...S.landmarks, ...S.alias })) if (norm(k) === key) hit = v;
  if (Array.isArray(hit) && typeof hit[0] === "string") {
    const several = [...new Set(hit.flatMap(findMeshes))];
    return several.length ? { meshes: several } : null;
  }
  if (Array.isArray(hit)) hit = keptPoint(key, hit);
  if (Array.isArray(hit)) return { point: S.model.localToWorld(new THREE.Vector3(...hit.slice(0, 3))), depth: hit[3] || 0 };
  const meshes = findMeshes(typeof hit === "string" ? hit : name);
  return meshes.length ? { meshes } : null;
}

// A small picture that holds the position and the mesh number of what the camera sees at each pixel.
const PROBE = 420;
let probeTarget = null, probeData = null;
const probeMaterials = new Map();
function probe(solidOnly) {
  const w = PROBE, h = Math.max(1, Math.round(PROBE / camera.aspect));
  if (!probeTarget || probeTarget.height !== h) {
    probeTarget?.dispose();
    probeTarget = new THREE.WebGLRenderTarget(w, h, { type: THREE.FloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    probeData = new Float32Array(w * h * 4);
  }
  const list = meshesOf(root), kept = list.map((m) => [m, m.material, m.visible]);
  list.forEach((m, i) => {
    const mat = Array.isArray(m.material) ? m.material[0] : m.material;
    if (solidOnly && mat.opacity < 0.95) { m.visible = false; return; }
    if (!probeMaterials.has(m)) probeMaterials.set(m, new THREE.ShaderMaterial({
      side: THREE.DoubleSide, clipping: true, uniforms: { id: { value: i + 1 } },
      vertexShader: "#include <clipping_planes_pars_vertex>\nvarying vec3 wp; void main(){ vec4 w = modelMatrix * vec4(position,1.0); wp = w.xyz; vec4 mvPosition = viewMatrix * w;\n#include <clipping_planes_vertex>\n gl_Position = projectionMatrix * mvPosition; }",
      fragmentShader: "#include <clipping_planes_pars_fragment>\nvarying vec3 wp; uniform float id; void main(){\n#include <clipping_planes_fragment>\n gl_FragColor = vec4(wp, id); }",
    }));
    const p = probeMaterials.get(m);
    p.clippingPlanes = mat.clippingPlanes || [];
    m.material = p;
  });
  const bg = scene.background;
  scene.background = null;
  const face = S.section?.plane, faceMaterial = face?.material;
  if (face) face.material = S.section.probe;
  renderer.setRenderTarget(probeTarget);
  renderer.setClearColor(0x000000, 0);
  renderer.clear();
  renderer.render(scene, camera);
  renderer.readRenderTargetPixels(probeTarget, 0, 0, w, h, probeData);
  renderer.setRenderTarget(null);
  scene.background = bg;
  if (face) face.material = faceMaterial;
  kept.forEach(([m, mat, vis]) => { m.material = mat; m.visible = vis; });
  return { w, h, data: probeData, list };
}

function anchorOnMesh(meshes) {
  for (const solidOnly of [true, false]) {
    const { w, h, data, list } = probe(solidOnly);
    const ids = new Set(meshes.map((m) => list.indexOf(m) + 1)), seen = [];
    (S.joined || []).forEach((own, i) => own.every((m) => meshes.includes(m)) && ids.add(list.length + i + 1));
    for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) if (ids.has(data[4 * (y * w + x) + 3])) seen.push([x, y]);
    if (seen.length < 6) continue;
    // The visible pixel deepest inside the visible shape, so the pointer never sits on an edge.
    const has = new Uint8Array(w * h);
    seen.forEach(([x, y]) => { has[y * w + x] = 1; });
    let cx = 0, cy = 0;
    seen.forEach(([x, y]) => { cx += x / seen.length; cy += y / seen.length; });
    let best = null, score = -Infinity;
    const every = Math.max(1, Math.floor(seen.length / 1500));
    for (let i = 0; i < seen.length; i += every) {
      const [x, y] = seen[i];
      let r = 0;
      while (r < 24 && [[1, 0], [-1, 0], [0, 1], [0, -1], [0.7, 0.7], [-0.7, 0.7], [0.7, -0.7], [-0.7, -0.7]].every(([a, b]) => has[Math.round(y + b * (r + 1)) * w + Math.round(x + a * (r + 1))])) r++;
      const sc = r * 3 - Math.hypot(x - cx, y - cy) * 0.12;
      if (sc > score) { score = sc; best = [x, y]; }
    }
    const k = 4 * (best[1] * w + best[0]);
    const at = Math.round(data[k + 3]) - 1, mesh = list[at] || S.joined[at - list.length][0];
    return { mesh, local: mesh.worldToLocal(new THREE.Vector3(data[k], data[k + 1], data[k + 2])) };
  }
  // Not visible in this view: point to its middle; the line is then drawn dashed.
  const m = meshes[0];
  m.geometry.computeBoundingBox();
  const c = m.geometry.boundingBox.getCenter(new THREE.Vector3()), pos = m.geometry.getAttribute("position"), p = new THREE.Vector3();
  let near = c.clone(), d = Infinity;
  for (let i = 0; i < pos.count; i += 3) { p.fromBufferAttribute(pos, i); const e = p.distanceTo(c); if (e < d) { d = e; near = p.clone(); } }
  return { mesh: m, local: near };
}

function setUpLabels() {
  S.labels = [];
  for (const b of S.cfg.boxes || []) {
    let found = null;
    if (Array.isArray(b.anchor) && b.anchor.length === 3) found = { point: new THREE.Vector3(...b.anchor) };
    else if (typeof b.anchor === "string" && b.anchor) {
      found = resolve(b.anchor);
      if (!found) throw new Error(`Label "${b.text}": the model has no structure called "${b.anchor}". It has: ${structureNames().join(", ")}.`);
    } else found = resolve(b.text) || resolve(String(b.text).replace(/\(.*?\)/g, "")) || resolve(String(b.text).split(":")[0]);
    if (!found) continue;
    S.labels.push({ from: b, box: { ...b }, ...(found.meshes ? anchorOnMesh(found.meshes) : { mesh: S.model, local: S.model.worldToLocal(found.point), depth: found.depth }) });
  }
}

/** Put the labels in the order of the structures they name, so that the pointers do not cross. */
function sortBoxes() {
  const present = S.labels.filter((l) => !isLost(l)), labels = new Map(present.map((l) => [l.box.text, l])), all = S.cfg.boxes || [];
  document.querySelectorAll(".chip").forEach((n) => n.remove());
  // Labels lie above the pointers. A lower row points through the outer margin (path, laid out in overlay.py).
  const keep = () => all.forEach((b) => moveBox(b, b.x0, b.y0));
  if (!present.length || all.length < 2 || labels.size !== present.length) return keep();
  const beside = all.every((b) => b.x0 === all[0].x0) && all[0].x0 >= S.media.x + S.media.w;
  if (!beside) return sortGrid(labels, all) || keep();
  const height = (b) => labels.get(b.text).mesh.localToWorld(labels.get(b.text).local.clone()).project(camera).y;
  const pointing = all.filter((b) => labels.has(b.text)).sort((a, b) => height(b) - height(a));
  const gap = all.length > 1 ? all[1].y0 - all[0].y1 : 0;
  uncross(pointing, labels, all[0], gap);
  const order = [...pointing, ...all.filter((b) => !labels.has(b.text))];
  let y = all[0].y0;
  for (const b of order) {
    const h = b.y1 - b.y0;
    moveBox(b, b.x0, y, gap);
    y += h + gap;
  }
}

/** Structures at the same height need more than an order by height: swap two labels as long as their pointers cross. */
function uncross(boxes, labels, first, gap) {
  swapCrossed(boxes, new Map(boxes.map((b) => [b, tipOf(labels.get(b.text))])), () => {
    let y = first.y0;
    return boxes.map((b) => { const h = b.y1 - b.y0, at = [first.x0, y + h / 2]; y += h + gap; return at; });
  });
}

/** Copy a label from the frame picture to another place. Its pointer always moves with it, also when it is hidden at the end. */
function moveBox(b, x, y, gap = 0, path = b.path) {
  const own = S.labels.find((l) => l.from === b);
  if (own) Object.assign(own.box, { x0: x, x1: x + b.x1 - b.x0, y0: y, y1: y + b.y1 - b.y0, path });
  const frame = document.getElementById("frame"), w = b.x1 - b.x0, h = b.y1 - b.y0;
  // The space below is painted over as well: it still shows parts of the original order.
  for (const [height, bg] of [[h + gap, S.cfg.bgColor], [h + 3, `url(${S.cfg.frameImage}) -${b.x0 - 1}px -${b.y0 - 1}px`]]) {
    const n = document.createElement("div");
    n.className = "chip";
    n.style.cssText = `position:absolute;left:${x - 1}px;top:${y - 1}px;width:${w + 3}px;height:${height}px;background:${bg}`;
    frame.appendChild(n);
  }
}

/** Rows under the picture: swap labels between the slots until no pointer crosses another. Labels without a pointer go last. */
function sortGrid(labels, all) {
  const size = (b) => `${b.x1 - b.x0}x${b.y1 - b.y0}`;
  if (!labels.size || all.some((b) => !b.path || size(b) !== size(all[0]))) return false;
  const tip = new Map(all.filter((b) => labels.has(b.text)).map((b) => [b, tipOf(labels.get(b.text))]));
  const slots = all.map((b) => ({ x0: b.x0, y0: b.y0, path: b.path })), start = (s) => s.path[s.path.length - 1];
  const used = slots.slice(0, tip.size).sort((a, b) => start(a)[0] - start(b)[0]);
  const order = [...tip.keys()].sort((a, b) => tip.get(a)[0] - tip.get(b)[0]);
  swapCrossed(order, tip, () => used.map(start));
  [...order, ...all.filter((b) => !tip.has(b))].forEach((b, i) => {
    const { x0, y0, path } = i < used.length ? used[i] : slots[i];
    moveBox(b, x0, y0, 0, path);
  });
  return true;
}

/** True when the structure of a label is not in this picture, so that a pointer would show an empty place. */
function isLost(l, p = l.mesh.localToWorld(l.local.clone()), n = p.clone().project(camera)) {
  if (!l.mesh.visible) return true;
  if (S.cut && l.mesh.isMesh && l.mesh.material.clippingPlanes?.length && clipPlane.distanceToPoint(p) < -0.02 * S.radius) return true; // cut away
  if (S.cut?.all && l.mesh === S.model && clipPlane.distanceToPoint(p) < -0.16) return true; // a place that is cut away
  return n.x < -1 || n.x > 1 || n.y < -1 || n.y > 1;
}

/** Where a label points, in pixels of the whole frame. */
function tipOf(l) {
  const p = l.mesh.localToWorld(l.local.clone()).project(camera);
  return [S.media.x + ((p.x + 1) / 2) * S.media.w, S.media.y + ((1 - p.y) / 2) * S.media.h];
}

function swapCrossed(boxes, tip, starts) {
  const side = (a, b, c) => Math.sign((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
  for (let round = 0, again = true; again && round < 50; round++) {
    again = false;
    const start = starts();
    for (let i = 0; i < boxes.length && !again; i++) for (let j = i + 1; j < boxes.length && !again; j++) {
      const a = tip.get(boxes[i]), b = tip.get(boxes[j]);
      if (side(start[i], a, start[j]) !== side(start[i], a, b) && side(start[j], b, start[i]) !== side(start[j], b, a)) {
        [boxes[i], boxes[j]] = [boxes[j], boxes[i]];
        again = true;
      }
    }
  }
}

const el = (tag, attrs, parent) => {
  const n = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  parent.appendChild(n);
  return n;
};

function drawMarks(frame) {
  const svg = document.getElementById("marks");
  svg.replaceChildren();
  const { x: mx, y: my, w: mw, h: mh } = S.media, k = Math.min(S.cfg.width, S.cfg.height) / 1080;
  if (S.labels.length) {
    // Asking what lies in front of a label costs as much as drawing the picture, so the answer is kept for a few frames.
    const fresh = S.asked === undefined || Math.floor(frame / 5) !== S.asked, { w, h, data } = fresh ? probe(true) : {};
    if (fresh) S.asked = Math.floor(frame / 5);
    for (const l of S.labels) {
      l.drawn = false;
      const p = l.mesh.localToWorld(l.local.clone()), n = p.clone().project(camera);
      if (isLost(l, p, n)) continue;
      const tx = mx + ((n.x + 1) / 2) * mw, ty = my + ((1 - n.y) / 2) * mh;
      if (fresh) {
        const px = Math.min(w - 1, Math.floor(((n.x + 1) / 2) * w)), py = Math.min(h - 1, Math.floor(((n.y + 1) / 2) * h)), q = 4 * (py * w + px);
        const front = data[q + 3] > 0 ? camera.position.distanceTo(new THREE.Vector3(data[q], data[q + 1], data[q + 2])) : Infinity;
        l.hidden = front < camera.position.distanceTo(p) - Math.max(0.03 * S.radius, l.depth || 0);
      }
      const hidden = l.hidden, b = l.box, beside = b.x0 >= mx + mw;
      const from = b.path || [beside ? [b.x0, (b.y0 + b.y1) / 2] : [(b.x0 + b.x1) / 2, b.y0]];
      l.drawn = true;
      const dash = hidden ? { "stroke-dasharray": `${9 * k} ${7 * k}` } : {};
      for (const [stroke, width, op] of [["#000", 7, 0.6], [b.color, 3, 1]]) {
        el("polyline", { points: [...from, [tx, ty]].join(" "), fill: "none", "stroke-linejoin": "round", stroke, "stroke-width": width * k, "stroke-opacity": op, ...dash }, svg);
        el("circle", { cx: tx, cy: ty, r: (width > 3 ? 9 : 6.5) * k, fill: width > 3 ? "#000" : hidden ? "none" : b.color, "fill-opacity": width > 3 ? 0.55 : 1, stroke: b.color, "stroke-width": width > 3 ? 0 : 2.5 * k }, svg);
      }
    }
  }
  if (S.scaleBar) {
    const { length, text } = S.scaleBar;
    const pxPer = mh / (2 * S.distance * Math.tan((FOV / 2) * RAD)), len = length * pxPer, x0 = mx + 16 * k, y0 = my + mh - 18 * k;
    if (len > mw * 0.5 || len < 24 * k) throw new Error(`The scale bar "${text}" would be ${Math.round(len)} px long in a picture ${mw} px wide. Choose another length, or check model_units.`);
    for (const [stroke, width] of [["#000", 8], [S.cfg.textColor, 4]]) el("path", { d: `M${x0} ${y0 - 8 * k}V${y0}H${x0 + len}V${y0 - 8 * k}`, fill: "none", stroke, "stroke-width": width * k }, svg);
    const t = el("text", { x: x0, y: y0 - 16 * k, fill: S.cfg.textColor, "font-size": 22 * k, "font-weight": 700, stroke: "#000", "stroke-width": 4 * k, "paint-order": "stroke" }, svg);
    t.textContent = `${text} (at the centre of the model)`;
  }
}

// --- Loading -------------------------------------------------------------------------------------------------------

async function loadMesh(cfg) {
  if (/\.obj(\?|$)/i.test(cfg.meshUrl)) {
    const loader = new OBJLoader();
    if (cfg.mtlUrl) {
      const cut = cfg.mtlUrl.lastIndexOf("/") + 1, ml = new MTLLoader();
      ml.setPath(cfg.mtlUrl.slice(0, cut));
      const mats = await ml.loadAsync(cfg.mtlUrl.slice(cut));
      mats.preload();
      loader.setMaterials(mats);
    }
    const obj = await loader.loadAsync(cfg.meshUrl);
    if (!cfg.mtlUrl) meshesOf(obj).forEach((m) => { m.material = tissue(0xd8c3b2, { roughness: 0.5, vertexColors: Boolean(m.geometry.getAttribute("color")) }); });
    return obj;
  }
  const loader = new GLTFLoader(), draco = new DRACOLoader();
  draco.setDecoderPath("./node_modules/three/examples/jsm/libs/draco/gltf/");
  loader.setDRACOLoader(draco);
  loader.setMeshoptDecoder(MeshoptDecoder);
  return (await loader.loadAsync(cfg.meshUrl)).scene;
}

/** hide_structures are taken out of the model, so the camera moves closer to the rest; see_through_structures become glass. */
function leaveOut(obj, cfg) {
  const find = (name, field) => {
    const alias = Object.entries(S.alias).find(([k]) => norm(k) === norm(name))?.[1];
    const names = Array.isArray(alias) ? alias : [alias || name], out = new Set();
    obj.traverse((n) => { if (n !== obj && n.name && names.some((x) => norm(x) === norm(n.name))) meshesOf(n).forEach((m) => out.add(m)); });
    if (!out.size) throw new Error(`${field}: the model has no structure called "${name}".`);
    return out;
  };
  for (const name of cfg.hide || []) find(name, "hide_structures").forEach((m) => m.removeFromParent());
  if (!meshesOf(obj).length) throw new Error("hide_structures leaves nothing of the model.");
  for (const name of cfg.seeThrough || []) find(name, "see_through_structures").forEach((m) => {
    m.material = [m.material].flat()[0].clone();
    Object.assign(m.material, { transparent: true, opacity: 0.22, depthWrite: false });
    m.renderOrder = 2;
  });
}

function clear() {
  document.querySelectorAll(".chip").forEach((n) => n.remove());
  if (S?.section?.plane) scene.remove(S.section.plane);
  S?.section?.dispose();
  for (const child of [...root.children]) {
    meshesOf(child).forEach((m) => { m.geometry.dispose(); [m.material].flat().forEach((x) => x.dispose()); });
    root.remove(child);
  }
  probeMaterials.forEach((m) => m.dispose());
  probeMaterials.clear();
}

window.loadAnatomyScene = async function (cfg) {
  clear();
  const media = cfg.media || { x: 0, y: 0, w: cfg.width, h: cfg.height };
  const cam = cfg.camera || {}, motion = String(cfg.motion || "orbit").toLowerCase();
  S = { cfg, media, motion, base: baseView(cam), landmarks: {}, alias: {}, regions: [], labels: [], fps: cfg.fps || 30, seconds: cfg.seconds || 1 };
  const pole = Math.abs(S.base.el) > 85;
  S.span = typeof cam.orbit_deg === "number" ? cam.orbit_deg : motion === "turntable" ? 360 : motion === "orbit" && !pole ? 40 : 0;

  const frame = document.getElementById("frame"), stage = document.getElementById("stage"), svg = document.getElementById("marks");
  frame.style.cssText = `width:${cfg.width}px;height:${cfg.height}px;background-color:${cfg.bgColor}`;
  if (cfg.frameImage) {
    const img = new Image();
    img.src = cfg.frameImage;
    await img.decode();
    frame.style.backgroundImage = `url(${cfg.frameImage})`;
  }
  stage.style.cssText = `left:${media.x}px;top:${media.y}px;width:${media.w}px;height:${media.h}px`;
  svg.setAttribute("width", cfg.width);
  svg.setAttribute("height", cfg.height);
  renderer.setSize(media.w, media.h);
  camera.aspect = media.w / media.h;
  scene.background = new THREE.Color(cfg.bgColor);

  const wrapper = new THREE.Group();
  let unit = 1;
  if (cfg.customSceneUrl) {
    const mod = await import(cfg.customSceneUrl);
    if (typeof mod.buildCustomScene !== "function") throw new Error("The custom scene script must export buildCustomScene().");
    const res = (await mod.buildCustomScene({ THREE, scene, rootGroup: root, config: cfg, clipPlane })) || {};
    S.model = res.model || root.children[0] || root;
    S.landmarks = res.landmarks || {};
    S.update = typeof res.updateFrame === "function" ? res.updateFrame : typeof mod.updateFrame === "function" ? mod.updateFrame : null;
  } else {
    let obj;
    if (cfg.meshUrl) {
      obj = await loadMesh(cfg);
      if (!meshesOf(obj).length) throw new Error("The 3D file loaded but has no surfaces in it.");
      if (cfg.library) {
        Object.assign(S, { landmarks: cfg.library.landmarks, alias: cfg.library.alias, cutAxis: cfg.library.section.axis });
        meshesOf(obj).forEach((m) => { m.material = tissue(m.material.color.getHex(), { roughness: 0.5, doubleSide: m.material.side === THREE.DoubleSide }); });
      }
      leaveOut(obj, cfg);
    } else {
      const build = PRESETS[cfg.preset];
      if (!build) throw new Error(`There is no built-in model called "${cfg.preset}". Use one of: ${Object.keys(PRESETS).join(", ")}, or give a 3D file.`);
      const p = build();
      obj = p.group;
      Object.assign(S, { landmarks: p.landmarks, alias: p.alias, regions: p.regions || [], mirrored: p.mirrored, cutAxis: p.cutAxis, beat: p.beat });
    }
    const usual = cfg.library?.section, turned = cfg.cutaway?.enabled && usual?.turn && (cfg.cutaway.axis || usual.axis) === usual.axis;
    const r = cfg.modelRotation || (turned ? usual.turn : [0, 0, 0]);
    obj.rotation.set(...r.map((d) => (Number(d) || 0) * RAD));
    S.model = obj;
    wrapper.add(obj);
    root.add(wrapper);
    if (cfg.meshUrl) {
      wrapper.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(obj), size = box.getSize(new THREE.Vector3()).length();
      if (!(size > 0) || !Number.isFinite(size)) throw new Error("The 3D file has no measurable size.");
      unit = cfg.scaleFactor > 0 ? cfg.scaleFactor : cfg.preserveScale ? 1 : 2 / size;
      obj.position.sub(box.getCenter(new THREE.Vector3()));
      wrapper.scale.setScalar(unit);
    }
  }
  root.updateMatrixWorld(true);

  const points = samplePoints(root), box = new THREE.Box3().setFromPoints(points);
  const centre = points.length ? box.getCenter(new THREE.Vector3()) : new THREE.Vector3();
  S.radius = points.length ? box.getSize(new THREE.Vector3()).length() / 2 : 1;
  S.target = Array.isArray(cam.target) && cam.target.length === 3 ? new THREE.Vector3(...cam.target) : centre;
  const fixedScale = cfg.meshUrl && (cfg.preserveScale || cfg.scaleFactor > 0) && cam.distance > 0;
  S.distance = fixedScale ? cam.distance : (points.length ? fitDistance(points, centre) : 3.4) * (cam.distance > 0 ? cam.distance / 3.4 : 1);
  if (cfg.scaleBar) S.scaleBar = { text: cfg.scaleBar.text, length: cfg.scaleBar.value * unit };
  setUpCutaway(cfg.cutaway);
  const total = Math.max(2, Math.round(S.seconds * S.fps));
  if ((cfg.boxes || []).length) {
    pose(Math.round((total - 1) * (S.cut ? 0.65 : 0.5)), total);
    setUpLabels();
    sortBoxes();
  }
};

function pose(frame, total) {
  const t = total > 1 ? frame / (total - 1) : 0;
  const { toCamera, up } = direction(yawAt(t), S.base.el);
  const ease = t * t * (3 - 2 * t);
  const d = S.distance * (S.motion === "gentle_zoom" ? 1.14 - 0.14 * ease : 1);
  camera.position.copy(S.target).addScaledVector(toCamera, d);
  camera.up.copy(up);
  camera.near = Math.max(d * 0.01, d - 4 * S.radius - S.target.length());
  camera.far = d + 6 * S.radius + S.target.length();
  camera.updateProjectionMatrix();
  camera.lookAt(S.target);
  rig.quaternion.copy(camera.quaternion);
  if (S.cut) {
    // The section is complete at 60% of the scene and then stays, so there is time to look at it.
    const c = Math.min(1, t / 0.6), k = c * c * (3 - 2 * c);
    clipPlane.constant = S.cut.start + (S.cut.end - S.cut.start) * k;
    S.section?.draw(-clipPlane.constant * clipPlane.normal[S.cut.axis]);
    const corner = new THREE.Vector3();
    for (const [m, b] of S.behind || []) {
      corner.set(clipPlane.normal.x > 0 ? b.max.x : b.min.x, clipPlane.normal.y > 0 ? b.max.y : b.min.y, clipPlane.normal.z > 0 ? b.max.z : b.min.z);
      m.visible = clipPlane.distanceToPoint(corner) > 0;
    }
    for (const [m, c] of S.whole) m.visible = clipPlane.distanceToPoint(c) > -0.02 * S.radius;
  }
  if (S.motion === "pulse" && S.beat) S.beat(frame / S.fps, S.cfg.heartRateBpm || 72);
  if (S.update) S.update(t, frame, total);
  scene.updateMatrixWorld(true);
  camera.updateMatrixWorld(true); // also needed before the first picture: labels are sorted then
}

/** Draws one frame. Returns false when it is the same picture as the one before. */
window.seekFrame = function (frame, total) {
  pose(frame, total);
  const now = S.update || S.motion === "pulse" ? null : [...camera.matrixWorld.elements, ...camera.projectionMatrix.elements, clipPlane.constant].join();
  if (now && now === S.last) return false;
  S.last = now;
  renderer.render(scene, camera);
  drawMarks(frame);
  return true;
};
/** Labels whose pointer is missing in the picture drawn last: their structure is absent, cut away or out of view. */
window.unpointed = () => {
  const drawn = new Set(S.labels.filter((l) => l.drawn).map((l) => l.box.text));
  return (S.cfg.boxes || []).map((b) => b.text).filter((text) => !drawn.has(text));
};
window.viewerReady = true;
