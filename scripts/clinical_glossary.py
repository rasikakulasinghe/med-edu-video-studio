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

# Clinically opposing or anatomically distinct prefixes that must NEVER be fuzzy-swapped.
CONFLICTING_PREFIX_GROUPS: tuple[tuple[str, ...], ...] = (
    ("hyper", "hypo"),
    ("tachy", "brady"),
    ("macro", "micro"),
    ("supra", "sub", "infra"),
    ("endo", "epi", "peri", "myo"),
    ("intra", "extra", "inter"),
    ("pre", "post"),
    ("iso", "aniso"),
    ("homo", "hetero"),
    ("cis", "trans"),
    ("anti", "pro"),
    ("oligo", "poly"),
    ("eu", "dys"),
    ("vasoconstrict", "vasodilat"),
)

# Short 2-letter anatomical/physiological opposite prefixes (blocked when stems match)
_SHORT_OPPOSING_PREFIXES: tuple[tuple[str, str], ...] = (
    ("ab", "ad"),
    ("af", "ef"),
    ("in", "ex"),
)

# Explicit whole-word clinical antonym pairs that must NEVER be fuzzy-swapped.
CONFLICTING_ANTONYM_PAIRS: tuple[tuple[str, str], ...] = (
    ("systolic", "diastolic"),
    ("systole", "diastole"),
    ("anterior", "posterior"),
    ("medial", "lateral"),
    ("proximal", "distal"),
    ("superior", "inferior"),
    ("dorsal", "ventral"),
    ("agonist", "antagonist"),
    ("benign", "malignant"),
    ("acute", "chronic"),
    ("aerobic", "anaerobic"),
    ("ischemic", "hemorrhagic"),
    ("afferent", "efferent"),
    ("abduction", "adduction"),
    ("left", "right"),
)

# High-yield 2-letter clinical/statistical acronyms eligible for script extraction
_TWO_LETTER_CLINICAL_ACRONYMS = {
    "MI", "AS", "AF", "HF", "PE", "BP", "HR", "CT", "IV", "IM", "SC",
    "LV", "RV", "LA", "RA", "PA", "PR", "QT", "ST", "OR", "CI", "SD", "SE", "RR",
}

# Common valid inflectional/derivational endings that indicate a distinct grammatical form, not a typo.
_INFLECTION_ENDINGS = ("ic", "al", "ous", "ed", "ing", "es", "s", "ia", "is", "y", "ies")


def _conflicts_by_clinical_prefix(word_low: str, cand_low: str) -> bool:
    for a, b in CONFLICTING_ANTONYM_PAIRS:
        if (word_low.startswith(a) and cand_low.startswith(b)) or (
            word_low.startswith(b) and cand_low.startswith(a)
        ):
            return True
    for group in CONFLICTING_PREFIX_GROUPS:
        w_pref = next((p for p in group if word_low.startswith(p)), None)
        c_pref = next((p for p in group if cand_low.startswith(p)), None)
        if w_pref and c_pref and w_pref != c_pref:
            return True
    for p1, p2 in _SHORT_OPPOSING_PREFIXES:
        if word_low.startswith(p1) and cand_low.startswith(p2):
            if difflib.SequenceMatcher(None, word_low[len(p1) :], cand_low[len(p2) :]).ratio() >= 0.75:
                return True
        if word_low.startswith(p2) and cand_low.startswith(p1):
            if difflib.SequenceMatcher(None, word_low[len(p2) :], cand_low[len(p1) :]).ratio() >= 0.75:
                return True
    return False


def _is_inflection_variant(word_low: str, cand_low: str) -> bool:
    # Block swapping e.g. ischemic <-> ischemia, hypertrophic <-> hypertrophy, stenotic <-> stenosis, plural -s
    if word_low.rstrip("s") == cand_low.rstrip("s"):
        return True
    common_len = 0
    for a, b in zip(word_low, cand_low):
        if a == b:
            common_len += 1
        else:
            break
    if common_len >= max(4, min(len(word_low), len(cand_low)) - 3):
        rem_w = word_low[common_len:]
        rem_c = cand_low[common_len:]
        if rem_w and rem_c and (
            any(word_low.endswith(s) for s in _INFLECTION_ENDINGS)
            or any(cand_low.endswith(s) for s in _INFLECTION_ENDINGS)
        ):
            if (rem_w, rem_c) in {
                ("ic", "ia"), ("ia", "ic"),
                ("ic", "y"), ("y", "ic"),
                ("tic", "sis"), ("sis", "tic"),
                ("al", "a"), ("a", "al"),
                ("ed", "ing"), ("ing", "ed"),
                ("es", ""), ("", "es"),
                ("s", ""), ("", "s"),
                ("ies", "y"), ("y", "ies"),
            }:
                return True
    return False


