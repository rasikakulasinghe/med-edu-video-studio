// Fills the cut faces of solid parts in a section, also when solids lie inside or partly over each other.
// The outline of every part in the section plane is drawn on a canvas, large parts first, and shown as one picture in that plane.
import * as THREE from "three";

const AXES = { x: [0, 2, 1], y: [1, 0, 2], z: [2, 0, 1] }; // [across the cut, horizontal, vertical]

/** Corner points and triangles of one or more meshes in world space, with points at the same place joined. */
function solidOf(meshes, box) {
  const p = new THREE.Vector3(), q = 1e5 / Math.max(1e-9, box.getSize(new THREE.Vector3()).length());
  const at = new Map(), pts = [], tri = [];
  for (const mesh of meshes) {
    const pos = mesh.geometry.getAttribute("position"), idx = mesh.geometry.index, back = new Uint32Array(pos.count);
    for (let i = 0; i < pos.count; i++) {
      p.fromBufferAttribute(pos, i).applyMatrix4(mesh.matrixWorld);
      const key = `${Math.round(p.x * q)},${Math.round(p.y * q)},${Math.round(p.z * q)}`;
      let n = at.get(key);
      if (n === undefined) {
        at.set(key, (n = pts.length / 3));
        pts.push(p.x, p.y, p.z);
      }
      back[i] = n;
    }
    const count = idx ? idx.count : pos.count;
    for (let i = 0; i + 2 < count; i += 3) {
      const [a, b, c] = [0, 1, 2].map((k) => back[idx ? idx.getX(i + k) : i + k]);
      if (a !== b && b !== c && a !== c) tri.push(a, b, c);
    }
  }
  const points = new Float64Array(pts), size = points.length / 3, sides = new Map();
  for (let i = 0; i < tri.length; i += 3) for (const [a, b] of [[tri[i], tri[i + 1]], [tri[i + 1], tri[i + 2]], [tri[i + 2], tri[i]]]) {
    const k = a < b ? a * size + b : b * size + a;
    sides.set(k, (sides.get(k) || 0) + 1);
  }
  let open = 0;
  sides.forEach((n) => { if (n === 1) open++; });
  return { points, tri: new Uint32Array(tri), open: open / Math.max(1, tri.length / 3) };
}

/** Closed outlines of a solid in the plane; each is a list of [horizontal, vertical]. */
function outlines({ points, tri }, axis, level) {
  const [a, h, v] = AXES[axis], n = points.length / 3, next = new Map(), where = new Map();
  const cross = (i, j) => {
    const k = i < j ? i * n + j : j * n + i;
    if (!where.has(k)) {
      const p = points[3 * i + a], q = points[3 * j + a], t = (level - p) / (q - p);
      where.set(k, [points[3 * i + h] + t * (points[3 * j + h] - points[3 * i + h]), points[3 * i + v] + t * (points[3 * j + v] - points[3 * i + v])]);
    }
    return k;
  };
  const link = (s, t) => { const l = next.get(s); if (l) l.push(t); else next.set(s, [t]); };
  for (let i = 0; i < tri.length; i += 3) {
    const A = tri[i], B = tri[i + 1], C = tri[i + 2];
    const sa = points[3 * A + a] >= level, sb = points[3 * B + a] >= level, sc = points[3 * C + a] >= level;
    if (sa === sb && sb === sc) continue;
    const [s, t] = sa === sb ? [cross(B, C), cross(C, A)] : sb === sc ? [cross(A, B), cross(C, A)] : [cross(A, B), cross(B, C)];
    link(s, t);
    link(t, s);
  }
  const out = [], take = (k) => {
    const l = next.get(k);
    if (!l?.length) return undefined;
    const t = l.pop(), m = next.get(t);
    m.splice(m.indexOf(k), 1);
    return t;
  };
  // Open lines first, from their ends, so that they stay in one piece.
  const starts = [...next.keys()].sort((x, y) => (next.get(x).length % 2 ? 0 : 1) - (next.get(y).length % 2 ? 0 : 1));
  for (const s of starts) while (next.get(s).length) {
    const line = [where.get(s)];
    for (let k = take(s); k !== undefined; k = take(k)) line.push(where.get(k));
    if (line.length > 2) out.push(line);
  }
  return out;
}

