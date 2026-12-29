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
    is_valid_hex_color,
    load_json,
    load_project,
    load_ttf_font,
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

    for flag, val in (("--bg", args.bg), ("--accent", args.accent), ("--accent2", args.accent2), ("--text", args.text)):
        if val and not is_valid_hex_color(val):
            print(f"ERROR: Invalid hex color for {flag}: '{val}' (expected #RRGGBB or #RGB).", file=sys.stderr)
            return 2

    if args.logo:
        logo_path = Path(args.logo).resolve()
        if not logo_path.is_file():
            print(f"ERROR: Logo file not found: {logo_path}", file=sys.stderr)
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
    pal = kit.get("palette", {})
    bg = pal.get("background", "#0B1220")
    surface = pal.get("surface", "#131F33")
    text_primary = pal.get("text_primary", "#F1F5F9")
    text_secondary = pal.get("text_secondary", "#CBD5E1")
    accent_primary = pal.get("accent_primary", "#38BDF8")
    accent_secondary = pal.get("accent_secondary", "#F59E0B")
    grid_line = pal.get("grid_line", "#1E293B")
    positive = pal.get("clinical_positive", "#34D399")
    alert = pal.get("clinical_alert", "#F87171")

    ratio_primary = contrast_ratio(text_primary, bg)
    ratio_accent = contrast_ratio(accent_primary, bg)

    out_path = Path(args.out).resolve() if args.out else Path(f"{args.kit_id}_preview.png").resolve()
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("Pillow not installed; printing palette summary only.")
        print(f"Kit: {kit['name']} | Primary contrast: {ratio_primary}:1 | Accent contrast: {ratio_accent}:1")
        return 0

    w, h = 1280, 720
    img = Image.new("RGB", (w, h), hex_to_rgb(bg))
    draw = ImageDraw.Draw(img)

    f_tag = load_ttf_font(18, bold=True)
    f_title = load_ttf_font(34, bold=True)
    f_body = load_ttf_font(18)
    f_small = load_ttf_font(15)

    draw.rounded_rectangle([64, 64, w - 64, h - 64], radius=20, fill=hex_to_rgb(surface), outline=hex_to_rgb(grid_line), width=2)
    draw.rectangle([64, 64, w - 64, 78], fill=hex_to_rgb(accent_primary))

    draw.text((104, 102), f"MEDICAL BRAND KIT PREVIEW  |  {kit.get('name', args.kit_id).upper()}", fill=hex_to_rgb(accent_primary), font=f_tag)
    draw.text((104, 140), kit.get("institution_name", "Postgraduate Medical Education"), fill=hex_to_rgb(text_primary), font=f_title)
    draw.text((104, 192), kit.get("description", "")[:92], fill=hex_to_rgb(text_secondary), font=f_body)
    draw.text(
        (104, 232),
        f"WCAG Contrast Audit: Primary Text {ratio_primary}:1 ({'PASS' if ratio_primary >= 4.5 else 'FAIL'})  |  Accent {ratio_accent}:1 ({'PASS' if ratio_accent >= 3.0 else 'WARN'})",
        fill=hex_to_rgb(positive if ratio_primary >= 4.5 else alert),
        font=f_body,
    )

    logo_path = kit.get("logo_path")
    if logo_path and Path(logo_path).is_file():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo.thumbnail((110, 110))
            img.paste(logo, (w - 200, 100), logo)
        except Exception:
            pass

    swatches = [
        ("Background", bg),
        ("Surface", surface),
        ("Text Primary", text_primary),
        ("Accent 1", accent_primary),
        ("Accent 2", accent_secondary),
        ("Alert", alert),
        ("Positive", positive),
    ]
    x = 104
    for label, color in swatches:
        draw.rounded_rectangle([x, 300, x + 135, 420], radius=12, fill=hex_to_rgb(color), outline=hex_to_rgb(grid_line), width=2)
        draw.text((x, 434), label, fill=hex_to_rgb(text_primary), font=f_small)
        draw.text((x, 458), color, fill=hex_to_rgb(text_secondary), font=f_small)
        x += 155

    draw.text((104, 514), "Okabe-Ito / Clinical Data Series:", fill=hex_to_rgb(text_secondary), font=f_body)
    dx = 104
    for color in pal.get("data_series", []):
        draw.rounded_rectangle([dx, 550, dx + 140, 598], radius=8, fill=hex_to_rgb(color))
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
    dst = project_dir / "brand.json"
    if kit_path.resolve() != dst.resolve():
        shutil.copy2(kit_path, dst)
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
