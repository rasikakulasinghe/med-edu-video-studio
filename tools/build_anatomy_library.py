#!/usr/bin/env python3
"""Builds assets/anatomy/<organ>/ from the open source files. Only needed to add or change a model.

    pip install numpy scipy fast-simplification
    python3 tools/build_anatomy_library.py --sources <folder> [--only heart,brain]

<folder> holds the files as published:
- HuBMAP CCF 3D Reference Object Library v1.2 (https://hubmapconsortium.github.io/ccf-releases/v1.2/models/):
  VH_F_Heart, VH_F_Blood_Vasculature, VH_F_Lung, VH_M_Kidney_L, VH_M_Ureter_L, VH_M_Blood_Vasculature, Allen_F_Brain (.glb)
- BodyParts3D (https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html), "partof" set:
  bp.zip (the OBJ files), partof_element_parts.txt, partof_parts_list_e.txt

Output axes: +x patient's left, +y superior, +z anterior. Unit: mm.
A rebuilt model whose shape changed must be reviewed again: the review is tied to the file's checksum.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import struct
import zipfile
from pathlib import Path

import fast_simplification
import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "anatomy"
CC_BY = {"name": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"}
HUBMAP = {
    "title": "HuBMAP CCF 3D Reference Object Library", "version": "v1.2",
    "url": "https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html",
    "origin": "Visible Human Project (US National Library of Medicine), female donor",
}
BP3D = {
    "title": "BodyParts3D", "version": "4.0, part-of set",
    "url": "https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html",
    "origin": "Adult male reference body (whole-body MRI, completed by medical illustrators)",
}
HUB_CREDIT = "3D model: HuBMAP CCF Reference Library (Visible Human Project), CC BY 4.0, adapted"
HUB_CITE = "Browne K, et al. HuBMAP CCF 3D Reference Object Library."

ART, VEIN, PORTAL = "#b8261f", "#3a55a8", "#6a4a9c"
MYO, ATR, VALVE, PAP = "#9c3f35", "#b0605a", "#e8dcc0", "#b5564a"
BILE, LIVER, GUT, PANC = "#4f8f3f", "#7d352b", "#d79a86", "#d9b27a"
CORTEX, WHITE, DEEP, STEM, CSF, CBL, TRACT = "#c99a8d", "#ede3d6", "#a8776f", "#d9b9a4", "#5c93c9", "#bf8b80", "#e6d3b8"


# --- Reading -----------------------------------------------------------------------------------------------------

def read_glb(path: Path) -> list[tuple[str, np.ndarray, np.ndarray]]:
    raw = path.read_bytes()
    size = struct.unpack("<I", raw[12:16])[0]
    doc, body = json.loads(raw[20:20 + size]), raw[28 + size:]
    parent = {c: i for i, n in enumerate(doc["nodes"]) for c in n.get("children", [])}

    def matrix(n: dict) -> np.ndarray:
        if "matrix" in n:
            return np.array(n["matrix"], float).reshape(4, 4).T
        x, y, z, w = n.get("rotation", [0, 0, 0, 1])
        m = np.eye(4)
        m[:3, :3] = np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(n.get("scale", [1] * 3))
        m[:3, 3] = n.get("translation", [0] * 3)
        return m

    def accessor(i: int) -> np.ndarray:
        a = doc["accessors"][i]
        view = doc["bufferViews"][a["bufferView"]]
        start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        kind = np.dtype({5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "u1"}[a["componentType"]])
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        step = view.get("byteStride") or kind.itemsize * width
        if step != kind.itemsize * width:
            return np.stack([np.frombuffer(body, kind, width, start + q * step) for q in range(a["count"])])
        return np.frombuffer(body, kind, a["count"] * width, start).reshape(-1, width)

    out = []
    for i, n in enumerate(doc["nodes"]):
        if "mesh" not in n:
            continue
        m, p = matrix(n), i
        while p in parent:
            p = parent[p]
            m = matrix(doc["nodes"][p]) @ m
        for prim in doc["meshes"][n["mesh"]]["primitives"]:
            v = accessor(prim["attributes"]["POSITION"]).astype(float) @ m[:3, :3].T + m[:3, 3]
            f = accessor(prim["indices"]).astype(np.int64).reshape(-1, 3)
            out.append((n["name"], v * 1000, f[:, ::-1] if np.linalg.det(m[:3, :3]) < 0 else f))
    return out


class BodyParts:
    def __init__(self, folder: Path) -> None:
        self.zip = zipfile.ZipFile(folder / "bp.zip")
        self.paths = {m.group(1): n for n in self.zip.namelist() if (m := re.search(r"(FJ\w+)\.obj$", n))}
        self.elements: dict[str, list[str]] = collections.defaultdict(list)
        for line in (folder / "partof_element_parts.txt").read_text(encoding="utf-8").splitlines():
            c = line.split("\t")
            if c[-1] in self.paths:
                self.elements[c[0]].append(c[-1])

    def of(self, *concepts: str) -> list[tuple[str, np.ndarray, np.ndarray]]:
        out = []
        for fid in dict.fromkeys(i for c in concepts for i in self.elements[c]):
            text = self.zip.read(self.paths[fid]).decode("latin1")
            name = re.search(r"English name : (.*)", text).group(1).strip()
            v, f = [], []
            for line in text.splitlines():
                if line.startswith("v "):
                    x, y, z = map(float, line.split()[1:4])
                    v.append((x, z, -y))
                elif line.startswith("f "):
                    i = [int(p.split("/")[0]) - 1 for p in line.split()[1:]]
                    f += [(i[0], i[k], i[k + 1]) for k in range(1, len(i) - 1)]
            v, f = np.array(v), np.array(f)
            out.append((name, v, outward(v, f)))
        return out


# --- Geometry ----------------------------------------------------------------------------------------------------

def weld(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    _, first, back = np.unique(np.round(v, 4), axis=0, return_index=True, return_inverse=True)
    f = back.reshape(-1)[f]
    return v[first], f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]


def compact(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    used, back = np.unique(f, return_inverse=True)
    return v[used], back.reshape(-1, 3)


def join(meshes: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    vs, fs, n = [], [], 0
    for v, f in meshes:
        vs.append(v)
        fs.append(f + n)
        n += len(v)
    return np.vstack(vs), np.vstack(fs)


def keep_above(v: np.ndarray, f: np.ndarray, level: float, below: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """The part of a closed surface above (or below) a height, with its open end closed."""
    v, f = weld(v, f)
    side = v[:, 1] < level if below else v[:, 1] >= level
    f = f[side[f].any(axis=1)]
    v = v.copy()
    v[~side, 1] = level
    v, f = compact(v, f)
    v, f = weld(v, f)
    edges = collections.Counter(map(tuple, np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1).tolist()))
    rim = [(a, b) for tri in f.tolist() for a, b in zip(tri, tri[1:] + tri[:1])
           if edges[(min(a, b), max(a, b))] == 1 and abs(v[a, 1] - level) < 1e-6 and abs(v[b, 1] - level) < 1e-6]
    if rim:
        ring = np.unique(rim)
        v = np.vstack([v, v[ring].mean(axis=0)])
        f = np.vstack([f, [(b, a, len(v) - 1) for a, b in rim]])
    return v, f


def close_holes(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A solid that the source left open, for example where a bronchus enters a lung segment, gets a lid."""
    v, f = weld(v, f)
    sides = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, back, count = np.unique(np.sort(sides, axis=1), axis=0, return_inverse=True, return_counts=True)
    after = {int(b): int(a) for a, b in sides[count[back.reshape(-1)] == 1]}  # turned round, so the lid faces outward
    lids, centres = [], []
    while after:
        first, k = next(iter(after.items()))
        del after[first]
        ring = [first]
        while k != first and k in after:
            ring.append(k)
            k = after.pop(k)
        if len(ring) > 2:
            c = len(v) + len(centres)
            centres.append(v[ring].mean(axis=0))
            lids += [(a, b, c) for a, b in zip(ring, ring[1:] + ring[:1])]
    return (np.vstack([v, centres]), np.vstack([f, lids])) if lids else (v, f)


