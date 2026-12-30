# Clinical accuracy

1. **The user's material is primary.** Do not change their recommendations, doses or wording. If something looks unsafe or out of date, say so at Gate 2 and let them decide.
2. **Everything you add needs a source**: PubMed, a named guideline with its year, or a standard textbook. Log it in `<P>/clinical_facts.md` with PMID, DOI or guideline and year. If you cannot check it, write `UNVERIFIED`. If practice differs by region, say which region applies.
3. **Never invent** numbers, survival figures, half-lives, dimensions or image findings. Do not draw a curve from memory and call it data: label a typical curve "Schematic".
4. **Terms**: *Terminologia Anatomica* for structures, international non-proprietary names for drugs, SI or usual clinical units with every value.
5. **Orientation**: front views show the patient's left on the image right. Views from below match CT convention. Radiographs keep their side marker. Name the view if it is not from the front.
6. **Charts**: bars start at zero, axes carry units, error bars say SD, SE or 95% CI.
7. **Generated pictures** of anatomy are illustrations. Check every structure against a reference; if you cannot, do not use them.
8. **AI review is not clinical review.** Ask the user, as a clinician, to check the storyboard before approval, and say so at handover.

`clinical_glossary.py build <P>` collects the terms of the clip. Subtitles only correct the letter case of known terms (`hfref` to `HFrEF`). Possible misspellings are listed in `build/subtitle_checks.txt` for you to decide; nothing is replaced automatically, because look-alike terms can mean the opposite (`hypo-` and `hyper-`).
