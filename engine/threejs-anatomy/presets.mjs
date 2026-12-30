// Built-in schematic organs. Axes: +x is the patient's left, +y superior, +z anterior; the default camera sits in front.
// They teach relations and names. They are not measured from a person and never carry a measured scale bar.
import * as THREE from "three";
import {
  blend, both, cone, cut, ellipsoid, grow, paint, plane, settle, solidGeometry, sphere, trim, tube, union, v,
} from "./sdf.mjs";

const C = {
  artery: 0xd42a2a, vein: 0x2f5fd0, muscle: 0xa8352f, oxy: 0xc8342c, deoxy: 0x3f63c4, fat: 0xf3d37a, bile: 0x3f9a4f, bone: 0xe9e2d0,
};

/** Tissue material. In a section the inner side is drawn in one flat colour, so a cut solid looks filled. */
export function tissue(color, opts = {}) {
  const m = new THREE.MeshPhysicalMaterial({
    color, roughness: opts.roughness ?? 0.42, metalness: 0.02, clearcoat: opts.clearcoat ?? 0.3, clearcoatRoughness: 0.4,
    transparent: (opts.opacity ?? 1) < 1, opacity: opts.opacity ?? 1, depthWrite: (opts.opacity ?? 1) >= 1,
    vertexColors: Boolean(opts.vertexColors), side: opts.doubleSide ? THREE.DoubleSide : THREE.FrontSide,
  });
  m.userData.shell = Boolean(opts.shell); // a membrane: its inside stays open in a section
  m.userData.cap = opts.cap ?? new THREE.Color(color).lerp(new THREE.Color(0xffffff), 0.28).getHex();
  return m;
}

function mesh(g, name, geometry, material, keepWhole = false) {
  const m = new THREE.Mesh(geometry, material);
  m.name = name;
  m.userData.keepWhole = keepWhole;
  g.add(m);
  return m;
}
const solid = (g, name, f, box, step, material, keepWhole) =>
  mesh(g, name, solidGeometry(f, box[0], box[1], step), material, keepWhole);

/** Closed round tube, optionally tapering. */
function vessel(g, name, pts, r, material, keepWhole = false, seg = 64) {
  const curve = new THREE.CatmullRomCurve3(pts.map((p) => v(...p)), false, "centripetal");
  const radial = 18;
  const rs = Array.isArray(r) ? r : [r, r];
  const geo = new THREE.TubeGeometry(curve, seg, 1, radial, false);
  const pos = geo.getAttribute("position");
  for (let i = 0; i <= seg; i++) {
    const t = i / seg, c = curve.getPointAt(t);
    const u = t * (rs.length - 1), a = Math.min(rs.length - 2, Math.floor(u));
    const rad = rs[a] + (rs[a + 1] - rs[a]) * (u - a);
    for (let j = 0; j <= radial; j++) {
      const k = i * (radial + 1) + j;
      pos.setXYZ(k, c.x + (pos.getX(k) - c.x) * rad, c.y + (pos.getY(k) - c.y) * rad, c.z + (pos.getZ(k) - c.z) * rad);
    }
  }
  const m = mesh(g, name, geo, material, keepWhole);
  for (const [p, rad] of [[pts[0], rs[0]], [pts[pts.length - 1], rs[rs.length - 1]]]) {
    const end = new THREE.Mesh(new THREE.SphereGeometry(rad * 0.995, 14, 10), material);
    end.name = name;
    end.userData.keepWhole = keepWhole;
    end.position.set(...p);
    g.add(end);
  }
  return m;
}

const smooth = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

/** Contraction of atria and ventricles (0 to 1) at a moment of the cardiac cycle. */
export function cardiacPhase(seconds, bpm) {
  const T = 60 / bpm;
  const t = ((seconds % T) + T) % T;
  // Systole shortens less than diastole when the heart speeds up.
  const systole = Math.min(0.5 * T, 0.33 * Math.sqrt(T / 0.83));
  const atrial = Math.min(0.12, 0.15 * T);
  const bump = (from, len) => (t > from && t < from + len ? Math.sin((Math.PI * (t - from)) / len) ** 2 : 0);
  const vStart = atrial + 0.04 * Math.min(1, T);
  const rise = smooth(vStart, vStart + systole * 0.75, t), fall = smooth(vStart + systole, vStart + systole + 0.16 * T, t);
  return {
    atria: bump(0, atrial * 1.6),
    ventricles: rise * (1 - fall),
    avOpen: 1 - smooth(vStart - 0.01, vStart + 0.03, t) + smooth(vStart + systole + 0.03, vStart + systole + 0.1, t),
    slOpen: smooth(vStart + 0.04, vStart + 0.08, t) * (1 - smooth(vStart + systole - 0.02, vStart + systole + 0.03, t)),
  };
}

function valve(g, name, centre, normal, radius, leaflets, material) {
  const holder = new THREE.Group();
  holder.position.set(...centre);
  holder.quaternion.setFromUnitVectors(v(0, 0, 1), v(...normal).normalize());
  g.add(holder);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, radius * 0.1, 10, 40), material);
  ring.name = name;
  ring.userData.keepWhole = true;
  holder.add(ring);
  const petals = [];
  for (let i = 0; i < leaflets; i++) {
    const span = (2 * Math.PI) / leaflets, geo = new THREE.BufferGeometry(), P = [], I = [], S = 14, R = 8;
    for (let a = 0; a <= S; a++) for (let b = 0; b <= R; b++) {
      const ang = -span / 2 + (span * a) / S, rad = radius * (1 - b / R);
      P.push(rad * Math.cos(ang) - radius, rad * Math.sin(ang), 0.22 * radius * Math.sin((Math.PI * b) / R));
      if (a < S && b < R) {
        const k = a * (R + 1) + b;
        I.push(k, k + 1, k + R + 1, k + 1, k + R + 2, k + R + 1);
      }
    }
    geo.setAttribute("position", new THREE.Float32BufferAttribute(P, 3));
    geo.setIndex(I);
    geo.computeVertexNormals();
    const spin = new THREE.Group(), hinge = new THREE.Group();
    spin.rotation.z = i * span + 0.3;
    hinge.position.x = radius;
    const leaf = new THREE.Mesh(geo, material);
    leaf.name = name;
    leaf.userData.keepWhole = true;
    hinge.add(leaf);
    spin.add(hinge);
    holder.add(spin);
    petals.push(hinge);
  }
  // normal points to the side that the blood comes from; the leaflets open away from it
  return (open) => petals.forEach((h) => { h.rotation.y = -open * 1.15; });
}