def lighten(v: np.ndarray, f: np.ndarray, ratio: float) -> tuple[np.ndarray, np.ndarray]:
    v, f = weld(v, f)
    if ratio < 1 and len(f) > 600:
        v, f = fast_simplification.simplify(v.astype("f4"), f.astype("i4"), target_reduction=1 - ratio, agg=7)
        v, f = compact(np.asarray(v, float), np.asarray(f, np.int64))
    return v, f


def outward(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Faces of a closed surface turned so that the enclosed volume is positive."""
    v = v - v.mean(axis=0)
    volume = np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum()
    return f[:, ::-1] if volume < 0 else f


# --- Writing -----------------------------------------------------------------------------------------------------

def linear(hexa: str) -> list[float]:
    c = [int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [round(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4, 5) for x in c]


def write_glb(path: Path, parts: list[dict], groups: dict[str, str | None], credit: str) -> None:
    """16-bit positions and 8-bit normals (KHR_mesh_quantization); groups become parent nodes."""
    body = bytearray()
    accessors, views, meshes, nodes, materials = [], [], [], [], []
    colours: dict[str, int] = {}

    def add(a: np.ndarray, kind: str, component: int, **extra: object) -> int:
        while len(body) % 4:
            body.append(0)
        view = {"buffer": 0, "byteOffset": len(body), "byteLength": a.nbytes}
        if kind == "VEC3":
            view["byteStride"] = a.shape[1] * a.itemsize
        views.append(view)
        accessors.append({"bufferView": len(views) - 1, "componentType": component, "count": len(a), "type": kind, **extra})
        body.extend(a.tobytes())
        return len(accessors) - 1

    index: dict[str, int] = {}
    for g in groups:
        index[g] = len(nodes)
        nodes.append({"name": g, "children": []})
    tops: list[int] = []
    # One grid for the whole model, so that points shared by two parts stay together.
    everything = np.vstack([p["v"] for p in parts])
    lo, span = everything.min(axis=0), float(np.ptp(everything, axis=0).max())
    normals: dict[str, dict[tuple, np.ndarray]] = collections.defaultdict(lambda: collections.defaultdict(lambda: np.zeros(3)))
    for p in parts:
        v, f = p["v"], p["f"]
        n = np.zeros_like(v)
        face = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        for k in range(3):
            np.add.at(n, f[:, k], face)
        p["n"], p["at"] = n, [tuple(x) for x in np.round(v, 3).tolist()]
        for at, x in zip(p["at"], n):
            normals[p["solid"]][at] += x
    for p in parts:
        v, f = p["v"], p["f"]
        n = np.array([normals[p["solid"]][at] for at in p["at"]])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-20
        q = np.zeros((len(v), 4), "<u2")
        q[:, :3] = np.round((v - lo) / span * 65535)
        qn = np.zeros((len(v), 4), "i1")
        qn[:, :3] = np.round(n * 127)
        pos = add(q, "VEC3", 5123, normalized=True, min=q[:, :3].min(axis=0).tolist(), max=q[:, :3].max(axis=0).tolist())
        nor = add(qn, "VEC3", 5120, normalized=True)
        small = len(v) < 65535
        idx = add(f.astype("<u2" if small else "<u4").reshape(-1, 1), "SCALAR", 5123 if small else 5125)
        # Only the outside of a closed part can be seen; an open one also shows its inside.
        sides = np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
        is_open = bool((np.unique(sides, axis=0, return_counts=True)[1] == 1).any())
        look = p["colour"] + (" open" if is_open else "")
        if look not in colours:
            colours[look] = len(materials)
            materials.append({"name": look, "doubleSided": is_open, "pbrMetallicRoughness": {
                "baseColorFactor": [*linear(p["colour"]), 1], "metallicFactor": 0, "roughnessFactor": 0.5}})
        meshes.append({"name": p["name"], "primitives": [{
            "attributes": {"POSITION": pos, "NORMAL": nor}, "indices": idx, "material": colours[look]}]})
        nodes.append({"name": p["name"], "mesh": len(meshes) - 1, "translation": [round(float(x), 5) for x in lo], "scale": [span] * 3})
        (nodes[index[p["group"]]]["children"] if p.get("group") else tops).append(len(nodes) - 1)
    for g, up in groups.items():
        (nodes[index[up]]["children"] if up else tops).append(index[g])
    while len(body) % 4:
        body.append(0)
    doc = {
        "asset": {"version": "2.0", "generator": "med-edu-video-studio build_anatomy_library.py", "copyright": credit},
        "extensionsUsed": ["KHR_mesh_quantization"], "extensionsRequired": ["KHR_mesh_quantization"],
        "scene": 0, "scenes": [{"nodes": tops}], "nodes": nodes, "meshes": meshes, "materials": materials,
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(body)}],
    }
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(body)) + struct.pack("<II", len(text), 0x4E4F534A)
                     + text + struct.pack("<II", len(body), 0x004E4942) + bytes(body))


class Model:
    def __init__(self, organ: str, title: str, source: dict, credit: str, citation: str) -> None:
        self.info = {"id": organ, "title": title, "file": "model.glb", "units": "mm", "source": source, "licence": CC_BY,
                     "credit": credit, "citation": citation}
        self.parts: dict[str, dict] = {}
        self.groups: dict[str, str | None] = {}
        self.synonyms: dict[str, list[str]] = collections.defaultdict(list)
        self.landmarks: dict[str, list[float]] = {}
        self.changes: list[str] = []
        self.missing: list[str] = []
        self.solids: list[str] = []  # groups whose parts share one closed surface: kept exact and filled together in a section

    def group(self, name: str, up: str | None = None, *also: str) -> str:
        self.groups.setdefault(name, up)
        self.synonyms[name] += also
        return name

    def add(self, name: str, colour: str, v: np.ndarray, f: np.ndarray, *also: str, group: str | None = None) -> None:
        if name in self.parts:  # pieces of one structure
            old = self.parts[name]
            old["v"], old["f"] = join([(old["v"], old["f"]), (v, f)])
        else:
            self.parts[name] = {"name": name, "colour": colour, "group": group, "v": v, "f": f}
        self.synonyms[name] += also

    def points(self, name: str) -> np.ndarray:
        """All corner points of a structure or a group."""
        inside = {name}
        for g, up in self.groups.items():
            if up in inside:
                inside.add(g)
        return np.vstack([p["v"] for p in self.parts.values() if p["name"] in inside or p["group"] in inside])

    def middle(self, name: str) -> list[float]:
        p = self.points(name)
        return ((p.min(axis=0) + p.max(axis=0)) / 2).round(2).tolist()

    def between(self, a: str, b: str, toward: tuple[float, float, float], gap: float = 1.5) -> list[float]:
        """A point on the border of two structures, as far as possible in one direction."""
        pa = self.points(a)
        d, _ = cKDTree(self.points(b)).query(pa)
        near = pa[d < max(gap, np.sort(d)[40])]
        score = near @ np.array(toward)
        return [*near[score.argmax()].round(2).tolist(), 0.12]  # the last number: how deep in a groove it may lie and still count as visible

    def save(self, ratio: float, codes: dict[str, str], section: dict, both_sides: bool = False) -> None:
        folder = OUT / self.info["id"]
        folder.mkdir(parents=True, exist_ok=True)
        for p in self.parts.values():
            p["solid"] = next((s for s in self.solids if p["group"] == s or self.groups.get(p["group"] or "") == s), p["name"])
            p["v"], p["f"] = lighten(p["v"], p["f"], ratio if p["solid"] == p["name"] else 1)
        write_glb(folder / "model.glb", list(self.parts.values()), self.groups, self.info["credit"])
        names = [*self.groups, *self.parts]
        structures = []
        for n in names:
            entry: dict = {"name": n}
            up = self.groups.get(n) if n in self.groups else self.parts[n]["group"]
            if up:
                entry["part_of"] = up
            if n.lower() in codes:
                entry["fma"] = codes[n.lower()]
            if self.synonyms[n]:
                entry["synonyms"] = list(dict.fromkeys(self.synonyms[n]))
            structures.append(entry)
        either: dict[str, list[str]] = {}
        if both_sides:  # "Thalamus" means the left or the right one, whichever shows better
            for e in structures:
                if not e["name"].startswith("Left "):
                    continue
                twin = "Right " + e["name"][5:]
                if twin not in names or e["name"].startswith("Left half of"):
                    continue
                pair = [e["name"], twin]
                for word in [e["name"][5:], *(s[5:] for s in e.get("synonyms", []) if s.startswith("Left "))]:
                    either.setdefault(word[0].upper() + word[1:], pair)
        path = folder / "model.json"
        old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        review = old.get("review") or {"status": "not_reviewed", "reviewer": None, "date": None, "sha256": None, "notes": ""}
        data = {
            **self.info, "sha256": hashlib.sha256((folder / "model.glb").read_bytes()).hexdigest(), "changes": self.changes,
            "not_in_model": self.missing, "section": section, "solids": self.solids, "review": review, "landmarks": self.landmarks,
            "either_side": either, "structures": structures,
        }
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        size = np.ptp(np.vstack([p["v"] for p in self.parts.values()]), axis=0).round()
        print(f"{self.info['id']}: {len(self.parts)} parts, {sum(len(p['f']) for p in self.parts.values())} triangles, "
              f"{(folder / 'model.glb').stat().st_size / 1e6:.1f} MB, {size} mm")


COMMON_CHANGES = ["Structures renamed to standard anatomical names and coloured by tissue; the source colours are not used."]


# --- Organs ------------------------------------------------------------------------------------------------------

def heart(src: Path, codes: dict[str, str]) -> None:
    m = Model("heart", "Heart", HUBMAP, HUB_CREDIT, HUB_CITE)
    vessels = {n[5:]: (v, f) for n, v, f in read_glb(src / "VH_F_Blood_Vasculature.glb")}
    walls = {n[5:]: (v, f) for n, v, f in read_glb(src / "VH_F_Heart.glb")}
    lca, rca = m.group("Left coronary artery", None, "LCA"), m.group("Right coronary artery", None, "RCA")
    papl = m.group("Papillary muscles", None, "Papillary muscle")
    veins = m.group("Cardiac veins", None, "Cardiac vein")
    pa, pv = m.group("Pulmonary arteries", None, "Pulmonary artery"), m.group("Pulmonary veins", None, "Pulmonary vein")
    aorta = m.group("Aorta")
    for key, name, colour, group, *also in [
        ("left_ventricle", "Left ventricle", MYO, None, "LV"), ("right_ventricle", "Right ventricle", MYO, None, "RV"),
        ("interventricular_septum", "Interventricular septum", MYO, None, "Ventricular septum", "IVS"),
        ("left_cardiac_atrium", "Left atrium", ATR, None, "LA"), ("right_cardiac_atrium", "Right atrium", ATR, None, "RA"),
        ("mitral_valve", "Mitral valve", VALVE, None, "Bicuspid valve", "Left atrioventricular valve"),
        ("tricuspid_valve", "Tricuspid valve", VALVE, None, "Right atrioventricular valve"),
        ("aortic_valve", "Aortic valve", VALVE, None), ("pulmonary_valve", "Pulmonary valve", VALVE, None, "Pulmonic valve"),
        ("papillary_muscle_of_heart_antlat", "Anterolateral papillary muscle", PAP, papl),
        ("papillary_muscle_of_heart_posmed", "Posteromedial papillary muscle", PAP, papl),
        ("papillary_muscle_of_heart_ant", "Anterior papillary muscle of right ventricle", PAP, papl),
        ("papillary_muscle_of_heart_pos", "Posterior papillary muscle of right ventricle", PAP, papl),
        ("papillary_muscle_of_heart_med", "Septal papillary muscle of right ventricle", PAP, papl),
    ]:
        m.add(name, colour, *walls[key], *also, group=group)
    for key, name, colour, group, *also in [
        ("ascending_aorta", "Ascending aorta", ART, aorta), ("aortic_arch", "Arch of aorta", ART, aorta, "Aortic arch"),
        ("descending_aorta_a", "Descending aorta", ART, aorta, "Thoracic aorta", "Descending thoracic aorta"),
        ("brachiocephalic_artery_a", "Brachiocephalic artery", ART, None, "Brachiocephalic trunk", "Innominate artery"),
        ("left_common_carotid_artery_a", "Left common carotid artery", ART, None),
        ("left_subclavian_artery_a", "Left subclavian artery", ART, None),
        ("pulmonary_trunk", "Pulmonary trunk", VEIN, pa, "Main pulmonary artery"),
        ("pulmonary_artery_L", "Left pulmonary artery", VEIN, pa), ("pulmonary_artery_R", "Right pulmonary artery", VEIN, pa),
        ("pulmonary_vein_L_sup", "Left superior pulmonary vein", ART, pv), ("pulmonary_vein_L_inf", "Left inferior pulmonary vein", ART, pv),
        ("pulmonary_vein_R_sup", "Right superior pulmonary vein", ART, pv), ("pulmonary_vein_R_inf", "Right inferior pulmonary vein", ART, pv),
        ("superior_vena_cava", "Superior vena cava", VEIN, None, "SVC"), ("inferior_vena_cava_a", "Inferior vena cava", VEIN, None, "IVC"),
        ("left_coronary_artery", "Left main coronary artery", ART, lca, "Left main stem", "LMCA", "Left main"),
        ("left_anterior_descending_artery", "Anterior interventricular artery", ART, lca,
         "Left anterior descending artery", "LAD", "LAD artery", "Left anterior descending", "Anterior interventricular branch of left coronary artery"),
        ("diagonal_branch_of_left_anterior_descending_artery", "Diagonal branch", ART, lca, "Diagonal artery", "D1"),
        ("left_circumflex_artery", "Circumflex artery", ART, lca, "Left circumflex artery", "LCx", "LCX", "Circumflex branch of left coronary artery"),
        ("left_marginal_branch", "Left marginal artery", ART, lca, "Obtuse marginal artery", "OM1", "Obtuse marginal branch"),
        ("right_coronary_artery", "Trunk of right coronary artery", ART, rca),
        ("right_marginal_artery", "Right marginal artery", ART, rca, "Acute marginal artery"),
        ("left_posterior_descending_branch_of_circumflex_branch_of_left_coronary_artery", "Posterior interventricular artery", ART, rca,
         "Posterior descending artery", "PDA", "PIV artery"),
        ("posterior_left_ventricular_branch", "Posterolateral branch", ART, rca, "Posterior left ventricular branch", "PLV"),
        ("coronary_sinus", "Coronary sinus", VEIN, veins), ("great_cardiac_vein", "Great cardiac vein", VEIN, veins),
        ("middle_cardiac_vein", "Middle cardiac vein", VEIN, veins), ("small_cardiac_vein", "Small cardiac vein", VEIN, veins),
        ("anterior_cardiac_vein", "Anterior cardiac vein", VEIN, veins, "Anterior vein of right ventricle"),
        ("left_marginal_vein", "Left marginal vein", VEIN, veins),
        ("posterior_vein_of_left_ventricle", "Posterior vein of left ventricle", VEIN, veins),
        ("oblique_vein_of_left_atrium", "Oblique vein of left atrium", VEIN, veins),
    ]:
        m.add(name, colour, *vessels[key], *also, group=group)
    v = np.vstack([m.points("Left ventricle"), m.points("Right ventricle")])
    axis = np.array([0.62, -0.62, 0.48])
    m.landmarks["Apex of heart"] = v[(v @ axis).argmax()].round(2).tolist()
    m.landmarks["Apex"] = m.landmarks["Apex of heart"]
    m.changes = COMMON_CHANGES + [
        "Heart and thoracic vessels of the same donor joined into one model.",
        'The source calls the posterior interventricular artery a branch of the circumflex artery, but its vessel joins the right coronary artery. '
        "It is named and grouped as a branch of the right coronary artery (right-dominant circulation).",
        "Neck parts of the carotid, subclavian and brachiocephalic arteries left out.",
    ]
    m.missing = ["Chordae tendineae", "Conducting system", "Separate valve leaflets", "Pericardium", "Epicardial fat"]
    m.save(1.0, codes, {"axis": "z", "through": m.middle("Mitral valve")})


def kidney(src: Path, codes: dict[str, str]) -> None:
    m = Model("kidney", "Left kidney", {**HUBMAP, "origin": HUBMAP["origin"].replace("female", "male")}, HUB_CREDIT, HUB_CITE)
    kid = {n[5:]: (v, f) for n, v, f in read_glb(src / "VH_M_Kidney_L.glb")}
    uro = {n[5:]: (v, f) for n, v, f in read_glb(src / "VH_M_Ureter_L.glb")}
    ves = {n[5:]: (v, f) for n, v, f in read_glb(src / "VH_M_Blood_Vasculature.glb")}
    cortex = m.group("Renal cortex", None, "Cortex", "Cortex of kidney")
    medulla = m.group("Renal medulla", None, "Medulla", "Medulla of kidney")
    pyr, pap = m.group("Renal pyramids", medulla, "Renal pyramid"), m.group("Renal papillae", medulla, "Renal papilla")
    major, minor = m.group("Major calyces", None, "Major calyx"), m.group("Minor calyces", None, "Minor calyx")
    m.add("Renal capsule", "#a5594c", *kid["kidney_capsule_L"], "Fibrous capsule of kidney")
    m.add("Outer cortex", "#b56553", *kid["outer_cortex_of_kidney_L"], group=cortex)
    m.add("Renal columns", "#c47a66", *close_holes(*kid["renal_column_L"]), "Renal column", group=cortex)
    m.add("Renal sinus", "#e9cf8e", *kid["hilum_of_kidney_L"], "Hilum of kidney", "Renal hilum", "Hilum")
    for i, k in enumerate(sorted(x for x in kid if "pyramid" in x), 1):
        m.add(f"Renal pyramid no. {i}", "#7d2f2b", *close_holes(*kid[k]), group=pyr)
    for i, k in enumerate(sorted(x for x in kid if "papilla" in x), 1):
        m.add(f"Renal papilla no. {i}", "#8f423a", *kid[k], group=pap)
    for i, k in enumerate(sorted(x for x in uro if "minor" in x), 1):
        m.add(f"Minor calyx no. {i}", "#e0c268", *uro[k], group=minor)
    for i, k in enumerate(sorted(x for x in uro if "major" in x), 1):
        m.add(f"Major calyx no. {i}", "#e0c268", *uro[k], group=major)
    m.add("Renal pelvis", "#e0c268", *uro["renal_pelvis_L"], "Pelvis of kidney")
    low = float(kid["kidney_capsule_L"][0][:, 1].min())
    m.add("Ureter", "#e0c268", *keep_above(*uro["ureter_L"], low - 25), "Left ureter")
    m.add("Renal artery", ART, *ves["right_renal_artery"], "Left renal artery")
    m.add("Renal vein", VEIN, *ves["renal_vein_L"], "Left renal vein")
    m.changes = COMMON_CHANGES + [
        "Kidney, urinary tract and renal vessels of the same donor joined into one model.",
        "The source has the names of the right and left renal artery exchanged (the one called right lies on the left side and enters this kidney). "
        "The artery that supplies this kidney is used and named correctly.",
        "Openings of the pyramids and columns closed. Ureter cut 25 mm below the kidney.",
    ]
    # In the body the kidney is tilted and its hilum faces forward and inward. For a section it is turned upright, hilum to the
    # medial side, so that one cut shows cortex, pyramids, calyces and pelvis together.
    v = m.points("Renal capsule")
    long = np.linalg.eigh(np.cov((v - v.mean(axis=0)).T))[1][:, 2]
    long = long * np.sign(long[1])
    hilum = m.points("Renal pelvis").mean(axis=0) - v.mean(axis=0)
    medial = hilum - long * (hilum @ long)
    ex = -medial / np.linalg.norm(medial)
    r = np.stack([ex, long, np.cross(ex, long)])
    turn = np.degrees([np.arctan2(-r[1, 2], r[2, 2]), np.arcsin(r[0, 2]), np.arctan2(-r[0, 1], r[0, 0])]).round(1).tolist()
    m.changes.append("Shown in its place in the body; in a section it is turned upright so that the cut follows its long axis through the hilum.")
    m.missing = ["Nephron", "Segmental, interlobar and arcuate vessels", "Adrenal gland", "Perinephric fat",
                 "The last few millimetres of the renal vein (it ends just before the kidney)"]
    m.save(1.0, codes, {"axis": "z", "through": m.middle("Renal pelvis"), "turn": turn})


def lungs(src: Path, codes: dict[str, str]) -> None:
    m = Model("lungs", "Lungs and bronchial tree", HUBMAP, HUB_CREDIT, HUB_CITE)
    raw = {n[5:]: (v, f) for n, v, f in read_glb(src / "VH_F_Lung.glb")}
    ves = {n[5:]: (v, f) for n, v, f in read_glb(src / "VH_F_Blood_Vasculature.glb")}
    rl, ll = m.group("Right lung"), m.group("Left lung")
    shades = {"u": "#d9a09a", "m": "#e3b7a4", "l": "#c98c8c"}
    lobe = {
        ("R", "u"): m.group("Upper lobe of right lung", rl, "Right upper lobe", "Superior lobe of right lung", "RUL"),
        ("R", "m"): m.group("Middle lobe of right lung", rl, "Right middle lobe", "Middle lobe", "RML"),
        ("R", "l"): m.group("Lower lobe of right lung", rl, "Right lower lobe", "Inferior lobe of right lung", "RLL"),
        ("L", "u"): m.group("Upper lobe of left lung", ll, "Left upper lobe", "Superior lobe of left lung", "LUL"),
        ("L", "l"): m.group("Lower lobe of left lung", ll, "Left lower lobe", "Inferior lobe of left lung", "LLL"),
    }
    m.solids = list(lobe.values())
    lingula = m.group("Lingula of left lung", lobe["L", "u"], "Lingula")
    segments = [
        ("right_apical", "R", "u", "Right apical"), ("right_posterior", "R", "u", "Right posterior"), ("right_anterior", "R", "u", "Right anterior"),
        ("right_medial", "R", "m", "Right medial"), ("right_lateral", "R", "m", "Right lateral"), ("right_superior", "R", "l", "Right superior"),
        ("right_medial_basal", "R", "l", "Right medial basal"), ("right_anterior_basal", "R", "l", "Right anterior basal"),
        ("right_lateral_basal", "R", "l", "Right lateral basal"), ("right_posterior_basal", "R", "l", "Right posterior basal"),
        ("left_apical", "L", "u", "Left apical"), ("left_posterior", "L", "u", "Left posterior"), ("left_anterior", "L", "u", "Left anterior"),
        ("lingula_superior", "L", "u", "Superior lingular"), ("lingula_inferior", "L", "u", "Inferior lingular"), ("left_superior", "L", "l", "Left superior"),
        ("left_medial_basal", "L", "l", "Left medial basal"), ("left_anterior_basal", "L", "l", "Left anterior basal"),
        ("left_lateral_basal", "L", "l", "Left lateral basal"), ("left_posterior_basal", "L", "l", "Left posterior basal"),
    ]
    for key, side, part, name in segments:
        found = [k for k in raw if re.fullmatch(key + r"_bronchopulmonary_seg\w*", k)]
        assert len(found) == 1, (key, found)
        m.add(f"{name} bronchopulmonary segment", shades[part], *raw[found[0]], f"{name} segment",
              group=lingula if "lingula" in key else lobe[side, part])
    air = m.group("Tracheobronchial tree", None, "Bronchial tree", "Airways")
    rt, lt = m.group("Right bronchial tree", air), m.group("Left bronchial tree", air)
    tube = "#e4dccb"
    top = float(raw["tracheal_cartilage"][0][:, 1].max())
    pipe = m.group("Trachea", air)
    m.add("Wall of trachea", tube, *keep_above(*raw["trachea"], top, below=True), group=pipe)
    m.add("Tracheal cartilages", "#f1ede2", *raw["tracheal_cartilage"], "Tracheal cartilage", "Tracheal rings", group=pipe)
    m.add("Bronchial cartilages", "#f1ede2", *raw["bronchial_cartilage"], group=air)
    m.add("Carina of trachea", "#f1ede2", *raw["carina"], "Carina", group=air)
    for key, name, *also in [
        ("lungs_left_main_bronchus", "Left main bronchus", "Left principal bronchus"),
        ("right_main_lobar_bronchus", "Right main bronchus", "Right principal bronchus"),
        ("left_superior_lobar_bronchus", "Left superior lobar bronchus", "Left upper lobe bronchus"),
        ("left_inferior_lobar_bronchus", "Left inferior lobar bronchus", "Left lower lobe bronchus"),
        ("right_superior_lobar_bronchus", "Right superior lobar bronchus", "Right upper lobe bronchus"),
        ("right_middle_lobar_bronchus", "Right middle lobar bronchus", "Right middle lobe bronchus"),
        ("right_inferior_lobar_bronchus", "Right inferior lobar bronchus", "Right lower lobe bronchus"),
    ]:
        m.add(name, tube, *raw[key], *also, group=lt if name.startswith("Left") else rt)
    for k in raw:
        if re.search(r"bronch(us|i)$", k) and "lobar" not in k and "main" not in k:
            name = re.sub(r"^(left)_lingula_(superior|inferior)_bronch.*", r"left \2 lingular bronchus", k).replace("_", " ")
            name = name.replace(" bronchus", " segmental bronchus")
            m.add(name.capitalize(), tube, *raw[k], group=lt if k.startswith("left") else rt)
    pa, pv = m.group("Pulmonary arteries", None, "Pulmonary artery"), m.group("Pulmonary veins", None, "Pulmonary vein")
    for key, name, colour, g in [
        ("pulmonary_trunk", "Pulmonary trunk", VEIN, pa), ("pulmonary_artery_L", "Left pulmonary artery", VEIN, pa),
        ("pulmonary_artery_R", "Right pulmonary artery", VEIN, pa),
        ("pulmonary_vein_L_sup", "Left superior pulmonary vein", ART, pv), ("pulmonary_vein_L_inf", "Left inferior pulmonary vein", ART, pv),
        ("pulmonary_vein_R_sup", "Right superior pulmonary vein", ART, pv), ("pulmonary_vein_R_inf", "Right inferior pulmonary vein", ART, pv),
    ]:
        m.add(name, colour, *ves[key], group=g)
    m.landmarks["Horizontal fissure"] = m.between(lobe["R", "u"], lobe["R", "m"], (0, 0, 1))
    m.landmarks["Oblique fissure of right lung"] = m.between(lobe["R", "m"], lobe["R", "l"], (-1, 0, 0.7))
    m.landmarks["Oblique fissure of left lung"] = m.between(lobe["L", "u"], lobe["L", "l"], (-0.5, -0.3, 1), 5)
    for side in ("Right", "Left"):
        p = m.points(f"{side} lung")
        m.landmarks[f"Apex of {side.lower()} lung"] = p[p[:, 1].argmax()].round(2).tolist()
    m.changes = COMMON_CHANGES + [
        "Segments grouped into lobes; central pulmonary vessels of the same donor added.",
        "Larynx and the part of the trachea above its first ring left out.", "Bronchi and vessels simplified; the surface of the lungs is unchanged.",
    ]
    m.missing = ["Pleura", "Bronchioles and alveoli", "Pulmonary vessels inside the lungs", "Diaphragm"]
    m.save(0.5, codes, {"axis": "z", "through": m.middle("Carina of trachea")}, both_sides=True)


def liver(src: Path, codes: dict[str, str]) -> None:
    m = Model("liver", "Liver and biliary tree", BP3D,
              "3D model: BodyParts3D, © The Database Center for Life Science, CC BY 4.0, adapted",
              "Mitsuhashi N, et al. BodyParts3D: 3D structure database for anatomical concepts. Nucleic Acids Res 2009;37:D782-5.")
    bp = BodyParts(src)
    whole = m.group("Liver")
    right, left = m.group("Right lobe of liver", whole, "Right lobe"), m.group("Left lobe of liver", whole, "Left lobe")
    portal, hepv = m.group("Portal vein", None, "Hepatic portal vein"), m.group("Hepatic veins", None, "Hepatic vein")
    arteries, ducts = m.group("Hepatic arteries", None, "Hepatic artery"), m.group("Biliary tree", None, "Bile ducts")
    inner_a, inner_d = m.group("Intrahepatic arteries", arteries), m.group("Intrahepatic bile ducts", ducts, "Intrahepatic ducts")
    inner_p = m.group("Intrahepatic portal branches", portal)
    gut = m.group("Pancreas", None)
    cystic = next(v for n, v, _ in bp.of("FMA14539"))
    for n, v, f in bp.of("FMA7197", "FMA7202", "FMA14539", "FMA14668", "FMA50735", "FMA14772", "FMA14771", "FMA7206", "FMA7198"):
        low = n.lower()
        if n.startswith("Hepatovenous segment"):
            num, centre = n.split()[-1], (v.min(axis=0) + v.max(axis=0)) / 2
            if num == "VII":
                continue  # a copy of segment VI, see the changes below
            if num == "VIII" and centre[2] < 115:  # upper and at the back: this one is segment VII
                num = "VII"
            m.add(f"Segment {num} of liver", LIVER, v, f, f"Liver segment {num}", f"Segment {num}", group=left if num in ("II", "III") else right if num != "IV" else whole)
        elif low == "caudate lobe of liver":
            m.add("Caudate lobe of liver", "#8a4236", v, f, "Caudate lobe", "Segment I of liver", "Segment I", group=whole)
        elif low == "common hepatic duct":
            # One tube in the source, from the hepatic ducts to the duodenum. The cystic duct joins it part of the way down.
            d, _ = cKDTree(v).query(cystic)
            level = float(cystic[d < 1.5][:, 1].mean())
            m.add("Common hepatic duct", BILE, *keep_above(v, f, level), "CHD", group=ducts)
            m.add("Common bile duct", BILE, *keep_above(v, f, level, below=True), "Bile duct", "CBD", "Choledochal duct", group=ducts)
        elif low == "gallbladder":
            m.add("Gallbladder", BILE, v, f, "Gall bladder", group=ducts)
        elif low in ("cystic duct", "left hepatic duct", "right hepatic duct"):
            m.add(n, BILE, v, f, group=ducts)
        elif "biliary" in low:
            m.add(n, BILE, v, f, group=inner_d)
        elif low == "hepatic portal vein":
            m.add("Trunk of portal vein", PORTAL, v, f, "Main portal vein", group=portal)
        elif low in ("left portal vein", "right portal vein", "trunk of left portal vein", "trunk of right portal vein"):
            side = "Left" if "left" in low else "Right"
            m.add(f"{side} portal vein", PORTAL, v, f, f"{side} branch of portal vein", group=portal)
        elif "portal vein" in low:
            m.add(n, PORTAL, v, f, group=inner_p)
        elif "hepatic vein" in low:
            name = "Middle hepatic vein" if "middle" in low else n
            m.add(name, VEIN, v, f, group=hepv)
        elif low == "hepatic artery proper":
            m.add("Hepatic artery proper", ART, v, f, "Proper hepatic artery", group=arteries)
        elif low in ("trunk of right hepatic artery", "trunk of left hepatic artery"):
            m.add(n[9:].capitalize(), ART, v, f, group=arteries)
        elif low == "right gastric artery":
            m.add("Right gastric artery", ART, v, f, group=arteries)
        elif "gastroduodenal" in low:
            m.add("Gastroduodenal artery", ART, v, f, "GDA", group=arteries)
        elif low == "common hepatic artery" or "trunk of common hepatic" in low:
            m.add("Common hepatic artery", ART, v, f, group=arteries)
        elif "arter" in low:
            m.add(n, ART, v, f, group=inner_a)
        elif low == "duodenum":
            m.add("Duodenum", GUT, v, f)
        elif low == "parenchyma of pancreas":
            m.add("Parenchyma of pancreas", PANC, v, f, group=gut)
        elif low == "pancreatic duct tree":
            # The source lets the end of the duct pierce the far wall of the duodenum: here it ends as it enters the medial wall.
            end = v[v[:, 0].argmin()]
            wall = m.points("Duodenum")
            wall = wall[(abs(wall[:, 1] - end[1]) < 12) & (wall[:, 0] < end[0] + 30)]
            swap = [1, 0, 2]
            v, f = keep_above(v[:, swap], f, float(wall[:, 0].max()) - 1)
            v = v[:, swap]
            m.add("Pancreatic duct", "#c9d8a0", v, f, "Main pancreatic duct", group=gut)
        elif low in ("pancreas", "pancreatic duct"):
            pass  # the same organ again, in another division
        else:
            print("  liver: left out", n)
    a, b = m.points("Cystic duct"), m.points("Common hepatic duct")
    corner = (a[a[:, 1] > np.quantile(a[:, 1], 0.5)].mean(axis=0) + b[b[:, 1] > np.quantile(b[:, 1], 0.5)].mean(axis=0)) / 2
    m.landmarks["Hepatocystic triangle"] = corner.round(2).tolist()
    m.landmarks["Triangle of Calot"] = m.landmarks["Hepatocystic triangle"]
    m.changes = COMMON_CHANGES + [
        "Liver, bile ducts, vessels, duodenum and pancreas of the same body joined into one model.",
        'The source names the whole tube from the hepatic ducts to the duodenum "common hepatic duct". It is divided where the cystic duct joins: '
        "common hepatic duct above, common bile duct below.",
        "The source has two parts called segment VIII and a segment VII that is a copy of segment VI. The part called VIII that lies "
        "behind the other one is named segment VII here, and the copy is left out.",
        "The pancreatic duct pierced the far wall of the duodenum in the source; it ends at the medial wall here.",
        "Segments grouped into right and left lobe; segment IV and the caudate lobe stand on their own.", "Surface simplified.",
    ]
    m.missing = ["Cystic artery", "Falciform and other ligaments", "Major duodenal papilla", "Stomach", "Inferior vena cava"]
    m.save(0.6, codes, {"axis": "z", "through": m.middle("Hepatic artery proper")})


BRAIN_LOBES = {
    "frontal lobe": "precentral_gyrus superior_frontal_gyrus middle_frontal_gyrus inferior_frontal_gyrus_triangular_part inferior_frontal_gyrus_opercular_part "
    "gyrus_rectus_straight_gyrus medial_orbital_gyrus anterior_intermediate_orbital_gyrus posterior_intermediate_orbital_gyrus lateral_orbital_gyrus "
    "paracentral_lobule_rostral_part frontal_operculum frontomarginal_gyrus frontal_pole rostral_gyrus",
    "parietal lobe": "postcentral_gyrus supraparietal_lobule supramarginal_gyrus angular_gyrus precuneus paracentral_lobule_caudal_part parietal_operculum",
    "temporal lobe": "superior_temporal_gyrus middle_temporal_gyrus inferior_temporal_gyrus occipitotemporal_fusiform_gyrus_temporal_part "
    "transverse_temporal_gyrus_Heschls_gyrus planum_temporale temporal_pole planum_polare perirhinal_gyrus_rostral_part_of_FuGt",
    "occipital lobe": "occipital_pole cuneus lingual_gyrus_medial_occipitotemporal_gyrus lateral_occipitotemporal_fusiform_gyrus_occipital_part "
    "inferior_occipital_gyrus superior_occipital_gyrus",
    "limbic lobe": "cingulate_gyrus_rostral_anterior_part cingulate_gyrus_caudal_posterior_part ingulo_parahippocampal_isthmus subcallosal_gyrus_parolfactory_gyrus "
    "anterior_parahippocampal_gyrus posterior_parahippocampal_gyrus gyrus_ambiens piriform_region paracingulate_gyrus lateral_olfactory_gyrus",
    "insula": "long_insular_gyri short_insular_gyri limen_insula frontal_agranular_insular_cortex_area_Fl temporal_agranular_insular_cortex_area_Tl",
}
BRAIN_DEEP = {
    "caudate nucleus": "head_of_caudate body_of_caudate tail_of_caudate", "putamen": "putamen posteroventral_putamen",
    "globus pallidus": "external_segment_of_globus_pallidus internal_segment_of_globus_pallidus", "hippocampus": "head_of_hippocampus body_of_hippocampus tail_of_hippocampus",
    "amygdala": "amygdaloid_complex anterior_amygdaloid_area central_nuclear_group lateral_nucleus basolateral_nucleus_basal_nucleus "
    "basomedial_nucleus_accessory_basal_nucleus anterior_cortical_nucleus posterior_cortical_nucleus medial_nucleus amygdalohippocampal_area",
    "thalamus": "thalamus anterior_nuclear_complex_of_thalamus lateral_dorsal_nucleus_of_thalamus mediodorsal_nucleus_of_thalamus "
    "reuniens_nucleus_medioventral_nucleus_of_thalamus lateral_posterior_nucleus_of_thalamus pulvinar_of_thalamus ventral_anterior_nucleus_of_thalamus "
    "ventral_lateral_nucleus_of_thalamus ventral_posterior_lateral_nucleus ventral_posterior_medial_nucleus dorsal_lateral_geniculate_nucleus "
    "medial_geniculate_nuclei centromedian_nucleus_of_thalamus parafascicular_nucleus_of_thalamus midline_nuclear_complex",
    "hypothalamus": "hypothalamus supraoptic_region_of_HTH preoptic_region_of_HTH tuberal_region_of_HTH mammillary_region_of_HTH",
}
BRAIN_SINGLE = {  # these cross the midline
    "Cerebellum": "cerebellar_vermis", "Pons": "basilar_part_of_pons pontine_tegmentum", "Midbrain": "midbrain_tegmentum pretectal_region",
    "Medulla oblongata": "pyramidal_part_of_medulla_oblongata tegmentum_of_medulla_oblongata",
    None: "corpus_callosum anterior_commissure third_ventricle cerebral_aqueduct fourth_ventricle central_canal_of_medulla_oblongata pineal_body",
}
# Eight neighbours in the source file carry each other's names. Position and shape give the right ones, for example:
# "atrium_of_lateral_ventricle" lies in front of and below the genu, "optic_radiation" is an 8 mm piece beside the putamen.
BRAIN_EXCHANGED = {
    "posteroventral_putamen": "paracingulate_gyrus", "atrium_of_lateral_ventricle": "rostral_gyrus", "paracingulate_gyrus": "frontomarginal_gyrus",
    "rostral_gyrus": "frontal_pole", "frontomarginal_gyrus": "perirhinal_gyrus_rostral_part_of_FuGt", "frontal_pole": "optic_radiation",
    "optic_radiation": "posteroventral_putamen", "perirhinal_gyrus_rostral_part_of_FuGt": "atrium_of_lateral_ventricle",
}
BRAIN_NAMES = {
    "gyrus_rectus_straight_gyrus": "straight gyrus", "supraparietal_lobule": "superior parietal lobule",
    "transverse_temporal_gyrus_Heschls_gyrus": "transverse temporal gyrus", "ingulo_parahippocampal_isthmus": "isthmus of cingulate gyrus",
    "lingual_gyrus_medial_occipitotemporal_gyrus": "lingual gyrus", "occipitotemporal_fusiform_gyrus_temporal_part": "temporal part of fusiform gyrus",
    "lateral_occipitotemporal_fusiform_gyrus_occipital_part": "occipital part of fusiform gyrus",
    "inferior_frontal_gyrus_triangular_part": "triangular part of inferior frontal gyrus",
    "inferior_frontal_gyrus_opercular_part": "opercular part of inferior frontal gyrus",
    "cingulate_gyrus_rostral_anterior_part": "anterior cingulate gyrus", "cingulate_gyrus_caudal_posterior_part": "posterior cingulate gyrus",
    "subcallosal_gyrus_parolfactory_gyrus": "subcallosal gyrus", "perirhinal_gyrus_rostral_part_of_FuGt": "perirhinal gyrus",
    "frontal_agranular_insular_cortex_area_Fl": "frontal agranular insular cortex", "temporal_agranular_insular_cortex_area_Tl": "temporal agranular insular cortex",
    "cerebral_peduncle_crus_cerebri": "cerebral peduncle", "superior_cerebellar_peduncle_brachium_conjunctivum": "superior cerebellar peduncle",
    "white_matter_of_forebrain": "cerebral white matter", "white_matter_of_hindbrain": "cerebellar white matter", "pineal_body": "Pineal gland",
    "central_canal_of_medulla_oblongata": "Central canal", "lateral_hemisphere_of_cerebellum": "lateral hemisphere of cerebellum",
    "external_segment_of_globus_pallidus": "external globus pallidus", "internal_segment_of_globus_pallidus": "internal globus pallidus",
}
BRAIN_ALSO = {
    "Left precentral gyrus": ["Left primary motor cortex"], "Left postcentral gyrus": ["Left primary somatosensory cortex"],
    "Right precentral gyrus": ["Right primary motor cortex"], "Right postcentral gyrus": ["Right primary somatosensory cortex"],
    "Medulla oblongata": ["Medulla"], "Pineal gland": ["Pineal body"], "Cerebral aqueduct": ["Aqueduct of Sylvius"],
    "Left transverse temporal gyrus": ["Left Heschl gyrus"], "Right transverse temporal gyrus": ["Right Heschl gyrus"],
}


def brain(src: Path, codes: dict[str, str]) -> None:
    source = {**HUBMAP, "origin": "Allen Human Reference Atlas 3D, 2020 (Allen Institute), 34-year-old female donor"}
    m = Model("brain", "Brain", source, "3D model: Allen Human Reference Atlas 3D, 2020, via HuBMAP CCF, CC BY 4.0, adapted",
              "Ding SL, et al. Allen Human Reference Atlas - 3D, 2020. RRID:SCR_017764; "
              "Ding SL, et al. Comprehensive cellular-resolution atlas of the adult human brain. J Comp Neurol 2016;524:3127-481.")
    left = {n.removeprefix("Allen_"): (v, f) for n, v, f in read_glb(src / "Allen_F_Brain.glb")}
    left = {(BRAIN_EXCHANGED.get(k[:-2], k[:-2]) + k[-2:] if k[-2:] in ("_L", "_R") else k): m_ for k, m_ in left.items()}
    # The hemisphere that the source calls left lies on the right side of the body (front is +z, up is +y): exchange the names.
    left = {(k[:-1] + {"L": "R", "R": "L"}[k[-1]] if k[-2:] in ("_L", "_R") else k): m_ for k, m_ in left.items()}
    # Turn and shift the brain so that the plane between the hemispheres is x = 0.
    pairs = [(left[k][0], left[k[:-1] + "R"][0]) for k in left if k.endswith("_L")]
    a, b = np.vstack([p for p, q in pairs if len(p) == len(q)]), np.vstack([q for p, q in pairs if len(p) == len(q)])
    across = (a - b)[np.linalg.norm(a - b, axis=1) > 20]
    ex = across.mean(axis=0) / np.linalg.norm(across.mean(axis=0))
    ez = np.cross(ex, [0, 1, 0]) / np.linalg.norm(np.cross(ex, [0, 1, 0]))
    turn = np.stack([ex, np.cross(ez, ex), ez])
    shift = float(((a + b) / 2 @ ex).mean())
    left = {k: (v @ turn.T - [shift, 0, 0], f) for k, (v, f) in left.items()}
    used: set[str] = set()

    def nice(key: str) -> str:
        return BRAIN_NAMES.get(key, key.replace("_", " ").replace(" of HTH", " of hypothalamus"))

    def put(key: str, colour: str, side: str, group: str | None) -> None:
        name = f"{side} {nice(key)}"
        m.add(name, colour, *left[f"{key}_{side[0]}"], *BRAIN_ALSO.get(name, []), group=group)
        used.add(f"{key}_{side[0]}")

    stem = m.group("Brainstem", None, "Brain stem")
    for g in ("Midbrain", "Pons", "Medulla oblongata"):
        m.group(g, stem, *BRAIN_ALSO.get(g, []))
    m.group("Cerebellum")
    m.group("Basal ganglia", None, "Basal nuclei")
    m.group("Ventricular system", None, "Cerebral ventricles")
    for side in ("Left", "Right"):
        hemi = m.group(f"{side} cerebral cortex")
        for lobe, keys in BRAIN_LOBES.items():
            g = m.group(f"{side} {lobe}", hemi)
            for k in keys.split():
                put(k, CORTEX, side, g)
        for g, keys in BRAIN_DEEP.items():
            up = "Basal ganglia" if g in ("caudate nucleus", "putamen", "globus pallidus") else None
            parts = keys.split()
            m.group(f"{side} {g}", up)
            for k in parts:
                name = nice(k)
                if name == g:  # the rest of the organ, beside its named parts
                    v, f = left[f"{k}_{side[0]}"]
                    m.add(f"{side} {g}, remaining part", DEEP, v, f, group=f"{side} {g}")
                    used.add(f"{k}_{side[0]}")
                else:
                    put(k, DEEP, side, f"{side} {g}")
        lv = m.group(f"{side} lateral ventricle", "Ventricular system")
        for k in "anterior_horn_of_lateral_ventricle body_of_lateral_ventricle atrium_of_lateral_ventricle posterior_horn_of_lateral_ventricle inferior_horn_of_lateral_ventricle".split():
            put(k, CSF, side, lv)
        for k in "lateral_hemisphere_of_cerebellum paravermis_of_cerebellum cerebellar_deep_nuclei white_matter_of_hindbrain".split():
            put(k, WHITE if "white" in k else DEEP if "deep" in k else CBL, side, "Cerebellum")
        for k in "substantia_nigra red_nucleus superior_colliculus inferior_colliculus cerebral_peduncle_crus_cerebri".split():
            put(k, "#5d4a48" if "nigra" in k else "#b0574c" if "red" in k else STEM, side, "Midbrain")
        put("inferior_olive", STEM, side, "Medulla oblongata")
        for k in "subthalamic_nucleus nucleus_accumbens".split():
            put(k, DEEP, side, "Basal ganglia")
        for k in "superior_cerebellar_peduncle_brachium_conjunctivum middle_cerebellar_peduncle inferior_cerebellar_peduncle".split():
            put(k, TRACT, side, None)
        for k in "white_matter_of_forebrain fornix mammillothalamic_tract optic_tract optic_radiation olfactory_tract".split():
            put(k, WHITE if "white" in k else TRACT, side, None)
        for k in "claustrum basal_forebrain septal_nuclei bed_nucleus_of_stria_terminalis habenular_nuclei zona_incerta olfactory_bulb anterior_olfactory_nucleus".split():
            put(k, DEEP, side, None)
    for g, keys in BRAIN_SINGLE.items():
        for k in keys.split():
            colour = CSF if "ventricle" in k or "aqueduct" in k or "canal" in k else CBL if g == "Cerebellum" else STEM if g else WHITE
            name = nice(k)
            name = name[0].upper() + name[1:]
            both = m.group(name, "Ventricular system" if colour == CSF else g, *BRAIN_ALSO.get(name, []))
            for s, side in (("L", "Left"), ("R", "Right")):  # the halves overlap a little, so they stay two parts
                m.add(f"{side} half of {name[0].lower() + name[1:]}", colour, *left[f"{k}_{s}"], group=both)
                used.add(f"{k}_{s}")
    chiasm = next(k for k in left if "optic_chiasm" in k)
    m.add("Optic chiasm", TRACT, *left[chiasm], "Optic chiasma")
    used.add(chiasm)
    rest = sorted(set(left) - used)
    assert not rest, rest
    m.changes = COMMON_CHANGES + [
        "Eight neighbouring parts carry each other's names in the source (posteroventral putamen, atrium of lateral ventricle, paracingulate gyrus, "
        "rostral gyrus, frontomarginal gyrus, frontal pole, optic radiation, perirhinal gyrus). They are renamed by their position and shape.",
        "In the source the hemisphere named left lies on the right side of the body; the names are exchanged here.",
        "The source describes one hemisphere; the other one is nearly its mirror image, so this model shows no natural asymmetry.",
        "Turned by about 3 degrees so that the median plane is exact.",
        "Gyri grouped into lobes and nuclei into their parent structure.",
        "Surface simplified to about a third of the triangles.",
    ]
    m.missing = ["Arteries, including the circle of Willis", "Veins and dural sinuses", "Cranial nerves other than the olfactory and optic pathway",
                 "Meninges", "Pituitary gland", "Internal capsule as a separate part"]
    m.save(0.36, codes, {"axis": "x", "through": [-0.4, *m.middle("Pons")[1:]], "mirror": True}, both_sides=True)


ORGANS = {"heart": heart, "kidney": kidney, "liver": liver, "lungs": lungs, "brain": brain}


def write_credits() -> None:
    """assets/anatomy/README.md: sources, licences and changes of every model, for people."""
    out = ["# Anatomical models: sources, licences and changes\n",
           "Written by `tools/build_anatomy_library.py`. All models are adapted from open sources under "
           "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The credit line is drawn on every scene that uses a model; "
           "keep it if you share the pictures. Each model shows one body, not the range of normal variation. "
           "For education only, not for diagnosis or planning.\n"]
    for f in sorted(OUT.glob("*/model.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        s = d["source"]
        out += [f"## {d['title']} (`{d['id']}`)\n", f"- Source: [{s['title']}]({s['url']}), {s['version']}", f"- Body: {s['origin']}",
                f"- Credit: {d['credit']}", f"- Citation: {d['citation']}", "- Not in the model: " + ", ".join(d["not_in_model"]),
                "- Changes:", *("  - " + c for c in d["changes"]), ""]
    (OUT / "README.md").write_text("\n".join(out), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sources", required=True, type=Path)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    # Foundational Model of Anatomy codes, matched by exact name only.
    codes = {}
    for line in (args.sources / "partof_parts_list_e.txt").read_text(encoding="utf-8").splitlines():
        c = line.split("\t")
        if len(c) >= 3 and c[0].startswith("FMA"):
            codes.setdefault(c[2].strip().lower(), c[0])
    for name in [x for x in args.only.split(",") if x] or ORGANS:
        ORGANS[name](args.sources, codes)
    write_credits()


if __name__ == "__main__":
    main()