export class Section {
  /** parts: [{ meshes, id, color, always }]; several meshes form one solid together; `always` also fills parts with holes in their surface. */
  constructor(parts, axis, side, pixels) {
    this.axis = axis;
    this.side = side;
    this.parts = [];
    this.unfilled = [];
    const [, h, v] = AXES[axis], box = new THREE.Box3();
    for (const p of parts) {
      const b = new THREE.Box3();
      p.meshes.forEach((m) => b.expandByObject(m));
      const solid = solidOf(p.meshes, b);
      if (!p.always && solid.open > 0.01) { this.unfilled.push(...p.meshes); continue; }
      const s = b.getSize(new THREE.Vector3());
      box.union(b);
      this.parts.push({ ...p, solid, box: b, volume: s.x * s.y * s.z });
    }
    if (!this.parts.length) return;
    this.parts.sort((a, b) => b.volume - a.volume);
    const lo = box.min.toArray(), hi = box.max.toArray(), pad = 0.01;
    this.h0 = lo[h] - pad;
    this.v1 = hi[v] + pad;
    this.w = hi[h] - lo[h] + 2 * pad;
    this.t = hi[v] - lo[v] + 2 * pad;
    this.k = pixels / Math.max(this.w, this.t);
    const canvas = () => { const c = document.createElement("canvas"); c.width = Math.ceil(this.w * this.k); c.height = Math.ceil(this.t * this.k); return c; };
    this.picture = canvas();
    this.ids = canvas();
    const texture = (c, exact) => {
      const t = new THREE.CanvasTexture(c);
      t.colorSpace = exact ? THREE.NoColorSpace : THREE.SRGBColorSpace;
      if (exact) t.minFilter = t.magFilter = THREE.NearestFilter;
      else t.anisotropy = 8;
      t.generateMipmaps = !exact;
      return t;
    };
    this.map = texture(this.picture, false);
    this.idMap = texture(this.ids, true);
    const geo = new THREE.BufferGeometry(), at = (x, y) => { const p = [0, 0, 0]; p[h] = x; p[v] = y; return p; };
    geo.setAttribute("position", new THREE.Float32BufferAttribute([
      ...at(this.h0, this.v1 - this.t), ...at(this.h0 + this.w, this.v1 - this.t), ...at(this.h0 + this.w, this.v1), ...at(this.h0, this.v1)], 3));
    geo.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
    geo.setIndex([0, 1, 2, 0, 2, 3]);
    this.plane = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ map: this.map, side: THREE.DoubleSide, transparent: true, alphaTest: 0.5 })); // unlit: a cut face looks the same in every view
    this.probe = new THREE.ShaderMaterial({
      side: THREE.DoubleSide, uniforms: { map: { value: this.idMap } },
      vertexShader: "varying vec3 wp; varying vec2 at; void main(){ vec4 w = modelMatrix * vec4(position,1.0); wp = w.xyz; at = uv; gl_Position = projectionMatrix * viewMatrix * w; }",
      // The third number is a check sum: blended pixels on the border between two parts belong to neither.
      fragmentShader: "uniform sampler2D map; varying vec3 wp; varying vec2 at; void main(){ vec4 c = floor(texture2D(map, at) * 255.0 + 0.5); if (c.a < 254.0) discard; float id = c.r + 256.0 * c.g; if (abs(mod(id * 37.0 + 11.0, 251.0) - c.b) > 0.5) id = 0.5; gl_FragColor = vec4(wp, id); }",
    });
  }

  draw(level) {
    if (!this.plane || this.level === level) return;
    this.level = level;
    const a = AXES[this.axis][0], pic = this.picture.getContext("2d"), ids = this.ids.getContext("2d");
    pic.clearRect(0, 0, this.picture.width, this.picture.height);
    ids.clearRect(0, 0, this.ids.width, this.ids.height);
    pic.lineJoin = "round";
    pic.lineWidth = Math.max(1, this.picture.width / 1100);
    for (const p of this.parts) {
      if (!p.meshes[0].visible || p.box.min.getComponent(a) >= level || p.box.max.getComponent(a) <= level) continue;
      const path = new Path2D();
      for (const line of outlines(p.solid, this.axis, level)) {
        line.forEach(([x, y], i) => path[i ? "lineTo" : "moveTo"]((x - this.h0) * this.k, (this.v1 - y) * this.k));
        path.closePath();
      }
      pic.fillStyle = `#${p.color.getHexString()}`;
      pic.fill(path, "evenodd");
      pic.strokeStyle = `#${p.color.clone().multiplyScalar(0.45).getHexString()}`;
      pic.stroke(path);
      ids.fillStyle = `rgb(${p.id % 256},${Math.floor(p.id / 256)},${(p.id * 37 + 11) % 251})`;
      ids.fill(path, "evenodd");
    }
    this.map.needsUpdate = this.idMap.needsUpdate = true;
    this.plane.position.setComponent(a, level + this.side * 2e-4);
  }

  dispose() {
    if (!this.plane) return;
    this.plane.geometry.dispose();
    this.plane.material.dispose();
    this.probe.dispose();
    this.map.dispose();
    this.idMap.dispose();
  }
}