function buildHeart() {
  const below = (top, f) => (x, y, z) => Math.max(f(x, y, z), y - top);
  const g = new THREE.Group();
  const lvOut = (cone([0.12, -0.04, -0.1], [0.46, -0.7, 0.24], 0.41, 0.2));
  const lvCav0 = cone([0.12, 0.0, -0.1], [0.38, -0.52, 0.14], 0.22, 0.08);
  const rvBody = cone([-0.32, 0.0, 0.1], [0.26, -0.58, 0.32], 0.34, 0.17);
  const rvTract = cone([-0.2, 0.02, 0.26], [0.06, 0.42, 0.28], 0.24, 0.15);
  const rvOut = blend(0.12, rvBody, rvTract);
  const rvCav = cut(blend(0.1, grow(rvBody, -0.06), grow(rvTract, -0.06)), lvOut);
  const laOut = ellipsoid([0.1, 0.44, -0.4], [0.36, 0.25, 0.25]);
  const raOut = blend(0.12, ellipsoid([-0.52, 0.32, -0.06], [0.27, 0.36, 0.28]), cone([-0.42, 0.52, 0.12], [-0.16, 0.5, 0.26], 0.13, 0.07));
  const auricle = cone([0.38, 0.42, -0.24], [0.42, 0.34, 0.1], 0.13, 0.07); // left auricle
  const raCav = cut(grow(raOut, -0.045), grow(lvOut, 0.03));
  const laCav = cut(grow(blend(0.08, laOut, auricle), -0.045), grow(raCav, 0.045), lvOut);
  const mitralOri = cone([0.1, 0.36, -0.34], [0.14, 0.0, -0.12], 0.15, 0.15);
  const tricOri = cone([-0.5, 0.2, -0.02], [-0.3, -0.04, 0.1], 0.16, 0.16);
  const aorticOri = cone([0.1, 0.05, -0.04], [0.0, 0.42, 0.02], 0.1, 0.1);
  const pulmOri = cone([0.02, 0.36, 0.27], [0.06, 0.6, 0.22], 0.1, 0.1);
  const papAL = cone([0.46, -0.34, 0.1], [0.28, -0.18, 0.0], 0.07, 0.035);
  const papPM = cone([0.24, -0.56, -0.02], [0.18, -0.28, -0.08], 0.075, 0.035);
  const papRV = cone([0.06, -0.52, 0.34], [-0.12, -0.22, 0.24], 0.055, 0.028);
  const root = cone([0.02, 0.28, -0.0], [0.0, 0.44, 0.02], 0.15, 0.14);
  const outer = blend(0.05, lvOut, rvOut, laOut, auricle, raOut, root);
  const lvCav = lvCav0;
  const cavities = union(lvCav, rvCav, laCav, raCav, both(mitralOri, grow(union(lvOut, laOut), 0)), both(tricOri, union(rvOut, raOut)), aorticOri, pulmOri);
  const muscle = both(blend(0.03, cut(outer, cavities), both(union(papAL, papPM), lvOut), both(papRV, rvOut)), outer);

  const box = [[-0.95, -1.12, -0.8], [0.85, 0.85, 0.72]];
  const muscleMat = tissue(0xffffff, { vertexColors: true, cap: 0xc4564c, roughness: 0.45 });
  const geo = solidGeometry(muscle, box[0], box[1], 0.021);
  const epi = new THREE.Color(0xa9342e), fat = new THREE.Color(0xd9a557), left = new THREE.Color(0xb02a2a), right = new THREE.Color(0x4a5fae), atr = new THREE.Color(0x9c4038);
  paint(geo, (x, y, z) => {
    if (outer(x, y, z) < -0.02) return Math.min(rvCav(x, y, z), raCav(x, y, z), tricOri(x, y, z), pulmOri(x, y, z)) < 0.03 && Math.min(lvCav(x, y, z), laCav(x, y, z)) > 0.03 ? right : left;
    const vent = Math.min(lvOut(x, y, z), rvOut(x, y, z)), at = Math.min(laOut(x, y, z), raOut(x, y, z), auricle(x, y, z));
    const groove = Math.min(Math.abs(vent - at), Math.abs(lvOut(x, y, z) - rvOut(x, y, z)));
    const base = epi.clone().lerp(atr, smooth(-0.05, 0.05, vent - at));
    return base.lerp(fat, 0.85 * (1 - smooth(0.015, 0.075, groove)));
  });
  const wall = mesh(g, "myocardium", geo, muscleMat);

  const art = tissue(C.artery, { roughness: 0.32, cap: 0x7d1515 }), ven = tissue(C.vein, { roughness: 0.34, cap: 0x1c3a86 });
  const pv = tissue(0xc94a45, { cap: 0x7d1515 }), cor = tissue(0xe0201b, { roughness: 0.3, cap: 0x7d1515 }), cv = tissue(0xf4ead2, { doubleSide: true, roughness: 0.5 });
  const thin = tissue(0xf4ead2, { roughness: 0.6 });

  vessel(g, "aorta", [[0.01, 0.4, 0.01], [-0.09, 0.64, 0.07], [-0.08, 0.9, 0.03], [0.07, 1.04, -0.09], [0.25, 0.98, -0.3], [0.32, 0.72, -0.52], [0.31, 0.2, -0.72], [0.27, -0.95, -0.74]], [0.125, 0.125, 0.12, 0.115, 0.11, 0.1, 0.095, 0.09], art, false, 110);
  vessel(g, "brachiocephalic_trunk", [[-0.05, 0.98, 0.0], [-0.14, 1.2, 0.02], [-0.22, 1.36, 0.02]], 0.05, art);
  vessel(g, "left_common_carotid_artery", [[0.08, 1.08, -0.1], [0.09, 1.38, -0.08]], 0.036, art);
  vessel(g, "left_subclavian_artery", [[0.2, 1.04, -0.22], [0.27, 1.24, -0.24], [0.36, 1.36, -0.22]], 0.04, art);
  vessel(g, "pulmonary_trunk", [[0.05, 0.5, 0.25], [0.12, 0.68, 0.14], [0.17, 0.78, -0.06], [0.18, 0.78, -0.16]], [0.125, 0.12, 0.11, 0.1], ven);
  vessel(g, "right_pulmonary_artery", [[0.18, 0.78, -0.15], [-0.1, 0.75, -0.2], [-0.42, 0.72, -0.24], [-0.74, 0.68, -0.26]], [0.09, 0.08, 0.075, 0.065], ven);
  vessel(g, "left_pulmonary_artery", [[0.18, 0.78, -0.14], [0.42, 0.8, -0.26], [0.72, 0.74, -0.36]], [0.09, 0.08, 0.065], ven);
  vessel(g, "superior_vena_cava", [[-0.46, 1.24, 0.0], [-0.48, 0.9, -0.02], [-0.5, 0.56, -0.05]], [0.09, 0.1, 0.11], ven);
  vessel(g, "inferior_vena_cava", [[-0.44, -0.72, -0.26], [-0.46, -0.3, -0.22], [-0.5, 0.06, -0.14]], [0.11, 0.11, 0.12], ven);
  vessel(g, "left_superior_pulmonary_vein", [[0.36, 0.54, -0.46], [0.56, 0.6, -0.5], [0.78, 0.66, -0.52]], 0.058, pv);
  vessel(g, "left_inferior_pulmonary_vein", [[0.36, 0.38, -0.48], [0.56, 0.32, -0.54], [0.76, 0.24, -0.58]], 0.058, pv);
  vessel(g, "right_superior_pulmonary_vein", [[-0.18, 0.54, -0.48], [-0.5, 0.58, -0.5], [-0.82, 0.62, -0.5]], 0.058, pv);
  vessel(g, "right_inferior_pulmonary_vein", [[-0.18, 0.38, -0.5], [-0.5, 0.32, -0.54], [-0.8, 0.24, -0.56]], 0.058, pv);

  // Coronary arteries: laid in the real grooves of this heart by settling each point onto surface and groove.
  const vent = union(lvOut, rvOut), atria = union(laOut, raOut, auricle);
  const skin = grow(outer, 0.014);
  const ivg = (x, y, z) => lvOut(x, y, z) - rvOut(x, y, z), avg = (x, y, z) => vent(x, y, z) - atria(x, y, z);
  const lay = (pts, groove) => pts.map((p) => settle(p, groove ? [groove, skin] : [skin]));
  const lad = lay([[0.26, 0.2, 0.3], [0.28, 0.04, 0.38], [0.36, -0.2, 0.44], [0.42, -0.42, 0.44], [0.48, -0.62, 0.42], [0.52, -0.8, 0.34]], ivg);
  vessel(g, "left_main_coronary_artery", [[0.12, 0.4, 0.06], [0.22, 0.38, 0.14], ...lay([[0.27, 0.3, 0.2]])], 0.026, cor);
  const lmEnd = lay([[0.27, 0.3, 0.2]])[0];
  vessel(g, "left_anterior_descending_artery", [lmEnd, ...lad], [0.026, 0.024, 0.02, 0.014], cor);
  const lcx = lay([[0.46, 0.2, 0.0], [0.52, 0.16, -0.2], [0.42, 0.16, -0.46], [0.24, 0.14, -0.56]], avg);
  vessel(g, "circumflex_artery", [lmEnd, ...lcx], [0.023, 0.02, 0.015], cor);
  const rca = lay([[-0.16, 0.26, 0.36], [-0.34, 0.14, 0.38], [-0.58, -0.02, 0.26], [-0.62, -0.1, 0.04], [-0.44, -0.18, -0.22], [-0.2, -0.16, -0.42]], avg);
  vessel(g, "right_coronary_artery", [[-0.1, 0.42, 0.1], ...lay([[-0.14, 0.4, 0.3]]), ...rca], [0.026, 0.024, 0.022, 0.018], cor);
  const pda = lay([[0.02, -0.34, -0.4], [0.16, -0.5, -0.24], [0.32, -0.74, -0.02]], ivg);
  vessel(g, "posterior_interventricular_artery", [rca[rca.length - 1], ...pda], [0.018, 0.012], cor);

  const mitral = valve(g, "mitral_valve", [0.12, 0.19, -0.23], [-0.05, 0.85, -0.55], 0.145, 2, cv);
  const tricuspid = valve(g, "tricuspid_valve", [-0.41, 0.09, 0.03], [-0.55, 0.62, -0.32], 0.155, 3, cv);
  const aortic = valve(g, "aortic_valve", [0.025, 0.34, 0.0], [0.25, -0.93, -0.1], 0.1, 3, cv);
  const pulmonary = valve(g, "pulmonary_valve", [0.04, 0.47, 0.25], [-0.15, -0.95, 0.2], 0.1, 3, cv);
  for (const [tip, to] of [
    [[0.28, -0.18, 0.0], [0.2, 0.06, -0.12]], [[0.28, -0.18, 0.0], [0.1, 0.04, -0.12]], [[0.18, -0.28, -0.08], [0.06, 0.04, -0.16]],
    [[0.18, -0.28, -0.08], [0.18, 0.06, -0.18]], [[-0.12, -0.22, 0.24], [-0.32, -0.04, 0.14]], [[-0.12, -0.22, 0.24], [-0.26, -0.02, 0.06]],
  ]) vessel(g, "chordae_tendineae", [tip, to], 0.006, thin, true, 6);

  // Contraction: the wall moves inward, the cavity much more than the outside, so the wall thickens as it does in life.
  // Coronary arteries and chordae follow the same movement, so they stay attached to the muscle.
  const A = [0.13, 0.05, -0.05], D = [0.33, -0.73, 0.28], len2 = D[0] ** 2 + D[1] ** 2 + D[2] ** 2;
  const riders = new Set(["left_main_coronary_artery", "left_anterior_descending_artery", "circumflex_artery", "right_coronary_artery", "posterior_interventricular_artery", "chordae_tendineae"]);
  const movers = g.children.filter((m) => m.isMesh && (m === wall || riders.has(m.name))).map((m) => {
    const pos = m.geometry.getAttribute("position"), n = pos.count, o = m.position.clone();
    const rest = Float32Array.from(pos.array), w = new Float32Array(3 * n);
    for (let i = 0; i < n; i++) {
      const x = rest[3 * i] + o.x, y = rest[3 * i + 1] + o.y, z = rest[3 * i + 2] + o.z;
      const atrium = smooth(-0.1, 0.14, vent(x, y, z) - atria(x, y, z));
      const along = Math.min(1, Math.max(0, ((x - A[0]) * D[0] + (y - A[1]) * D[1] + (z - A[2]) * D[2]) / len2));
      w[3 * i] = (1 - atrium) * (0.045 + 0.15 * smooth(0.0, 0.14, -outer(x, y, z)));
      w[3 * i + 1] = along;
      w[3 * i + 2] = atrium * 0.07;
    }
    return { pos, rest, w, n, o };
  });
  const update = (seconds, bpm) => {
    const ph = cardiacPhase(seconds, bpm);
    for (const { pos, rest, w, n, o } of movers) {
      const out = pos.array;
      for (let i = 0; i < 3 * n; i += 3) {
        let x = rest[i] + o.x, y = rest[i + 1] + o.y, z = rest[i + 2] + o.z;
        const t = w[i + 1], kV = ph.ventricles * w[i], kA = ph.atria * w[i + 2], right = x < -0.2;
        x += kV * (A[0] + D[0] * t - x); y += kV * (A[1] + D[1] * t - y); z += kV * (A[2] + D[2] * t - z);
        y += ph.ventricles * 0.05 * t; // the base-to-apex length shortens a little
        x += kA * ((right ? -0.5 : 0.1) - x); y += kA * (0.38 - y); z += kA * ((right ? -0.05 : -0.38) - z);
        out[i] = x - o.x; out[i + 1] = y - o.y; out[i + 2] = z - o.z;
      }
      pos.needsUpdate = true;
    }
    mitral(ph.avOpen); tricuspid(ph.avOpen); aortic(ph.slOpen); pulmonary(ph.slOpen);
  };
  // Resting picture: ventricles filling, atrioventricular valves open.
  mitral(1); tricuspid(1); aortic(0); pulmonary(0);
  return {
    group: g, beat: update,
    // Where a label may point when the section has taken its usual place away: [names, shape, corners].
    regions: [
      [["left ventricle", "lv"], cut(lvCav, papAL, papPM), ...box], [["right ventricle", "rv"], below(-0.1, cut(rvCav, papRV)), ...box], [["left atrium"], laCav, ...box], [["right atrium"], raCav, ...box],
      [["interventricular septum"], below(-0.12, both(muscle, grow(lvCav, 0.16), grow(rvCav, 0.16))), ...box], [["papillary muscle", "papillary muscles"], both(union(papAL, papPM), lvCav), ...box],
    ],
    landmarks: {
      // A fourth number is the thickness that still belongs to the structure: a chamber may be named on its own outer wall.
      "left ventricle": [0.47, -0.3, 0.05, 0.42], "right ventricle": [-0.16, -0.16, 0.3, 0.3], "left atrium": [0.12, 0.46, -0.42, 0.26], "right atrium": [-0.58, 0.34, 0.0, 0.3],
      "interventricular septum": [0.05, -0.32, 0.12], "interatrial septum": [-0.24, 0.36, -0.22], apex: [0.52, -0.86, 0.28, 0.12], "left auricle": [0.42, 0.34, 0.1, 0.1],
      "papillary muscle": [0.34, -0.23, 0.03], "papillary muscles": [0.34, -0.23, 0.03],
    },
    alias: {
      "aortic arch": [0.07, 1.04, -0.09, 0.24], "ascending aorta": [-0.09, 0.72, 0.06, 0.14], "descending aorta": [0.3, 0.0, -0.73, 0.12], lad: "left_anterior_descending_artery",
      "left anterior descending": "left_anterior_descending_artery", rca: "right_coronary_artery", lcx: "circumflex_artery", "left circumflex artery": "circumflex_artery",
      svc: "superior_vena_cava", ivc: "inferior_vena_cava", "pulmonary veins": "left_superior_pulmonary_vein", lv: [0.47, -0.3, 0.05, 0.42], rv: [-0.16, -0.16, 0.3, 0.3],
      pda: "posterior_interventricular_artery", "posterior descending artery": "posterior_interventricular_artery",
    },
    cutAxis: "z",
  };
}

