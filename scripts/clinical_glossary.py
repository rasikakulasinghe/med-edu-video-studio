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


# Ordinary English words that are also acronyms. Their case is never changed, only suggested.
_AMBIGUOUS_ACRONYMS = {"aids", "cap", "map", "flair", "cast", "mass", "care", "face", "rice", "sirs", "nexus", "scout", "pain"}

# (British, American) pairs, used to spot mixed spelling and, only when asked, to apply one style.
# Anywhere in a word:
_STEMS_ANYWHERE = (
    ("haemorrh", "hemorrh"), ("haemoglob", "hemoglob"), ("ischaemi", "ischemi"), ("anaemi", "anemi"), ("leukaemi", "leukemi"),
    ("hypoxaemi", "hypoxemi"), ("septicaemi", "septicemi"), ("bacteraemi", "bacteremi"), ("viraemi", "viremi"),
    ("glycaemi", "glycemi"), ("kalaemi", "kalemi"), ("natraemi", "natremi"), ("calcaemi", "calcemi"), ("lipidaemi", "lipidemi"),
    ("volaemi", "volemi"), ("acidaemi", "acidemi"), ("thalassaemi", "thalassemi"), ("polycythaemi", "polycythemi"),
    ("oesophag", "esophag"), ("diarrhoea", "diarrhea"), ("pnoea", "pnea"), ("anaesthe", "anesthe"), ("paediatr", "pediatr"),
    ("orthopaedic", "orthopedic"), ("gynaecolog", "gynecolog"), ("caecum", "cecum"), ("caecal", "cecal"),
    ("lymphoedema", "lymphedema"), ("papilloedema", "papilledema"), ("myxoedema", "myxedema"), ("behaviour", "behavior"),
)
# Only at the start of a word ("hemo" also sits inside "chemotherapy", "hemat" inside "schematic"):
_STEMS_START = (
    ("haemat", "hemat"), ("haemo", "hemo"), ("uraemi", "uremi"), ("oedema", "edema"), ("oestrog", "estrog"), ("oestrad", "estrad"),
    ("aetiolog", "etiolog"), ("faecal", "fecal"), ("faeces", "feces"), ("paraesthesi", "paresthesi"),
)
# Only as a whole word, with or without a final s ("liter" also starts "literature"):
_WHOLE_WORDS = (
    ("tumour", "tumor"), ("colour", "color"), ("fibre", "fiber"), ("centre", "center"), ("litre", "liter"),
    ("millilitre", "milliliter"), ("titre", "titer"), ("goitre", "goiter"), ("calibre", "caliber"),
)


def _spelling_word(word: str, to_american: bool) -> str:
    low = word.lower()
    out = low
    i, j = (0, 1) if to_american else (1, 0)
    for pair in _WHOLE_WORDS:
        if low in (pair[i], pair[i] + "s"):
            out = pair[j] + low[len(pair[i]):]
    for pair in _STEMS_START:
        if out.startswith(pair[i]):
            out = pair[j] + out[len(pair[i]):]
    for pair in _STEMS_ANYWHERE:
        # A British stem may contain its American twin ("oesophag" holds "esophag").
        out = out.replace(pair[1], pair[0]) if not to_american and pair[0] not in out else out
        out = out.replace(pair[0], pair[1]) if to_american else out
    if out == low:
        return word
    if word.isupper():
        return out.upper()
    return out[0].upper() + out[1:] if word[0].isupper() else out


def _spelling_sub(text: str, to_american: bool) -> str:
    return re.sub(r"[A-Za-z]+", lambda m: _spelling_word(m.group(0), to_american), text)


def spelling_styles(text: str) -> tuple[set[str], set[str]]:
    """Words of the text in British-only and in American-only medical spelling."""
    british, american = set(), set()
    for word in set(re.findall(r"[A-Za-z]{4,}", text)):
        if _spelling_sub(word, True) != word:
            british.add(word)
        elif _spelling_sub(word, False) != word:
            american.add(word)
    return british, american


def apply_spelling(text: str, style: str) -> str:
    """Apply one spelling style to known medical stems. 'keep' leaves the author's words alone."""
    if style not in {"british", "american"}:
        return text
    return _spelling_sub(text, style == "american")


def mixed_spelling_warning(text: str) -> str | None:
    british, american = spelling_styles(text)
    if british and american:
        return (
            f"British and American spelling are mixed: {', '.join(sorted(british)[:4])} beside {', '.join(sorted(american)[:4])}. "
            "Choose one with --spelling british or american."
        )
    return None


