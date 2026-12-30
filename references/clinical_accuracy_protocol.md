# Postgraduate Clinical Accuracy & Terminology Protocol

## 1. User-First Ground Truth Hierarchy

1. **Primary Source — User-Provided Content:** When the user supplies a medical script, lecture notes, clinical data, drug doses, or institutional guidelines, treat their clinical content as ground truth. Do **not** silently alter their management recommendations, dosing regimens, or clinical framing.
2. **Evidence Fallback — When Information Is Missing or Incomplete:** Whenever you draft content from a topic, fill missing physiological steps, add numeric lab/hemodynamic values, label anatomical structures, or cite guidelines not supplied by the user:
   - Verify against authoritative medical sources (PubMed, OpenAlex, major specialty guidelines such as ACC/AHA, ESC, NICE, WHO, IDSA, KDIGO, NCCN, or *Terminologia Anatomica*).
   - Log every supplemental fact in `<P>/clinical_facts.md` with its exact source (PMID, DOI, or guideline name & year).
   - If a value or guideline varies by region or cannot be verified, flag it explicitly during Stage 3 (Storyboard Review) rather than inventing a number.

## 2. Non-Negotiable Scientific & Visual Guardrails

- **Never fabricate numbers:** No invented sensitivity/specificity, hazard ratios, mortality percentages, pharmacokinetic half-lives, or anatomical dimensions.
- **Honest data visualization:** Bar charts start at zero; log scales declare base and zero-handling; axes always display SI/clinical units (e.g., `mmol/L`, `mmHg`, `mL/min/1.73 m²`); uncertainty bars declare `SD`, `SE`, or `95% CI`.
- **Anatomical honesty:** Use standard *Terminologia Anatomica* terms. Keep spatial relations (anterior/posterior, medial/lateral, superior/inferior, ipsilateral/contralateral) accurate. Use selective cutaways rather than misleading full-body transparency. Clearly label schematic diagrams or enlarged/slowed cellular processes (e.g., `Schematic — not to scale`, `Slowed 100×`).
- **Pharmacological accuracy:** Use International Nonproprietary Names (INN / generic names) first (e.g., *dapagliflozin*, *norepinephrine*, *piperacillin-tazobactam*). Avoid branded drug names unless clinically essential.
- **Disclaimers & Citations:** Respect `project.json -> clinical.show_on_screen_citations` and `show_medical_disclaimer`. When enabled, render compact inline citation tags (e.g., `ESC 2024`, `PMID: 31535829`) and an unobtrusive educational disclaimer tag (omit unrequested full end-cards so clips join cleanly in CapCut).

## 3. Terminology & Spelling Lock

Run `python3 <skill>/scripts/clinical_glossary.py build <P> --specialty <specialty>` before transcription or subtitle generation so anatomical, pathological, and pharmacological single terms, multi-word phrases, and 2+ letter clinical acronyms (`MI`, `AF`, `CT`, `HFrEF`, `STEMI`) are locked in `<P>/glossary.json` with antonym polarity protection. Run `clinical_glossary.py audit <P>` before final delivery.