function buildVessel() {
  const g = new THREE.Group();
  const L = 1.15, layer = (name, r0, r1, color, cap) => {
    const mat = tissue(color, { cap, roughness: 0.55, clearcoat: 0.1 }), edge = [[r0, -L], [r1, -L], [r1, L], [r0, L], [r0, -L]];
    for (let i = 0; i < 4; i++) { // four separate faces keep the rims sharp
      mesh(g, name, new THREE.LatheGeometry([edge[i], edge[i + 1]].map(([r, y]) => new THREE.Vector2(r, y)), 128), mat).rotation.z = Math.PI / 2;
    }
  };
  layer("adventitia", 0.611, 0.7, 0xcf8f6a, 0xe0a883);
  layer("media", 0.476, 0.605, 0xa83232, 0xc04a45);
  layer("intima", 0.44, 0.47, 0xf0b7a4, 0xf6cdbd);
  // Plaque lies inside the intima, bulges into the lumen and has a lipid core under a fibrous cap.
  const inTube = (r) => (x, y, z) => Math.hypot(y, z) - r;
  const bulge = ellipsoid([0, -0.52, 0], [0.66, 0.42, 0.5]);
  const plaqueShape = both(bulge, inTube(0.437));
  solid(g, "atherosclerotic_plaque", plaqueShape, [[-0.75, -0.5, -0.5], [0.75, 0, 0.5]], 0.018, tissue(0xe8c65a, { cap: 0xf2dc8c, roughness: 0.6 }));
  solid(g, "lipid_core", both(ellipsoid([0, -0.45, 0], [0.42, 0.22, 0.3]), inTube(0.42)), [[-0.5, -0.45, -0.35], [0.5, -0.15, 0.35]], 0.018, tissue(0xc98a1e, { cap: 0xb87812 }));
  // Red cells: biconcave discs without a hole (Evans and Fung profile, 7.8 µm wide).
  const prof = [];
  const half = (q) => 0.5 * Math.sqrt(Math.max(0, 1 - q * q)) * (0.207 + 2.003 * q ** 2 - 1.123 * q ** 4);
  for (let i = 0; i <= 24; i++) prof.push(new THREE.Vector2((i / 24) * 0.085, -half(i / 24) * 0.085));
  for (let i = 23; i >= 0; i--) prof.push(new THREE.Vector2((i / 24) * 0.085, half(i / 24) * 0.085));
  const rbcGeo = new THREE.LatheGeometry(prof, 36), rbcMat = tissue(0xb3201f, { roughness: 0.35, clearcoat: 0.5 });
  const cells = [];
  for (let i = 0; i < 16; i++) {
    const c = mesh(g, "red_blood_cell", rbcGeo, rbcMat, true);
    const a = i * 2.4, r = 0.05 + 0.1 * ((i * 7) % 5) / 5;
    c.userData.flow = { x0: -L + ((i + 0.5) / 16) * 2 * L, y: 0.16 + r * Math.sin(a), z: r * 1.6 * Math.cos(a) };
    c.rotation.set(a, i * 0.8, a * 0.5);
    cells.push(c);
  }
  const flow = (seconds) => cells.forEach((c) => {
    const f = c.userData.flow, span = 2 * L;
    c.position.set((((f.x0 + seconds * 0.35 + L) % span) + span) % span - L, f.y, f.z);
  });
  flow(0);
  return {
    group: g,
    beat: (seconds, bpm) => {
      // Arterial pulse: a quick rise and a slow fall of the diameter, with no change of length.
      const T = 60 / bpm, t = (((seconds % T) + T) % T) / T;
      const wave = smooth(0, 0.16, t) * Math.exp(-3.2 * Math.max(0, t - 0.16));
      g.children.forEach((m) => { if (!m.userData.flow) m.scale.setScalar(1); });
      g.scale.set(1, 1 + 0.035 * wave, 1 + 0.035 * wave);
      flow(seconds);
    },
    landmarks: { lumen: [0.75, -0.15, 0], endothelium: [0.75, 0.44, 0], "fibrous cap": [0, -0.11, 0.05] },
    alias: { plaque: "atherosclerotic_plaque", atheroma: "atherosclerotic_plaque", "tunica media": "media", "tunica intima": "intima", "tunica adventitia": "adventitia", "red blood cells": "red_blood_cell", erythrocyte: "red_blood_cell" },
    cutAxis: "z",
  };
}

