#!/usr/bin/env python3
"""Manage reusable Medical Brand Kits with WCAG contrast checks and PNG previews."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from common import (
    BRANDS_DIR,
    USER_BRANDS_DIR,
    contrast_ratio,
    find_brand_kit,
    hex_to_rgb,
    load_json,
    load_project,
    save_json,
    save_project,
    slugify,
)


def cmd_list() -> int:
    seen: dict[str, tuple[Path, str]] = {}
    for scope, base in (("built-in", BRANDS_DIR), ("user", USER_BRANDS_DIR)):
        if not base.exists():
            continue
        for p in sorted(base.glob("*.json")):
            seen[p.stem] = (p, scope)
    if not seen:
        print("No brand kits found.")
        return 0
    print(f"{'ID':<26} {'SCOPE':<10} {'WCAG(Primary)':<14} {'NAME'}")
    print("-" * 78)
    for kit_id, (path, scope) in seen.items():
        data = load_json(path)
        pal = data.get("palette", {})
        ratio = contrast_ratio(pal.get("text_primary", "#FFFFFF"), pal.get("background", "#000000"))
        badge = f"{ratio:.1f}:1 ({'PASS' if ratio >= 4.5 else 'WARN'})"
        print(f"{kit_id:<26} {scope:<10} {badge:<14} {data.get('name', kit_id)}")
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    kit_id = slugify(args.name)
    base_path = find_brand_kit(args.base)
    if base_path is None:
        print(f"ERROR: Base preset '{args.base}' not found.", file=sys.stderr)
        return 2
    kit = load_json(base_path)
    kit["id"] = kit_id
    kit["name"] = args.name
    if args.institution:
        kit["institution_name"] = args.institution
    if args.bg:
        kit["palette"]["background"] = args.bg
    if args.accent:
        kit["palette"]["accent_primary"] = args.accent
    if args.accent2:
        kit["palette"]["accent_secondary"] = args.accent2
    if args.text:
        kit["palette"]["text_primary"] = args.text
    if args.logo:
        kit["logo_path"] = str(Path(args.logo).resolve())

    ratio = contrast_ratio(kit["palette"]["text_primary"], kit["palette"]["background"])
    if ratio < 4.5:
        print(f"WARNING: Primary text contrast is {ratio}:1 (below WCAG AA 4.5:1).", file=sys.stderr)

    USER_BRANDS_DIR.mkdir(parents=True, exist_ok=True)
    out = USER_BRANDS_DIR / f"{kit_id}.json"
    save_json(out, kit)
    print(f"Saved custom Medical Brand Kit: {out} (contrast {ratio}:1)")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    path = find_brand_kit(args.kit_id)
    if path is None:
        print(f"ERROR: Brand kit '{args.kit_id}' not found.", file=sys.stderr)
        return 2
    kit = load_json(path)
    pal = kit["palette"]
    ratio_primary = contrast_ratio(pal["text_primary"], pal["background"])
    ratio_accent = contrast_ratio(pal["accent_primary"], pal["background"])

    out_path = Path(args.out).resolve() if args.out else Path(f"{args.kit_id}_preview.png").resolve()
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("Pillow not installed; printing palette summary only.")
        print(f"Kit: {kit['name']} | Primary contrast: {ratio_primary}:1 | Accent contrast: {ratio_accent}:1")
        return 0

    w, h = 1280, 720
    img = Image.new("RGB", (w, h), hex_to_rgb(pal["background"]))
    draw = ImageDraw.Draw(img)

    # Surface card
    draw.rounded_rectangle([64, 64, w - 64, h - 64], radius=20, fill=hex_to_rgb(pal["surface"]), outline=hex_to_rgb(pal["grid_line"]), width=2)
    # Accent bar
    draw.rectangle([64, 64, w - 64, 78], fill=hex_to_rgb(pal["accent_primary"]))

    draw.text((104, 112), f"MEDICAL BRAND KIT PREVIEW  |  {kit['name'].upper()}", fill=hex_to_rgb(pal["accent_primary"]))
    draw.text((104, 156), kit.get("institution_name", "Postgraduate Medical Education"), fill=hex_to_rgb(pal["text_primary"]))
    draw.text((104, 196), kit.get("description", ""), fill=hex_to_rgb(pal["text_secondary"]))
    draw.text(
        (104, 240),
        f"WCAG Contrast Audit: Primary Text {ratio_primary}:1 ({'PASS' if ratio_primary >= 4.5 else 'FAIL'})  |  Accent {ratio_accent}:1 ({'PASS' if ratio_accent >= 3.0 else 'WARN'})",
        fill=hex_to_rgb(pal["clinical_positive"] if ratio_primary >= 4.5 else pal["clinical_alert"]),
    )

    swatches = [
        ("Background", pal["background"]),
        ("Surface", pal["surface"]),
        ("Text Primary", pal["text_primary"]),
        ("Accent 1", pal["accent_primary"]),
        ("Accent 2", pal["accent_secondary"]),
        ("Alert", pal["clinical_alert"]),
        ("Positive", pal["clinical_positive"]),
    ]
    x = 104
    for label, color in swatches:
        draw.rounded_rectangle([x, 310, x + 135, 430], radius=12, fill=hex_to_rgb(color), outline=hex_to_rgb(pal["grid_line"]), width=2)
        draw.text((x, 444), label, fill=hex_to_rgb(pal["text_primary"]))
        draw.text((x, 466), color, fill=hex_to_rgb(pal["text_secondary"]))
        x += 155

    # Data series bar
    draw.text((104, 520), "Okabe-Ito / Clinical Data Series:", fill=hex_to_rgb(pal["text_secondary"]))
    dx = 104
    for color in pal.get("data_series", []):
        draw.rounded_rectangle([dx, 550, dx + 140, 595], radius=8, fill=hex_to_rgb(color))
        dx += 156

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    print(f"Brand kit preview written to: {out_path}")
    print(f"  Primary text contrast : {ratio_primary}:1")
    print(f"  Accent contrast       : {ratio_accent}:1")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    kit_path = find_brand_kit(args.kit_id)
    if kit_path is None:
        print(f"ERROR: Brand kit '{args.kit_id}' not found.", file=sys.stderr)
        return 2
    project_dir = Path(args.project_dir).resolve()
    project = load_project(project_dir)
    shutil.copy2(kit_path, project_dir / "brand.json")
    project["brand_kit"] = args.kit_id
    save_project(project_dir, project)
    print(f"Applied brand kit '{args.kit_id}' to {project_dir}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Medical Brand Kit manager.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List available built-in and user brand kits.")

    p_new = sub.add_parser("new", help="Create a new custom brand kit.")
    p_new.add_argument("name", help="Display name for the brand kit.")
    p_new.add_argument("--base", default="clinical-dark-studio", help="Base preset to clone.")
    p_new.add_argument("--institution", default="", help="Institution / department name.")
    p_new.add_argument("--bg", default="", help="Background hex color.")
    p_new.add_argument("--accent", default="", help="Primary accent hex color.")
    p_new.add_argument("--accent2", default="", help="Secondary accent hex color.")
    p_new.add_argument("--text", default="", help="Primary text hex color.")
    p_new.add_argument("--logo", default="", help="Optional institution logo PNG path.")

    p_prev = sub.add_parser("preview", help="Render a PNG preview card for a brand kit.")
    p_prev.add_argument("kit_id", help="Brand kit ID.")
    p_prev.add_argument("--out", default="", help="Output PNG path.")

    p_apply = sub.add_parser("apply", help="Apply a brand kit to an existing project.")
    p_apply.add_argument("kit_id", help="Brand kit ID.")
    p_apply.add_argument("project_dir", help="Project directory.")

    args = parser.parse_args()
    if args.cmd == "list":
        return cmd_list()
    if args.cmd == "new":
        return cmd_new(args)
    if args.cmd == "preview":
        return cmd_preview(args)
    if args.cmd == "apply":
        return cmd_apply(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