def _term_tables(terms: list[str]) -> tuple[dict[str, str], dict[str, str], list[str]]:
    exact_cased: dict[str, str] = {}
    single: dict[str, str] = {}
    phrases: list[str] = []
    for raw in terms:
        term = raw.strip()
        if not term:
            continue
        if " " in term:
            phrases.append(term)
            continue
        low = term.lower()
        special = any(c.isupper() for c in term) or any(c.isdigit() for c in term)
        if (len(term) >= 3 and special) or term in _TWO_LETTER_CLINICAL_ACRONYMS:
            exact_cased[low] = term
        if len(term) >= 7:
            single[low] = term
    return exact_cased, single, phrases


def _case_is_ambiguous(canonical: str, word: str) -> bool:
    """True when the word may be ordinary English instead of the acronym ('aids', 'map', 'as')."""
    if word.isupper():
        return False
    return canonical.isupper() and canonical.isalpha() and (len(canonical) <= 4 or canonical.lower() in _AMBIGUOUS_ACRONYMS)


def correct_text_with_glossary(text: str, terms: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """Lock the letter case of glossary terms (hfref becomes HFrEF). Words themselves are never replaced:

    real terms can differ by two letters (thoracostomy and thoracotomy), so spelling is only suggested,
    by suggest_spelling, for a person to decide.
    """
    exact_cased, _, phrases = _term_tables(terms)
    replacements: list[tuple[str, str]] = []
    cased = sorted((p for p in phrases if any(c.isupper() for c in p)), key=len, reverse=True)
    if cased:
        by_low = {re.sub(r"\s+", " ", p).lower(): p for p in cased}
        pat = re.compile(r"\b(?:" + "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in cased) + r")\b", re.IGNORECASE)

        def _phrase(m: re.Match[str]) -> str:
            found = m.group(0)
            canonical = by_low.get(re.sub(r"\s+", " ", found).lower(), found)
            if canonical != found:
                replacements.append((found, canonical))
            return canonical

        text = pat.sub(_phrase, text)

    def _word(m: re.Match[str]) -> str:
        word = m.group(0)
        canonical = exact_cased.get(word.lower())
        if canonical is None or canonical == word or _case_is_ambiguous(canonical, word):
            return word
        replacements.append((word, canonical))
        return canonical

    return re.sub(r"\b[A-Za-z][A-Za-z0-9-]{1,}\b", _word, text), replacements


def suggest_spelling(text: str, terms: list[str], cutoff: float = 0.88) -> list[tuple[str, str]]:
    """Possible misspellings and acronyms, as (found, glossary term). Nothing is changed."""
    exact_cased, single, _ = _term_tables(terms)
    by_len: dict[int, list[str]] = {}
    for low in single:
        by_len.setdefault(len(low), []).append(low)
    out: dict[str, str] = {}
    for word in sorted(set(re.findall(r"\b[A-Za-z][A-Za-z0-9-]{1,}\b", text))):
        low = word.lower()
        canonical = exact_cased.get(low)
        if canonical and canonical != word and len(canonical) > 2 and _case_is_ambiguous(canonical, word):
            out[word] = canonical
            continue
        if len(word) < 7 or low in single or canonical:
            continue
        lw = len(low)
        candidates = [c for n in range(max(7, lw - 2), lw + 3) for c in by_len.get(n, ()) if c[0] == low[0]]
        for cand in difflib.get_close_matches(low, candidates, n=2, cutoff=max(cutoff, 0.89) if lw < 10 else cutoff):
            if _conflicts_by_clinical_prefix(low, cand) or _is_inflection_variant(low, cand):
                continue
            if _spelling_sub(low, True) == _spelling_sub(cand, True):
                continue  # the same word in British and American spelling
            out[word] = single[cand]
            break
    return sorted(out.items())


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
    suggestions = suggest_spelling(fixed, terms)
    print(f"Glossary pass on {target.name}: {len(changes)} letter-case correction(s), {len(suggestions)} spelling suggestion(s)")
    for old, new in changes[:10]:
        print(f"  {old} -> {new}")
    if len(changes) > 10:
        print(f"  ... and {len(changes) - 10} more")
    for old, new in suggestions:
        print(f"  [CHECK] {old}: did you mean {new}? (not changed)")
    mixed = mixed_spelling_warning(fixed)
    if mixed:
        print(f"  [CHECK] {mixed}")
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