function buildBiliary() {
  const g = new THREE.Group();
  const bile = tissue(0x4aa35a, { roughness: 0.34, cap: 0x9bbf3f }), art = tissue(C.artery, { roughness: 0.3 }), portal = tissue(0x4a72d8, { roughness: 0.36 });
  const gbShape = blend(0.08, ellipsoid([-0.66, 0.02, 0.24], [0.2, 0.36, 0.19]), cone([-0.6, 0.18, 0.2], [-0.42, 0.2, 0.12], 0.13, 0.07));
  // Liver: rounded above, a thin sharp lower border, lifted upward to show the porta hepatis; gallbladder fossa on its underside.
  const body = trim(0.05, blend(0.2, ellipsoid([-0.45, 0.62, -0.1], [0.82, 0.62, 0.6]), ellipsoid([0.42, 0.56, 0.02], [0.72, 0.36, 0.38])), plane([0.12, -1, 0.2], -0.36));
  const liver = cut(body, grow(gbShape, 0.02), ellipsoid([0.12, 0.34, -0.12], [0.3, 0.22, 0.24]));
  solid(g, "liver", liver, [[-1.4, 0.2, -0.75], [1.2, 1.28, 0.6]], 0.026, tissue(0x8a3426, { cap: 0xa85243, roughness: 0.4 }));
  solid(g, "gallbladder", gbShape, [[-0.95, -0.42, 0], [-0.3, 0.42, 0.5]], 0.018, bile);
  const J = [0.12, -0.24, 0.0];
  vessel(g, "cystic_duct", [[-0.4, 0.19, 0.11], [-0.3, 0.08, 0.1], [-0.2, 0.0, 0.07], [-0.06, -0.1, 0.04], [0.06, -0.19, 0.01], J], [0.05, 0.034, 0.036, 0.034, 0.036], bile);
  vessel(g, "right_hepatic_duct", [[-0.14, 0.56, -0.12], [-0.02, 0.44, -0.06], [0.12, 0.34, -0.02]], [0.038, 0.045], bile);
  vessel(g, "left_hepatic_duct", [[0.42, 0.54, -0.1], [0.28, 0.44, -0.06], [0.12, 0.34, -0.02]], [0.038, 0.045], bile);
  vessel(g, "common_hepatic_duct", [[0.12, 0.34, -0.02], [0.12, 0.05, 0.0], J], 0.056, bile);
  vessel(g, "common_bile_duct", [J, [0.12, -0.56, -0.02], [0.08, -0.96, -0.08]], [0.062, 0.066, 0.06], bile);
  // The proper hepatic artery runs to the left of the duct; its right branch passes behind the common hepatic duct,
  // enters the hepatocystic triangle and gives the cystic artery there.
  vessel(g, "proper_hepatic_artery", [[0.34, -0.96, -0.06], [0.33, -0.5, -0.06], [0.32, 0.0, -0.08]], 0.045, art);
  vessel(g, "left_hepatic_artery", [[0.32, 0.0, -0.08], [0.38, 0.24, -0.1], [0.46, 0.5, -0.14]], 0.034, art);
  vessel(g, "right_hepatic_artery", [[0.32, 0.0, -0.08], [0.22, 0.09, -0.13], [0.1, 0.14, -0.14], [-0.04, 0.2, -0.13], [-0.14, 0.32, -0.14], [-0.24, 0.5, -0.18]], 0.034, art);
  vessel(g, "cystic_artery", [[-0.05, 0.205, -0.12], [-0.16, 0.2, -0.02], [-0.27, 0.2, 0.06], [-0.4, 0.24, 0.13], [-0.52, 0.2, 0.32]], [0.02, 0.017, 0.012], art);
  vessel(g, "portal_vein", [[0.24, -0.96, -0.34], [0.22, -0.4, -0.33], [0.2, 0.1, -0.33], [0.16, 0.36, -0.32]], [0.1, 0.1, 0.095], portal);
  return {
    group: g,
    landmarks: { "hepatocystic triangle": [-0.07, 0.06, 0.06], "liver edge": [-0.3, 0.34, 0.42], "porta hepatis": [0.12, 0.38, 0.0], fundus: [-0.68, -0.32, 0.28] },
    alias: {
      "triangle of calot": [-0.07, 0.06, 0.06], "calot triangle": [-0.07, 0.06, 0.06], "calot's triangle": [-0.07, 0.06, 0.06], chd: "common_hepatic_duct", cbd: "common_bile_duct",
      "inferior liver edge": [-0.3, 0.34, 0.42], "hepatic artery": "proper_hepatic_artery",
    },
    cutAxis: "z",
  };
}

