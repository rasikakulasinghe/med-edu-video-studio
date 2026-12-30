// Small solid-modelling kit: shapes are signed distance functions (negative inside), so walls, chambers and
// openings can be added and cut away exactly, then turned into one closed mesh that also looks right in section.
import * as THREE from "three";

export const v = (x, y, z) => new THREE.Vector3(x, y, z);
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));

export const sphere = (c, r) => (x, y, z) => Math.hypot(x - c[0], y - c[1], z - c[2]) - r;

export const ellipsoid = (c, r) => (x, y, z) => {
  const px = x - c[0], py = y - c[1], pz = z - c[2];
  const k0 = Math.hypot(px / r[0], py / r[1], pz / r[2]);
  const k1 = Math.hypot(px / (r[0] * r[0]), py / (r[1] * r[1]), pz / (r[2] * r[2]));
  return k1 < 1e-9 ? -Math.min(...r) : (k0 * (k0 - 1)) / k1;
};

/** Capsule whose radius changes from ra at a to rb at b. */
export const cone = (a, b, ra, rb) => {
  const bx = b[0] - a[0], by = b[1] - a[1], bz = b[2] - a[2];
  const len2 = bx * bx + by * by + bz * bz || 1e-9;
  return (x, y, z) => {
    const px = x - a[0], py = y - a[1], pz = z - a[2];
    const t = clamp((px * bx + py * by + pz * bz) / len2, 0, 1);
    return Math.hypot(px - bx * t, py - by * t, pz - bz * t) - (ra + (rb - ra) * t);
  };
};

export const union = (...f) => (x, y, z) => {
  let d = Infinity;
  for (const g of f) d = Math.min(d, g(x, y, z));
  return d;
};
/** Union with a rounded join of size k. */
export const blend = (k, ...f) => (x, y, z) => {
  let d = f[0](x, y, z);
  for (let i = 1; i < f.length; i++) {
    const e = f[i](x, y, z);
    const h = clamp(0.5 + (0.5 * (e - d)) / k, 0, 1);
    d = e + (d - e) * h - k * h * (1 - h);
  }
  return d;
};
export const both = (...f) => (x, y, z) => {
  let d = -Infinity;
  for (const g of f) d = Math.max(d, g(x, y, z));
  return d;
};
export const cut = (a, ...bs) => (x, y, z) => {
  let d = a(x, y, z);
  for (const b of bs) d = Math.max(d, -b(x, y, z));
  return d;
};
/** Intersection with a rounded edge of size k. */
export const trim = (k, ...f) => {
  const g = blend(k, ...f.map((h) => (x, y, z) => -h(x, y, z)));
  return (x, y, z) => -g(x, y, z);
};
/** Grow (positive) or shrink (negative) a shape. */
export const grow = (f, r) => (x, y, z) => f(x, y, z) - r;
/** Half-space: everything on the side that the normal points away from. */
export const plane = (n, c) => {
  const l = Math.hypot(...n);
  return (x, y, z) => (n[0] * x + n[1] * y + n[2] * z) / l - c;
};
export const tube = (pts, r) => {
  const rs = Array.isArray(r) ? r : pts.map(() => r);
  return union(...pts.slice(1).map((p, i) => cone(pts[i], p, rs[i], rs[i + 1])));
};

const gradient = (f, x, y, z, e = 0.002) => [
  f(x + e, y, z) - f(x - e, y, z), f(x, y + e, z) - f(x, y - e, z), f(x, y, z + e) - f(x, y, z - e),
].map((g) => g / (2 * e));

/** Move a point onto the surfaces f = 0 of all given functions (used to lay vessels in a groove). */
export function settle(p, fs, steps = 40) {
  const q = [...p];
  for (let i = 0; i < steps; i++) {
    for (const f of fs) {
      const g = gradient(f, ...q);
      const len2 = g[0] ** 2 + g[1] ** 2 + g[2] ** 2;
      if (len2 < 1e-6) continue;
      const k = (0.7 * f(...q)) / Math.max(len2, 0.2);
      for (let a = 0; a < 3; a++) q[a] -= k * g[a];
    }
  }
  return q;
}

