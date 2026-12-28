#!/usr/bin/env python3
"""Build and enforce postgraduate medical spelling glossaries & clinical fact audits."""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

from common import GLOSSARIES_DIR, load_json, load_project, save_json

SPECIALTY_MAP = {
    "cardiology": ["cardiology"],
    "neurology": ["neurology"],
    "neurosurgery": ["neurology", "surgery_anatomy"],
    "surgery": ["surgery_anatomy"],
    "anatomy": ["surgery_anatomy"],
    "pharmacology": ["pharmacology"],
    "pathology": ["pathology_radiology"],
    "radiology": ["pathology_radiology"],
    "internal_medicine": ["cardiology", "pharmacology", "pathology_radiology"],
    "all": ["cardiology", "neurology", "surgery_anatomy", "pharmacology", "pathology_radiology"],
}


def extract_medical_candidates(text: str) -> list[str]:
    """Extract likely medical/anatomical/pharmacological terms from a script."""
    candidates: set[str] = set()
    # Acronyms like HFrEF, STEMI, CYP3A4, IL-6, ACE2, NMDA
    for tok in re.findall(r"\b[A-Z][A-Za-z0-9-]{2,}\b", text):
        if any(ch.isupper() for ch in tok[1:]) or any(ch.isdigit() for ch in tok) or "-" in tok:
            candidates.add(tok)
    # Long Latin/Greek/medical suffixes
    med_suffix = re.compile(
        r"\b[A-Za-z]{6,}(?:itis|osis|emia|pathy|plasia|trophy|ectomy|otomy|ostomy|scopy|"
        r"graphy|gram|megaly|penia|cytosis|lysis|genesis|kinesis|mab|nib|pril|sartan|statin|"
        r"olol|dipine|prazole|flozin|glutide|xaban|cillin|mycin|cycline|vir|azole|pamide)\b",
        re.IGNORECASE,
    )
    for m in med_suffix.findall(text):
        candidates.add(m)
    return sorted(candidates, key=str.lower)


def cmd_build(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).resolve()
    project = load_project(project_dir)
    specialty = (args.specialty or project.get("clinical", {}).get("specialty") or "internal_medicine").lower()

    packs = ["core_clinical"] + SPECIALTY_MAP.get(specialty, [specialty])
    terms_by_lower: dict[str, str] = {}

    for pack in packs:
        p = GLOSSARIES_DIR / f"{pack}.json"
        if p.exists():
            data = load_json(p)
            for term in data.get("terms", []):
                terms_by_lower[term.lower()] = term

    script_path = project_dir / "script.txt"
    script_terms: list[str] = []
    if script_path.exists():
        script_terms = extract_medical_candidates(script_path.read_text(encoding="utf-8"))
        for term in script_terms:
            terms_by_lower.setdefault(term.lower(), term)

    for extra in args.add or []:
        cleaned = extra.strip()
        if cleaned:
            terms_by_lower[cleaned.lower()] = cleaned

    glossary = {
        "specialty": specialty,
        "packs_loaded": [p for p in packs if (GLOSSARIES_DIR / f"{p}.json").exists()],
        "script_extracted_count": len(script_terms),
        "terms": sorted(terms_by_lower.values(), key=str.lower),
    }
    out = project_dir / "glossary.json"
    save_json(out, glossary)
    print(f"Built medical glossary: {out} ({len(glossary['terms'])} locked terms)")
    return 0


def correct_text_with_glossary(text: str, terms: list[str], cutoff: float = 0.86) -> tuple[str, list[tuple[str, str]]]:
    """Conservative fuzzy correction of single-word medical terms (>=7 chars) against glossary."""
    single_terms = {t.lower(): t for t in terms if " " not in t and len(t) >= 7}
    term_keys = list(single_terms.keys())
    replacements: list[tuple[str, str]] = []

    def _replace(match: re.Match[str]) -> str:
        word = match.group(0)
        low = word.lower()
        if len(word) < 7:
            return word
        if low in single_terms:
            canonical = single_terms[low]
            if canonical != word and any(c.isupper() for c in canonical):
                replacements.append((word, canonical))
                return canonical
            return word
        close = difflib.get_close_matches(low, term_keys, n=1, cutoff=cutoff)
        if close:
            canonical = single_terms[close[0]]
            # Preserve initial capitalization if original started a sentence
            fixed = canonical[0].upper() + canonical[1:] if word[0].isupper() and canonical[0].islower() else canonical
            if fixed != word:
                replacements.append((word, fixed))
                return fixed
        return word

    corrected = re.sub(r"\b[A-Za-z][A-Za-z0-9-]{6,}\b", _replace, text)
    return corrected, replacements


def cmd_correct(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).resolve()
    glossary_path = project_dir / "glossary.json"
    if not glossary_path.exists():
        print("ERROR: glossary.json not found. Run clinical_glossary.py build first.", file=sys.stderr)
        return 2
    terms = load_json(glossary_path).get("terms", [])
    target = Path(args.file).resolve()
    raw = target.read_text(encoding="utf-8")
    fixed, changes = correct_text_with_glossary(raw, terms)
    if args.in_place:
        target.write_text(fixed, encoding="utf-8")
    print(f"Glossary pass on {target.name}: {len(changes)} correction(s)")
    for old, new in changes[:25]:
        print(f"  {old} -> {new}")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).resolve()
    facts_file = project_dir / "clinical_facts.md"
    issues = 0
    if not facts_file.exists():
        print("WARN: clinical_facts.md missing.")
        issues += 1
    else:
        content = facts_file.read_text(encoding="utf-8")
        unverified = re.findall(r"\b(TODO|UNVERIFIED|TBD)\b", content, re.IGNORECASE)
        if unverified:
            print(f"WARN: clinical_facts.md contains {len(unverified)} unresolved marker(s).")
            issues += 1
        else:
            print("OK: clinical_facts.md has no unresolved verification markers.")

    glossary_path = project_dir / "glossary.json"
    if glossary_path.exists():
        terms = load_json(glossary_path).get("terms", [])
        print(f"OK: glossary.json loaded ({len(terms)} locked medical terms).")
    else:
        print("WARN: glossary.json missing.")
        issues += 1
    return 0 if issues == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Medical terminology glossary & clinical facts audit.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_b = sub.add_parser("build", help="Build project glossary.json.")
    p_b.add_argument("project_dir")
    p_b.add_argument("--specialty", default="")
    p_b.add_argument("--add", action="append", default=[], help="Extra custom medical term to lock.")

    p_c = sub.add_parser("correct", help="Run conservative medical spelling lock on a text/SRT file.")
    p_c.add_argument("project_dir")
    p_c.add_argument("file")
    p_c.add_argument("--in-place", action="store_true")

    p_a = sub.add_parser("audit", help="Audit clinical_facts.md and glossary.json readiness.")
    p_a.add_argument("project_dir")

    args = parser.parse_args()
    if args.cmd == "build":
        return cmd_build(args)
    if args.cmd == "correct":
        return cmd_correct(args)
    if args.cmd == "audit":
        return cmd_audit(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