function buildBrain() {
  const g = new THREE.Group();
  const white = 0xf3e4dc;
  const ridge = (x, y, z) => {
    // Folded pattern: winding sulci, a different one on each side of the midline
    const s = x < 0 ? 1.7 : 0;
    const a = Math.sin(14.5 * x + 3.0 * Math.sin(7.4 * y + s) + 3.0 * z), b = Math.sin(13.0 * y + 2.6 * Math.sin(8.6 * z + 2 * s) + s), c = Math.sin(14.0 * z + 2.8 * Math.sin(7.8 * x - 2.4 * y) + s);
    return Math.sqrt((a * 0.42 + b * 0.36 + c * 0.42) ** 2 + 0.002);
  };
  const callosum = tube([[0, 0.06, 0.4], [0, 0.18, 0.42], [0, 0.26, 0.3], [0, 0.3, 0.14], [0, 0.3, -0.04], [0, 0.26, -0.2], [0, 0.15, -0.31]], [0.03, 0.045, 0.042, 0.038, 0.036, 0.04, 0.055]);
  const thalami = union(...[-1, 1].map((d) => ellipsoid([d * 0.105, 0.03, -0.06], [0.085, 0.08, 0.15])));
  const stem = blend(0.05, cone([0, -0.12, -0.08], [0, -0.3, -0.04], 0.11, 0.12), ellipsoid([0, -0.42, 0.01], [0.17, 0.15, 0.14]), cone([0, -0.55, -0.06], [0, -1.0, -0.16], 0.105, 0.07));
  const inner = grow(union(callosum, thalami, stem), 0.006);
  const shape = (side) => {
    const main = ellipsoid([side * 0.13, 0.24, -0.02], [0.52, 0.56, 0.86]);
    const under = plane([0, -1, 0], 0.13); // flat base above the brainstem
    const temporal = ellipsoid([side * 0.46, -0.12, 0.13], [0.2, 0.2, 0.44]);
    const smoothShape = blend(0.05, trim(0.08, main, under), temporal);
    const sylvian = both(cone([side * 0.52, -0.02, 0.44], [side * 0.62, 0.15, -0.26], 0.045, 0.022), (x, y, z) => smoothShape(x, y, z) - 1);
    const folded = (x, y, z) => {
      const d = smoothShape(x, y, z);
      return Math.abs(d) > 0.14 ? d : d + 0.032 * (1 - smooth(0.0, 0.3, ridge(x, y, z)));
    };
    const half = (x) => 0.018 - side * x; // stops short of the midline: the longitudinal fissure
    const ventricle = tube([[side * 0.11, 0.14, 0.34], [side * 0.12, 0.19, 0.0], [side * 0.18, 0.12, -0.34]], [0.045, 0.05, 0.05]);
    return { solid: cut(both(folded, (x) => half(x)), sylvian, ventricle, inner), smoothShape, ventricle, sylvian };
  };
  for (const side of [-1, 1]) {
    const s = shape(side);
    const box = side < 0 ? [[-0.72, -0.36, -0.95], [0.03, 0.85, 0.9]] : [[-0.03, -0.36, -0.95], [0.72, 0.85, 0.9]];
    const geo = solidGeometry(s.solid, box[0], box[1], 0.0165);
    const gyr = new THREE.Color(0xe3b4a8), sul = new THREE.Color(0x9c5f5a), wm = new THREE.Color(0xb98f86), deep = new THREE.Color(0x6f7fa8);
    paint(geo, (x, y, z) => {
      if (s.ventricle(x, y, z) < 0.012) return deep;
      const d = s.smoothShape(x, y, z);
      if (Math.abs(x) < 0.03 && d < -0.05) return z > -0.33 && z < 0.41 && y < 0.27 - 1.1 * (z - 0.02) ** 2 ? wm : gyr.clone().lerp(sul, 0.6 * (1 - smooth(0.05, 0.3, ridge(x + 0.4 * side, y, z))));
      if (s.sylvian(x, y, z) < 0.02) return sul;
      return gyr.clone().lerp(sul, 1 - smooth(0.02, 0.28, ridge(x, y, z)));
    });
    const h = mesh(g, side < 0 ? "right_hemisphere" : "left_hemisphere", geo, tissue(0xffffff, { vertexColors: true, cap: 0xf0ddd2, roughness: 0.55, clearcoat: 0.15 }));
    h.userData.layer = "cortex";
    solid(g, "thalamus", ellipsoid([side * 0.105, 0.03, -0.06], [0.085, 0.08, 0.15]), side < 0 ? [[-0.22, -0.08, -0.24], [0, 0.14, 0.12]] : [[0, -0.08, -0.24], [0.22, 0.14, 0.12]], 0.014, tissue(0xc7a08d, { cap: 0xc7a08d }));
  }
  // Cerebellum: two hemispheres joined by the vermis, with horizontal folia
  const cb = blend(0.06, ellipsoid([-0.25, -0.35, -0.5], [0.31, 0.21, 0.29]), ellipsoid([0.25, -0.35, -0.5], [0.31, 0.21, 0.29]), ellipsoid([0, -0.33, -0.44], [0.13, 0.19, 0.27]));
  const cbGeo = solidGeometry((x, y, z) => cb(x, y, z) + 0.01 * Math.abs(Math.sin(38 * (y + 0.25 * z))), [-0.62, -0.62, -0.86], [0.62, -0.08, -0.14], 0.014);
  const cg = new THREE.Color(0xc98d86), cs = new THREE.Color(0x8d5552);
  paint(cbGeo, (x, y, z) => cs.clone().lerp(cg, smooth(0.05, 0.5, Math.abs(Math.sin(38 * (y + 0.25 * z))))));
  mesh(g, "cerebellum", cbGeo, tissue(0xffffff, { vertexColors: true, cap: 0xecd2ca, roughness: 0.6, clearcoat: 0.1 }));
  solid(g, "brainstem", stem, [[-0.25, -1.14, -0.32], [0.25, 0.16, 0.22]], 0.014, tissue(0xe9cdbd, { cap: 0xf4e6da, roughness: 0.5 }));
  solid(g, "corpus_callosum", callosum, [[-0.08, 0, -0.4], [0.08, 0.36, 0.5]], 0.012, tissue(white, { cap: 0xffffff }));
  // Arteries at the base: vertebrals join to form the basilar on the front of the pons; it divides into the posterior
  // cerebral arteries, which the posterior communicating arteries join to the internal carotids and the front of the circle.
  const a = tissue(C.artery, { roughness: 0.3 });
  const Y = -0.33;
  vessel(g, "basilar_artery", [[0, -0.57, 0.08], [0, -0.45, 0.175], [0, Y - 0.02, 0.16]], 0.024, a, true);
  vessel(g, "anterior_communicating_artery", [[-0.035, Y + 0.02, 0.47], [0.035, Y + 0.02, 0.47]], 0.014, a, true, 8);
  for (const s of [-1, 1]) {
    vessel(g, "vertebral_artery", [[s * 0.15, -1.0, -0.04], [s * 0.1, -0.76, 0.0], [0, -0.57, 0.08]], [0.02, 0.021], a, true);
    vessel(g, "posterior_cerebral_artery", [[0, Y - 0.02, 0.16], [s * 0.1, Y, 0.165], [s * 0.2, Y + 0.02, 0.06], [s * 0.25, Y + 0.11, -0.12], [s * 0.22, Y + 0.2, -0.4]], [0.02, 0.02, 0.017, 0.013], a, true);
    vessel(g, "posterior_communicating_artery", [[s * 0.115, Y, 0.16], [s * 0.15, Y - 0.01, 0.24], [s * 0.17, Y, 0.33]], 0.011, a, true, 16);
    vessel(g, "internal_carotid_artery", [[s * 0.2, Y - 0.34, 0.24], [s * 0.19, Y - 0.18, 0.3], [s * 0.17, Y, 0.33]], [0.032, 0.028], a, true);
    vessel(g, "middle_cerebral_artery", [[s * 0.17, Y, 0.33], [s * 0.3, Y + 0.03, 0.4], [s * 0.45, Y + 0.12, 0.5], [s * 0.6, Y + 0.24, 0.42]], [0.024, 0.021, 0.015], a, true);
    vessel(g, "anterior_cerebral_artery", [[s * 0.17, Y, 0.33], [s * 0.1, Y + 0.01, 0.42], [s * 0.035, Y + 0.02, 0.47], [s * 0.03, Y + 0.08, 0.6], [s * 0.012, Y + 0.3, 0.7]], [0.019, 0.017, 0.013], a, true);
  }
  return {
    group: g,
    landmarks: { "frontal lobe": [0.32, 0.42, 0.5, 0.35], "occipital lobe": [0.24, 0.2, -0.74, 0.3], "parietal lobe": [0.36, 0.6, -0.3, 0.3], "temporal lobe": [0.56, -0.12, 0.18, 0.2], pons: [0.09, -0.42, 0.1, 0.08], midbrain: [0, -0.18, 0.05], medulla: [0.04, -0.75, -0.06, 0.1], "lateral sulcus": [0.6, 0.04, 0.2], "lateral ventricle": [-0.1, 0.18, 0.0] },
    alias: { "circle of willis": [0.0, -0.32, 0.47], "medulla oblongata": [0.04, -0.75, -0.06, 0.1], ica: "internal_carotid_artery", mca: "middle_cerebral_artery", aca: "anterior_cerebral_artery", pca: "posterior_cerebral_artery", "sylvian fissure": [0.6, 0.04, 0.2], cerebrum: "left_hemisphere", "cerebral cortex": "left_hemisphere" },
    cutAxis: "x", mirrored: true,
  };
}

