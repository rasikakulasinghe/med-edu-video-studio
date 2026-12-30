#!/usr/bin/env python3
"""The library of real anatomical models: names, sources, licences and the clinical review of each model.

  anatomy_library.py                       list the models
  anatomy_library.py --show heart          every name a label can point to, source, licence, what is missing
  anatomy_library.py --find "LAD"          which model has this structure
  anatomy_library.py --sign-off heart --reviewer "Name, role" [--notes "..."]
  anatomy_library.py --withdraw heart      take a sign-off back

Only a clinician who has looked at the pictures signs off a model. An agent runs --sign-off only after that person said so.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import functools
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

LIBRARY = Path(__file__).resolve().parent.parent / "assets" / "anatomy"


def plain(name: Any) -> str:
    """The same rule as norm() in viewer.mjs."""
    return re.sub(r"[\W_]+", " ", str(name or "").lower()).strip()


@functools.lru_cache(maxsize=32)
def _read(path: str, _mtime: int) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def model_names() -> list[str]:
    return sorted(p.parent.name for p in LIBRARY.glob("*/model.json"))


def load_model(name: Any) -> dict[str, Any] | None:
    if not isinstance(name, str) or name not in model_names():
        return None
    path = LIBRARY / name / "model.json"
    return _read(str(path), path.stat().st_mtime_ns)


def model_file(name: str) -> Path:
    info = load_model(name)
    return LIBRARY / name / (info["file"] if info else "model.glb")


@functools.lru_cache(maxsize=32)
def _digest(path: str, _mtime: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def is_reviewed(info: dict[str, Any]) -> bool:
    """A sign-off counts only for the exact file that was looked at."""
    review, path = info["review"], LIBRARY / info["id"] / info["file"]
    if review["status"] != "signed_off" or not review.get("reviewer") or not path.is_file():
        return False
    return review.get("sha256") == _digest(str(path), path.stat().st_mtime_ns)


def lookup(info: dict[str, Any]) -> dict[str, str]:
    """Every name that a label can use -> the structure it shows."""
    out: dict[str, str] = {}
    for s in info["structures"]:
        out[plain(s["name"])] = s["name"]
    for s in info["structures"]:
        for other in s.get("synonyms", []):
            out.setdefault(plain(other), s["name"])
    for word, pair in info["either_side"].items():
        out.setdefault(plain(word), " / ".join(pair))
    for place in info["landmarks"]:
        out.setdefault(plain(place), place)
    return out


def closest(info: dict[str, Any], name: str) -> list[str]:
    names, key = lookup(info), plain(name)
    near = difflib.get_close_matches(key, names, n=4, cutoff=0.6)
    near += [n for n in names if key and (key in n or n in key) and n not in near]
    return list(dict.fromkeys(names[n] for n in near))[:4]


def show(info: dict[str, Any]) -> str:
    review = info["review"]
    state = f"signed off by {review['reviewer']} on {review['date']}" if is_reviewed(info) else "NOT REVIEWED (marked on screen)"
    lines = [
        f"{info['id']}: {info['title']}", f"  Review: {state}", f"  Source: {info['source']['title']} {info['source']['version']}, {info['source']['url']}",
        f"  Body: {info['source']['origin']}", f"  Licence: {info['licence']['name']} ({info['licence']['url']})",
        f"  Usual section: axis {info['section']['axis']}", f"  Not in this model: {', '.join(info['not_in_model'])}", "  Changes to the source:",
        *(f"    - {c}" for c in info["changes"]), "  Names for labels (other accepted names in brackets):",
    ]
    children: dict[str | None, list[dict[str, Any]]] = {}
    for s in info["structures"]:
        children.setdefault(s.get("part_of"), []).append(s)

    def add(up: str | None, depth: int) -> None:
        for s in children.get(up, []):
            other = f" ({'; '.join(s['synonyms'])})" if s.get("synonyms") else ""
            lines.append(f"  {'  ' * depth}- {s['name']}{other}")
            add(s["name"], depth + 1)

    add(None, 1)
    lines.append(f"  Places without a surface of their own: {', '.join(info['landmarks']) or 'none'}")
    if info["either_side"]:
        lines.append('  A name without "Left" or "Right" points to the side that shows better.')
    return "\n".join(lines)


def _save(info: dict[str, Any]) -> None:
    path = LIBRARY / info["id"] / "model.json"
    path.write_text(json.dumps(info, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", metavar="MODEL")
    ap.add_argument("--find", metavar="NAME")
    ap.add_argument("--sign-off", metavar="MODEL")
    ap.add_argument("--withdraw", metavar="MODEL")
    ap.add_argument("--reviewer", default="")
    ap.add_argument("--notes", default="")
    args = ap.parse_args()
    chosen = args.show or args.sign_off or args.withdraw
    info = load_model(chosen) if chosen else None
    if chosen and info is None:
        print(f"ERROR: there is no model '{chosen}'. Models: {', '.join(model_names())}.", file=sys.stderr)
        return 2
    if args.show:
        print(show(info))
        return 0
    if args.find:
        found = False
        for name in model_names():
            m = load_model(name)
            hit = lookup(m).get(plain(args.find))
            near = [] if hit else closest(m, args.find)
            if hit or near:
                found = True
                print(f"{name}: {hit}" if hit else f"{name}: not by that name; similar: {', '.join(near)}")
        if not found:
            print(f"No model has '{args.find}'.")
        return 0 if found else 1
    if args.sign_off:
        if len(args.reviewer.strip()) < 3:
            print('ERROR: --reviewer "Name, role" is needed: a model is signed off by a person.', file=sys.stderr)
            return 2
        path = model_file(args.sign_off)
        new = {**info, "review": {
            "status": "signed_off", "reviewer": args.reviewer.strip(), "date": dt.date.today().isoformat(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "notes": args.notes.strip(),
        }}
        _save(new)
        print(f"{args.sign_off}: signed off by {args.reviewer.strip()}. The 'not reviewed' mark disappears from new renders.")
        return 0
    if args.withdraw:
        _save({**info, "review": {"status": "not_reviewed", "reviewer": None, "date": None, "sha256": None, "notes": args.notes.strip()}})
        print(f"{args.withdraw}: marked as not reviewed.")
        return 0
    for name in model_names():
        m = load_model(name)
        state = f"signed off by {m['review']['reviewer']}" if is_reviewed(m) else "not reviewed"
        print(f"{name:8} {m['title']:28} {len(lookup(m)):4} names  {m['licence']['name']}  {state}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
