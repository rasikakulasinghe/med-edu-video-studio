# Medical Brand Kits & Visual Accessibility Standards

## 1. Built-In Postgraduate Clinical Presets

| Preset ID | Best For | Palette Logic |
| :--- | :--- | :--- |
| `clinical-dark-studio` | Widescreen postgraduate lectures, pathophysiology, pharmacology animations | Deep slate-navy `#0B1220`, high-contrast `#F1F5F9` text, cyan `#38BDF8` & amber `#F59E0B` highlights |
| `academic-journal-light` | Guideline reviews, clinical trial data, comparison tables, algorithms (NEJM/Lancet aesthetic) | Clean off-white `#F8FAFC`, ink `#0F172A`, colorblind-safe Okabe-Ito series (`#0072B2`, `#D55E00`, `#009E73`) |
| `surgical-high-contrast` | 3D anatomy, surgical walkthroughs, CT/MRI/endoscopy stills & B-roll | Charcoal `#07090D`, vivid cyan `#22D3EE` & yellow `#FACC15` anatomical leader lines |

## 2. Managing Brand Kits

```bash
python3 <skill>/scripts/brand_kit.py list
python3 <skill>/scripts/brand_kit.py new "Cardiology Grand Rounds" \
  --base clinical-dark-studio --institution "Dept. of Cardiology" \
  --accent "#38BDF8" --logo /path/to/crest.png
python3 <skill>/scripts/brand_kit.py preview cardiology-grand-rounds --out preview.png
python3 <skill>/scripts/brand_kit.py apply cardiology-grand-rounds <P>
```

## 3. WCAG 2.2 Accessibility & Safe-Zone Guardrails

- **Contrast minimums:** Primary text vs background must meet **≥ 4.5:1**; large headers and essential graphical callouts/arrows must meet **≥ 3.0:1**.
- **Redundant encoding:** Never rely on red vs green alone to distinguish pathological vs normal curves or structures — pair color with line style (solid vs dashed), direct labels, or icons.
- **Safe margins (proportionally scaled across `720p`, `1080p`, and `4K`):**
  - `16:9` (1920×1080 base): keep all text & callouts inside `72 px` margins.
  - `1:1` (1080×1080 base): keep all text & callouts inside `64 px` side / `68 px` bottom margins.
  - `9:16` (1080×1920 base): keep critical content between `y = 220 px` and `y = 1640 px` (`top 220 px`, `bottom 280 px`, `sides 64 px`) so mobile UI overlays never obscure clinical labels.