function buildKidney() {
  // A right kidney seen from in front: the hilum faces the midline (+x); vein in front, then artery, then pelvis.
  const g = new THREE.Group();
  const bean = (x, y, z) => {
    const bent = x - 0.38 * y * y - 0.02;
    const body = ellipsoid([-0.06, 0, 0], [0.5, 0.92, 0.38])(bent, y, z);
    return body;
  };
  const sinus = blend(0.08, ellipsoid([0.36, 0, 0], [0.34, 0.26, 0.17]), ellipsoid([0.08, 0, 0], [0.2, 0.5, 0.15]));
  const box = [[-0.68, -1.02, -0.46], [0.85, 1.02, 0.46]];
  solid(g, "renal_cortex", cut(bean, sinus), box, 0.02, tissue(0x9a4632, { cap: 0xc77a5a, roughness: 0.4 }));
  const med = tissue(0x7c2f2a, { cap: 0x8a3a33, roughness: 0.5 }), pel = tissue(0xeccf74, { cap: 0xf5e2a0, roughness: 0.45 });
  const calyces = [];
  for (const deg of [78, 112, 146, 180, 214, 248, 282]) {
    const t = (deg * Math.PI) / 180, dx = Math.cos(t), dy = Math.sin(t);
    // Base of the pyramid towards the cortex, papilla towards the sinus
    let r = 0.2;
    while (bean(0.02 + dx * r, dy * r, 0) < -0.12 && r < 1.2) r += 0.01;
    const tipR = Math.max(0.14, Math.min(r - 0.2, 0.2 + 0.24 * Math.abs(dy)));
    const base = [0.02 + dx * r, dy * r, 0], tip = [0.02 + dx * tipR, dy * tipR, 0];
    const pyr = both(cone(tip, base, 0.03, Math.min(0.15, 0.22 * r)), grow(bean, -0.1));
    solid(g, "renal_pyramid", pyr, [[Math.min(base[0], tip[0]) - 0.2, Math.min(base[1], tip[1]) - 0.2, -0.22], [Math.max(base[0], tip[0]) + 0.2, Math.max(base[1], tip[1]) + 0.2, 0.22]], 0.014, med);
    calyces.push(tip);
  }
  const hub = [0.24, 0, -0.04];
  for (const tip of calyces) {
    const major = [0.14, tip[1] > 0.12 ? 0.2 : tip[1] < -0.12 ? -0.2 : 0, -0.03];
    vessel(g, "calyx", [tip, [(tip[0] + major[0]) / 2, (tip[1] + major[1]) / 2, -0.02], major, hub], [0.05, 0.03, 0.045, 0.07], pel, false, 24);
  }
  vessel(g, "renal_pelvis", [[0.2, 0, -0.04], [0.42, -0.04, -0.08], [0.56, -0.18, -0.1], [0.6, -0.36, -0.1]], [0.09, 0.12, 0.075, 0.045], pel);
  vessel(g, "ureter", [[0.6, -0.36, -0.1], [0.6, -0.7, -0.08], [0.56, -1.2, -0.04]], 0.04, pel);
  const art = tissue(C.artery, { roughness: 0.3, cap: 0x7d1515 }), ven = tissue(C.vein, { roughness: 0.34, cap: 0x1c3a86 });
  vessel(g, "renal_artery", [[1.05, 0.14, -0.03], [0.76, 0.12, -0.03], [0.5, 0.11, -0.02]], [0.062, 0.055], art);
  vessel(g, "renal_vein", [[1.05, -0.02, 0.18], [0.74, -0.01, 0.17], [0.5, 0.0, 0.12]], [0.085, 0.075], ven);
  for (const y of [0.26, 0.02, -0.24]) {
    vessel(g, "renal_artery", [[0.52, 0.11, -0.02], [0.36, 0.1 + y * 0.5, 0.0], [0.16, y * 1.15, 0.04]], [0.045, 0.024], art, false, 20);
    vessel(g, "renal_vein", [[0.52, 0.0, 0.12], [0.36, y * 0.6 - 0.02, 0.1], [0.18, y * 1.2 - 0.05, 0.09]], [0.055, 0.028], ven, false, 20);
  }
  return {
    group: g,
    landmarks: { "renal cortex": [-0.47, 0.12, -0.01, 0.4], hilum: [0.52, 0.06, 0.12], "upper pole": [0.33, 0.84, 0, 0.3], "lower pole": [0.33, -0.84, 0, 0.3], "renal medulla": [-0.24, 0.0, 0.0] },
    alias: { "renal hilum": [0.52, 0.06, 0.12], cortex: [-0.47, 0.12, -0.01, 0.4], medulla: [-0.24, 0, 0], "medullary pyramid": "renal_pyramid" },
    cutAxis: "z",
  };
}