def extract_medical_candidates(text: str) -> list[str]:
    """Extract likely medical/anatomical/pharmacological terms from a script."""
    candidates: set[str] = set()
    # 2-letter high-yield clinical acronyms (MI, AF, CT, IV, etc.)
    for tok in re.findall(r"\b[A-Z]{2}\b", text):
        if tok in _TWO_LETTER_CLINICAL_ACRONYMS:
            candidates.add(tok)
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


def correct_text_with_glossary(text: str, terms: list[str], cutoff: float = 0.88) -> tuple[str, list[tuple[str, str]]]:
    """Clinically safe glossary lock: multi-word canonical phrases + acronym casing + guarded fuzzy typo fix."""
    exact_cased: dict[str, str] = {}
    fuzzy_by_len: dict[int, list[str]] = {}
    single_fuzzy: dict[str, str] = {}
    multi_word_terms: list[str] = []

    for t in terms:
        t_clean = t.strip()
        if not t_clean:
            continue
        if " " in t_clean:
            multi_word_terms.append(t_clean)
            continue
        low = t_clean.lower()
        if (len(t_clean) >= 3 and (any(c.isupper() for c in t_clean) or any(c.isdigit() for c in t_clean))) or (
            t_clean in _TWO_LETTER_CLINICAL_ACRONYMS
        ):
            exact_cased[low] = t_clean
        if len(t_clean) >= 7:
            single_fuzzy[low] = t_clean
            fuzzy_by_len.setdefault(len(low), []).append(low)

    replacements: list[tuple[str, str]] = []
    corrected = text

    # 0. Multi-word clinical/anatomical phrase locking (longest phrases first)
    if multi_word_terms:
        multi_sorted = sorted(multi_word_terms, key=len, reverse=True)
        multi_map = {re.sub(r"\s+", " ", p).lower(): p for p in multi_sorted}
        # Only enforce exact casing on multi-word terms that have specific capitalization (e.g. Terminologia Anatomica, Circle of Willis, PAS stain)
        cased_phrases = [p for p in multi_sorted if any(c.isupper() for c in p)]
        if cased_phrases:
            pat = re.compile(
                r"\b(?:" + "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in cased_phrases) + r")\b",
                re.IGNORECASE,
            )

            def _replace_phrase(m: re.Match[str]) -> str:
                found = m.group(0)
                key = re.sub(r"\s+", " ", found).lower()
                canonical = multi_map.get(key)
                if canonical and canonical != found:
                    replacements.append((found, canonical))
                    return canonical
                return found

            corrected = pat.sub(_replace_phrase, corrected)

    fuzzy_cache: dict[str, str | None] = {}

    def _lookup_fuzzy(low: str) -> str | None:
        if low in fuzzy_cache:
            return fuzzy_cache[low]
        candidates: list[str] = []
        lw = len(low)
        for length in range(max(7, lw - 2), lw + 3):
            candidates.extend(fuzzy_by_len.get(length, ()))
        candidates = [c for c in candidates if c[0] == low[0]]
        eff_cutoff = max(cutoff, 0.89) if lw < 10 else cutoff
        best: str | None = None
        if candidates:
            matches = difflib.get_close_matches(low, candidates, n=2, cutoff=eff_cutoff)
            for cand in matches:
                if _conflicts_by_clinical_prefix(low, cand):
                    continue
                if _is_inflection_variant(low, cand):
                    continue
                best = single_fuzzy[cand]
                break
        fuzzy_cache[low] = best
        return best

    def _replace(match: re.Match[str]) -> str:
        word = match.group(0)
        low = word.lower()
        # 1. Exact case lock for clinical acronyms / mixed-case terms (e.g. hfref -> HFrEF, cyp3a4 -> CYP3A4)
        if low in exact_cased:
            canonical = exact_cased[low]
            # For 2-letter acronyms (MI, AF, CT), only lock if already all-caps or mixed-case to avoid common English words ("as", "or", "in", "pe")
            if len(canonical) == 2 and word.islower():
                return word
            if canonical != word:
                replacements.append((word, canonical))
                return canonical
            return word
        if len(word) < 7:
            return word
        # 2. Exact match in fuzzy dictionary -> already spelled correctly
        if low in single_fuzzy:
            return word
        # 3. Guarded fuzzy typo correction
        canonical = _lookup_fuzzy(low)
        if canonical:
            fixed = canonical[0].upper() + canonical[1:] if word[0].isupper() and canonical[0].islower() else canonical
            if fixed != word:
                replacements.append((word, fixed))
                return fixed
        return word

    corrected = re.sub(r"\b[A-Za-z][A-Za-z0-9-]{1,}\b", _replace, corrected)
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
    for old, new in changes[:10]:
        print(f"  {old} -> {new}")
    if len(changes) > 10:
        print(f"  ... and {len(changes) - 10} more")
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