/** Turn a shape into a closed triangle mesh (naive surface nets). */
export function solidGeometry(f, min, max, step) {
  const n = [0, 1, 2].map((i) => Math.ceil((max[i] - min[i]) / step) + 2);
  const [nx, ny, nz] = n;
  const at = (i, j, k) => i + nx * (j + ny * k);
  const val = new Float32Array(nx * ny * nz);
  const pos = (i, a) => min[a] + (i - 0.5) * step;
  // Blocks that are far from the surface are filled without evaluating every point.
  const B = 4, reach = B * step * 0.87 * 1.7;
  for (let k0 = 0; k0 < nz; k0 += B) for (let j0 = 0; j0 < ny; j0 += B) for (let i0 = 0; i0 < nx; i0 += B) {
    const c = f(pos(i0 + B / 2, 0), pos(j0 + B / 2, 1), pos(k0 + B / 2, 2));
    const far = Math.abs(c) > reach;
    for (let k = k0; k < Math.min(nz, k0 + B); k++) for (let j = j0; j < Math.min(ny, j0 + B); j++) for (let i = i0; i < Math.min(nx, i0 + B); i++) {
      val[at(i, j, k)] = far ? c : f(pos(i, 0), pos(j, 1), pos(k, 2));
    }
  }
  const vert = new Int32Array(nx * ny * nz).fill(-1);
  const P = [];
  const corners = [];
  for (let c = 0; c < 8; c++) corners.push([c & 1, (c >> 1) & 1, (c >> 2) & 1]);
  for (let k = 0; k < nz - 1; k++) for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    let mask = 0;
    const d = [];
    for (let c = 0; c < 8; c++) {
      d[c] = val[at(i + corners[c][0], j + corners[c][1], k + corners[c][2])];
      if (d[c] < 0) mask |= 1 << c;
    }
    if (mask === 0 || mask === 255) continue;
    let sx = 0, sy = 0, sz = 0, m = 0;
    for (let a = 0; a < 8; a++) for (const bit of [1, 2, 4]) {
      if (a & bit) continue;
      const b = a | bit;
      if ((d[a] < 0) === (d[b] < 0)) continue;
      const t = d[a] / (d[a] - d[b]);
      sx += corners[a][0] + t * (corners[b][0] - corners[a][0]);
      sy += corners[a][1] + t * (corners[b][1] - corners[a][1]);
      sz += corners[a][2] + t * (corners[b][2] - corners[a][2]);
      m++;
    }
    vert[at(i, j, k)] = P.length / 3;
    P.push(pos(i, 0) + (sx / m) * step, pos(j, 1) + (sy / m) * step, pos(k, 2) + (sz / m) * step);
  }
  const idx = [];
  const quad = (a, b, c, d, flip) => (flip ? idx.push(a, c, b, a, d, c) : idx.push(a, b, c, a, c, d));
  for (let k = 1; k < nz - 1; k++) for (let j = 1; j < ny - 1; j++) for (let i = 1; i < nx - 1; i++) {
    const s = val[at(i, j, k)] < 0;
    if (s !== val[at(i + 1, j, k)] < 0) quad(vert[at(i, j - 1, k - 1)], vert[at(i, j, k - 1)], vert[at(i, j, k)], vert[at(i, j - 1, k)], !s);
    if (s !== val[at(i, j + 1, k)] < 0) quad(vert[at(i - 1, j, k - 1)], vert[at(i - 1, j, k)], vert[at(i, j, k)], vert[at(i, j, k - 1)], !s);
    if (s !== val[at(i, j, k + 1)] < 0) quad(vert[at(i - 1, j - 1, k)], vert[at(i, j - 1, k)], vert[at(i, j, k)], vert[at(i - 1, j, k)], !s);
  }
  const N = new Float32Array(P.length);
  for (let i = 0; i < P.length; i += 3) {
    const g = gradient(f, P[i], P[i + 1], P[i + 2], step * 0.5);
    const l = Math.hypot(...g) || 1;
    N[i] = g[0] / l; N[i + 1] = g[1] / l; N[i + 2] = g[2] / l;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(P), 3));
  geo.setAttribute("normal", new THREE.BufferAttribute(N, 3));
  geo.setIndex(idx);
  return geo;
}

/** Colour every vertex with fn(x, y, z) -> THREE.Color (linear). */
export function paint(geo, fn) {
  const p = geo.getAttribute("position");
  const col = new Float32Array(p.count * 3);
  for (let i = 0; i < p.count; i++) {
    const c = fn(p.getX(i), p.getY(i), p.getZ(i));
    col[3 * i] = c.r; col[3 * i + 1] = c.g; col[3 * i + 2] = c.b;
  }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  return geo;
}