function buildLung() {
  const g = new THREE.Group();
  const air = tissue(0xe6ebf0, { roughness: 0.45, cap: 0xaab4c0 }), ring = tissue(0xbcd3e6, { roughness: 0.5 });
  const carina = [0.02, 0.24, -0.08];
  vessel(g, "trachea", [[0, 1.15, 0.02], [0.0, 0.7, -0.03], carina], 0.088, air);
  for (let i = 0; i < 9; i++) {
    // C-shaped cartilage, open at the back
    const r = mesh(g, "tracheal_cartilage", new THREE.TorusGeometry(0.09, 0.011, 8, 32, Math.PI * 1.45), ring);
    r.position.set(0.001 * i, 1.08 - i * 0.09, 0.015 - i * 0.011);
    r.rotation.set(Math.PI / 2, 0, 0);
    r.geometry.rotateZ(-Math.PI * 0.225);
  }
  // Right main bronchus: wider, shorter and steeper (about 25° from the vertical) than the left (about 45°).
  const rEnd = [-0.15, -0.02, -0.1], lEnd = [0.4, -0.08, -0.12];
  vessel(g, "right_main_bronchus", [carina, [-0.07, 0.12, -0.09], rEnd], [0.08, 0.074], air);
  vessel(g, "left_main_bronchus", [carina, [0.2, 0.08, -0.1], lEnd], [0.066, 0.058], air);
  const br = (name, pts, r) => vessel(g, name, pts, r, air, false, 24);
  br("right_upper_lobe_bronchus", [[-0.12, 0.05, -0.095], [-0.28, 0.12, -0.08], [-0.46, 0.3, -0.04]], [0.052, 0.034]);
  br("bronchus_intermedius", [rEnd, [-0.24, -0.16, -0.1]], [0.066, 0.058]);
  br("right_middle_lobe_bronchus", [[-0.24, -0.16, -0.1], [-0.38, -0.24, 0.08], [-0.5, -0.32, 0.24]], [0.042, 0.026]);
  br("right_lower_lobe_bronchus", [[-0.24, -0.16, -0.1], [-0.36, -0.38, -0.16], [-0.48, -0.62, -0.18]], [0.052, 0.028]);
  br("left_upper_lobe_bronchus", [lEnd, [0.54, 0.04, -0.02], [0.56, 0.3, 0.04]], [0.048, 0.03]);
  br("lingular_bronchus", [[0.5, 0.0, -0.05], [0.62, -0.14, 0.1], [0.68, -0.26, 0.2]], [0.034, 0.022]);
  br("left_lower_lobe_bronchus", [lEnd, [0.5, -0.32, -0.18], [0.6, -0.62, -0.2]], [0.048, 0.028]);
  for (const [a, b] of [[[-0.46, 0.3, -0.04], [-0.5, 0.55, -0.02]], [[-0.4, 0.24, -0.05], [-0.68, 0.24, 0.1]], [[-0.48, -0.62, -0.18], [-0.74, -0.7, -0.24]], [[-0.44, -0.54, -0.17], [-0.42, -0.78, 0.02]], [[0.56, 0.3, 0.04], [0.5, 0.58, 0.0]], [[0.55, 0.2, 0.02], [0.74, 0.26, 0.14]], [[0.6, -0.62, -0.2], [0.8, -0.72, -0.26]], [[0.57, -0.52, -0.19], [0.5, -0.78, -0.04]]]) br("segmental_bronchus", [a, b], [0.024, 0.014]);

  const lungShape = (s) => {
    const top = cone([s * 0.5, 0.45, -0.04], [s * 0.56, -0.5, -0.02], 0.27, 0.4);
    const deepened = blend(0.1, top, ellipsoid([s * 0.56, -0.3, -0.14], [0.38, 0.62, 0.42]));
    const dome = ellipsoid([s * 0.52, -1.22, 0.04], [0.56, 0.5, 0.56]); // diaphragm pushes the base up
    const medial = both((x) => 0.17 - s * x, (x, y) => y - 2);
    const root = ellipsoid([s * 0.14, -0.05, -0.08], [0.17, 0.3, 0.22]);
    const heart = s > 0 ? ellipsoid([0.2, -0.45, 0.24], [0.36, 0.4, 0.36]) : ellipsoid([-0.1, -0.4, 0.22], [0.2, 0.34, 0.3]); // cardiac notch on the left
    return cut(both(deepened, medial), dome, heart, root);
  };
  // Oblique fissure: from high at the back to low at the front; horizontal fissure only on the right.
  const oblique = plane([0, 0.62, 0.78], -0.11), horizontal = plane([0, 1, 0], 0.02), gap = 0.012;
  const inv = (f) => (x, y, z) => -f(x, y, z);
  const lobes = [
    ["right_superior_lobe", -1, [inv(oblique), inv(horizontal)], 0xe39a9a], ["right_middle_lobe", -1, [inv(oblique), horizontal], 0xe8b48c], ["right_inferior_lobe", -1, [oblique], 0xcf8296],
    ["left_superior_lobe", 1, [inv(oblique)], 0xe39a9a], ["left_inferior_lobe", 1, [oblique], 0xcf8296],
  ];
  for (const [name, s, sides, color] of lobes) {
    const f = both(lungShape(s), ...sides.map((p) => grow(p, -gap)));
    solid(g, name, f, s < 0 ? [[-1.05, -1.0, -0.62], [-0.08, 0.8, 0.52]] : [[0.08, -1.0, -0.62], [1.05, 0.8, 0.52]], 0.026, tissue(color, { opacity: 0.42, roughness: 0.55, clearcoat: 0.1, cap: color }));
  }
  return {
    group: g,
    landmarks: { carina: [0.02, 0.2, -0.02], "oblique fissure": [-0.8, -0.24, 0.05], "horizontal fissure": [-0.76, 0.02, 0.3], "cardiac notch": [0.42, -0.42, 0.3], apex: [-0.5, 0.72, -0.04] },
    alias: { "right upper lobe": "right_superior_lobe", "right middle lobe": "right_middle_lobe", "right lower lobe": "right_inferior_lobe", "left upper lobe": "left_superior_lobe", "left lower lobe": "left_inferior_lobe", "right bronchus": "right_main_bronchus", "left bronchus": "left_main_bronchus" },
    cutAxis: "z",
  };
}

function buildSynapse() {
  const g = new THREE.Group();
  const bouton = both(blend(0.16, ellipsoid([0, 0.5, 0], [0.66, 0.46, 0.56]), cone([0, 0.85, 0], [0.05, 1.45, 0], 0.17, 0.15)), plane([0, -1, 0], -0.09));
  solid(g, "presynaptic_membrane", bouton, [[-0.75, 0.0, -0.65], [0.75, 1.65, 0.65]], 0.02, tissue(0x58b4ea, { opacity: 0.38, shell: true, cap: 0x9bd6f7, clearcoat: 0.5 }));
  const spine = blend(0.1, both(ellipsoid([0, -0.42, 0], [0.64, 0.34, 0.54]), plane([0, 1, 0], -0.12)), cone([0, -0.6, 0], [0, -1.2, 0], 0.2, 0.17));
  solid(g, "postsynaptic_membrane", spine, [[-0.72, -1.42, -0.62], [0.72, 0.0, 0.62]], 0.022, tissue(0x7f86d8, { cap: 0xa9aeea }));
  mesh(g, "postsynaptic_density", new THREE.CylinderGeometry(0.4, 0.4, 0.03, 48), tissue(0x4c4fa8)).position.set(0, -0.14, 0);
  const ves = tissue(0xf2a93b, { roughness: 0.35, cap: 0xffe1a8 }), nt = tissue(0xffe066, { roughness: 0.4 });
  const spots = [[-0.3, 0.2, 0.1], [0, 0.19, 0.16], [0.3, 0.2, 0.06], [-0.18, 0.36, -0.12], [0.14, 0.36, -0.08], [-0.38, 0.42, 0.08], [0.38, 0.44, 0.12], [0.0, 0.52, 0.12], [-0.2, 0.6, 0.0], [0.24, 0.62, -0.06], [0.02, 0.74, 0.04]];
  spots.forEach(([x, y, z]) => mesh(g, "synaptic_vesicle", new THREE.SphereGeometry(0.075, 24, 18), ves, true).position.set(x, y, z));
  const mit = mesh(g, "mitochondrion", new THREE.CapsuleGeometry(0.08, 0.24, 8, 20), tissue(0xd9663f), true);
  mit.position.set(0.32, 0.78, -0.1); mit.rotation.z = 0.7;
  // Transmitter in the cleft, below the vesicles that are docked at the active zone
  for (let i = 0; i < 34; i++) {
    const a = i * 2.39996, r = 0.4 * Math.sqrt((i + 0.5) / 34);
    mesh(g, "neurotransmitter", new THREE.SphereGeometry(0.014, 12, 8), nt, true).position.set(r * Math.cos(a), 0.05 - 0.1 * ((i * 5) % 9) / 9, r * Math.sin(a));
  }
  const rec = tissue(0x35b36a, { roughness: 0.4 });
  for (let i = 0; i < 9; i++) {
    const a = (i / 8) * Math.PI * 2, r = i === 8 ? 0 : 0.27;
    for (const d of [-0.022, 0.022]) mesh(g, "receptor", new THREE.CapsuleGeometry(0.02, 0.09, 6, 12), rec, true).position.set(r * Math.cos(a) + d, -0.13, r * Math.sin(a));
  }
  return {
    group: g,
    landmarks: { "synaptic cleft": [0.36, 0.0, 0.2], "active zone": [0.1, 0.1, 0.3], axon: [0.03, 1.2, 0.14] },
    alias: { "presynaptic terminal": "presynaptic_membrane", bouton: "presynaptic_membrane", "axon terminal": "presynaptic_membrane", "dendritic spine": "postsynaptic_membrane", "postsynaptic receptor": "receptor", "postsynaptic receptors": "receptor", receptors: "receptor", "synaptic vesicles": "synaptic_vesicle", vesicle: "synaptic_vesicle", vesicles: "synaptic_vesicle" },
    cutAxis: "z",
  };
}

function buildCell() {
  const g = new THREE.Group();
  const body = (x, y, z) => ellipsoid([0, 0, 0], [1, 0.9, 0.86])(x, y, z) + 0.012 * Math.sin(6 * x + 2) * Math.sin(7 * y) * Math.sin(5 * z);
  solid(g, "cell_membrane", body, [[-1.08, -1, -0.95], [1.08, 1, 0.95]], 0.036, tissue(0x49a9dc, { opacity: 0.3, shell: true, cap: 0x9bd6f7, clearcoat: 0.5 }));
  const nuc = sphere([-0.12, 0.06, 0], 0.37);
  solid(g, "nucleus", nuc, [[-0.55, -0.36, -0.42], [0.3, 0.5, 0.42]], 0.02, tissue(0x7a74d6, { opacity: 0.6, shell: true, cap: 0xb7b3f0 }));
  mesh(g, "nucleolus", new THREE.SphereGeometry(0.11, 28, 20), tissue(0x3f3a93), true).position.set(-0.08, 0.1, -0.02);
  const mito = tissue(0xd9663f), er = tissue(0xc48bd0, { doubleSide: true }), gol = tissue(0xe0b04a);
  for (const [x, y, z, r] of [[0.52, 0.36, -0.06, 0.6], [-0.5, -0.48, 0.02, -0.5], [0.34, -0.56, -0.2, 0.9], [0.1, 0.62, 0.22, 1.5]]) {
    const m = mesh(g, "mitochondrion", new THREE.CapsuleGeometry(0.075, 0.2, 8, 20), mito, true);
    m.position.set(x, y, z); m.rotation.z = r;
  }
  for (let i = 0; i < 3; i++) {
    const e = mesh(g, "endoplasmic_reticulum", new THREE.SphereGeometry(0.43 + i * 0.05, 48, 32, 5.3, 1.9, 1.0 + 0.08 * i, 1.35 - 0.16 * i), er, true);
    e.position.set(-0.12, 0.06, 0);
  }
  for (let i = 0; i < 4; i++) {
    const p = mesh(g, "golgi_apparatus", new THREE.TorusGeometry(0.17 + i * 0.045, 0.014, 8, 36, 1.7), gol, true);
    p.position.set(0.3, -0.18, -0.04); p.rotation.z = -0.85; p.scale.z = 5;
  }
  return { group: g, landmarks: { cytoplasm: [0.62, 0.0, 0.3] }, alias: { "plasma membrane": "cell_membrane", mitochondria: "mitochondrion", "golgi": "golgi_apparatus", er: "endoplasmic_reticulum" }, cutAxis: "z" };
}

export const PRESETS = {
  heart: buildHeart, vessel: buildVessel, biliary: buildBiliary, brain: buildBrain, kidney: buildKidney, lung: buildLung, synapse: buildSynapse, cell: buildCell,
};
