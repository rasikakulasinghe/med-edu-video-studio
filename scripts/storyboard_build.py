#!/usr/bin/env python3
"""Build text (storyboard.md) and interactive visual (storyboard_viewer.html) previews."""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import sys
import textwrap
from pathlib import Path
from typing import Any

from common import (
    TEMPLATES_DIR,
    hex_to_rgb,
    is_valid_scene_id,
    lint_storyboard_pedagogy,
    load_brand_kit,
    load_json,
    load_project,
    load_ttf_font,
    resolve_safe_subpath,
    save_json,
    save_project,
    scene_content_hash,
    utc_now,
)


def _md_cell(value: str) -> str:
    return (value or "").replace("\n", " ").replace("|", "\\|").strip()


def preview_dimensions(aspect_ratio: str) -> tuple[int, int]:
    if aspect_ratio == "9:16":
        return (540, 960)
    if aspect_ratio == "1:1":
        return (720, 720)
    return (960, 540)


def render_fallback_preview_still(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    out_png: Path,
    project_dir: Path,
) -> None:
    """Create a branded preview frame (compositing scene asset if available) via Pillow."""
    from PIL import Image, ImageDraw

    aspect = project["video"]["aspect_ratio"]
    is_vert = aspect == "9:16"
    is_sq = aspect == "1:1"
    w, h = preview_dimensions(aspect)
    pal = brand["palette"]
    img = Image.new("RGB", (w, h), hex_to_rgb(pal["background"]))
    draw = ImageDraw.Draw(img)

    f_head = load_ttf_font(18 if (is_vert or is_sq) else 20, bold=True)
    f_tag = load_ttf_font(14, bold=True)
    f_body = load_ttf_font(16)
    f_chip = load_ttf_font(14, bold=True)
    f_small = load_ttf_font(14)

    grid_rgb = hex_to_rgb(pal.get("grid_line", "#1E293B"))
    for gx in range(0, w, 48):
        draw.line([(gx, 0), (gx, h)], fill=grid_rgb, width=1)
    for gy in range(0, h, 48):
        draw.line([(0, gy), (w, gy)], fill=grid_rgb, width=1)

    draw.rectangle([0, 0, w, 54], fill=hex_to_rgb(pal["surface"]))
    draw.rectangle([0, 52, w, 56], fill=hex_to_rgb(pal["accent_primary"]))
    mode_tag = scene.get("engine_override") or project["video"]["mode"]
    title_clip = scene["title"][:32] if is_vert else (scene["title"][:40] if is_sq else scene["title"][:52])
    draw.text((20, 15), f"{scene['scene_id']} | {title_clip}", fill=hex_to_rgb(pal["text_primary"]), font=f_head)
    badge_txt = f"{mode_tag} · {scene['duration_sec']}s"
    draw.text((max(20, w - 210), 18), badge_txt[:26], fill=hex_to_rgb(pal["accent_primary"]), font=f_tag)

    stage_box = [24, 72, w - 24, int(h * 0.68)]
    draw.rounded_rectangle(stage_box, radius=14, fill=hex_to_rgb(pal["surface"]), outline=hex_to_rgb(pal.get("grid_line", "#1E293B")), width=2)

    asset_rel = scene.get("asset_path")
    asset_placed = False
    if asset_rel:
        cand = Path(asset_rel)
        if not cand.is_absolute():
            cand = project_dir / asset_rel
        if cand.exists() and cand.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            try:
                asset_im = Image.open(cand).convert("RGB")
                box_w = stage_box[2] - stage_box[0] - 24
                box_h = stage_box[3] - stage_box[1] - 24
                asset_im.thumbnail((box_w, box_h))
                ax = stage_box[0] + (stage_box[2] - stage_box[0] - asset_im.width) // 2
                ay = stage_box[1] + (stage_box[3] - stage_box[1] - asset_im.height) // 2
                img.paste(asset_im, (ax, ay))
                asset_placed = True
            except Exception:
                pass

    if not asset_placed:
        y_cur = stage_box[1] + 20
        draw.text((stage_box[0] + 20, y_cur), "VISUAL FRAME PREVIEW", fill=hex_to_rgb(pal["accent_secondary"]), font=f_tag)
        y_cur += 26
        wrap_w = 42 if is_vert else (56 if is_sq else 74)
        for line in textwrap.wrap(scene.get("visual_directive", ""), width=wrap_w)[:7]:
            draw.text((stage_box[0] + 20, y_cur), line, fill=hex_to_rgb(pal["text_primary"]), font=f_body)
            y_cur += 23
        callouts = scene.get("callouts", [])
        if callouts:
            y_cur += 12
            draw.text((stage_box[0] + 20, y_cur), "ANATOMICAL / CLINICAL CALLOUTS", fill=hex_to_rgb(pal["accent_primary"]), font=f_tag)
            y_cur += 24
            cx = stage_box[0] + 20
            for callout in callouts[:6]:
                label = callout[:30]
                cw = min(stage_box[2] - stage_box[0] - 40, max(100, len(label) * 9 + 24))
                if cx + cw > stage_box[2] - 20:
                    cx = stage_box[0] + 20
                    y_cur += 36
                if y_cur + 28 > stage_box[3] - 12:
                    break
                draw.rounded_rectangle(
                    [cx, y_cur, cx + cw, y_cur + 28],
                    radius=6,
                    fill=hex_to_rgb(pal.get("surface_alt", pal["surface"])),
                    outline=hex_to_rgb(pal["accent_primary"]),
                    width=1,
                )
                draw.text((cx + 10, y_cur + 6), label, fill=hex_to_rgb(pal["text_primary"]), font=f_chip)
                cx += cw + 10

    sub_top = int(h * 0.72)
    draw.rounded_rectangle(
        [24, sub_top, w - 24, h - 22],
        radius=12,
        fill=hex_to_rgb(pal.get("surface_alt", pal["surface"])),
        outline=hex_to_rgb(pal.get("grid_line", "#1E293B")),
        width=1,
    )
    caption_text = scene.get("subtitle_text") or scene.get("narration") or scene.get("on_screen_text") or ""
    y_sub = sub_top + 14
    draw.text((40, y_sub), f"SUBTITLE / NARRATION ({project['subtitles']['mode']})", fill=hex_to_rgb(pal["accent_primary"]), font=f_tag)
    y_sub += 24
    sub_wrap = 40 if is_vert else (54 if is_sq else 72)
    for line in textwrap.wrap(caption_text, width=sub_wrap)[:3]:
        draw.text((40, y_sub), line, fill=hex_to_rgb(pal["text_primary"]), font=f_small)
        y_sub += 21
    if scene.get("citation_tag") and project["clinical"].get("show_on_screen_citations"):
        draw.text((40, h - 46), f"Source: {scene['citation_tag']}", fill=hex_to_rgb(pal["accent_secondary"]), font=f_tag)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)


def file_to_data_uri(path: Path, max_dim: int = 768) -> str | None:
    """Encode preview image as a compact JPEG data URI so multi-scene HTML viewers stay lightweight."""
    if not path.exists():
        return None
    try:
        from PIL import Image

        with Image.open(path) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((max_dim, max_dim))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=82, optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"
    except Exception:
        mime = "image/jpeg" if path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build storyboard.md and interactive storyboard_viewer.html.")
    parser.add_argument("project_dir")
    parser.add_argument("--approve", action="store_true", help="Mark storyboard as explicitly approved in project.json.")
    parser.add_argument("--force-previews", action="store_true", help="Regenerate fallback preview stills.")
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
        brand = load_brand_kit(project_dir)
        sb_path = project_dir / "storyboard.json"
        if not sb_path.exists():
            print(f"ERROR: storyboard.json not found in {project_dir}", file=sys.stderr)
            return 2
        sb = load_json(sb_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    scenes: list[dict[str, Any]] = sb.get("scenes", [])
    if not scenes:
        print("ERROR: storyboard.json contains no scenes.", file=sys.stderr)
        return 2

    cursor = 0.0
    any_scene_changed = False
    viewer_scenes: list[dict[str, Any]] = []
    for sc in scenes:
        sid = str(sc.get("scene_id") or "")
        if not is_valid_scene_id(sid):
            print(f"ERROR: Invalid scene_id '{sid}'; must match ^S[0-9]{{2,3}}$ (e.g. S01).", file=sys.stderr)
            return 2
        dur = float(sc.get("duration_sec", 0))
        if dur <= 0:
            print(f"ERROR: Scene {sid} has invalid duration_sec={dur}.", file=sys.stderr)
            return 2
        sc["start_sec"] = round(cursor, 3)
        cursor += dur
        new_hash = scene_content_hash(sc, project, project_dir)
        prev_hash = sc.get("content_hash")
        prev_rendered_hash = sc.get("rendered_hash") or prev_hash
        if prev_hash and prev_hash != new_hash:
            any_scene_changed = True
        sc["content_hash"] = new_hash
        # Invalidate render_status if scene spec changed since last render (prevents stale cache skips!)
        if sc.get("render_status") == "rendered" and prev_rendered_hash != new_hash:
            sc["render_status"] = "previewed"

        preview_rel = sc.get("preview_image") or f"build/previews/{sid}.png"
        try:
            preview_abs = resolve_safe_subpath(project_dir, preview_rel)
        except ValueError as exc:
            print(f"ERROR: Scene {sid} has unsafe preview_image path: {exc}", file=sys.stderr)
            return 2
        preview_rel = str(preview_abs.relative_to(project_dir))

        if args.force_previews or not preview_abs.exists():
            render_fallback_preview_still(sc, project, brand, preview_abs, project_dir)
        sc["preview_image"] = preview_rel
        if sc.get("render_status", "pending") == "pending":
            sc["render_status"] = "previewed"

        v_sc = dict(sc)
        v_sc["preview_data_uri"] = file_to_data_uri(preview_abs)
        viewer_scenes.append(v_sc)

    total_dur = round(cursor, 3)
    sb["scenes"] = scenes
    save_json(sb_path, sb)

    project["scenes"] = scenes
    if args.approve:
        project["stage"] = "storyboard_approved"
        project["gates"]["storyboard_approved"] = True
        project["gates"]["storyboard_approved_at"] = utc_now()
    elif project["gates"].get("storyboard_approved") and not any_scene_changed:
        # Keep existing approved/rendered/mastered/qa_passed stage consistent when rebuilding viewer without edits
        pass
    else:
        project["stage"] = "storyboard_ready"
        if any_scene_changed:
            project["gates"]["storyboard_approved"] = False
    save_project(project_dir, project)

    # 1. Markdown Storyboard Table
    md_lines = [
        f"# Storyboard — {project['title']}",
        "",
        f"- **Mode:** `{project['video']['mode']}`"
        + (f" ({', '.join(project['video']['engines_3d'])})" if project["video"].get("engines_3d") else ""),
        f"- **Format:** `{project['video']['aspect_ratio']}` ({project['video']['width']}×{project['video']['height']} @ {project['video']['fps']} fps)",
        f"- **Total Duration:** `{total_dur:.1f} s` across `{len(scenes)}` scenes",
        f"- **Audio:** `{project['audio']['sound_mode']}` | **Subtitles:** `{project['subtitles']['mode']}`",
        f"- **Specialty:** `{project['clinical']['specialty']}` | **Brand Kit:** `{project['brand_kit']}`",
        "",
        "| Scene | Time | Title | Narration / On-Screen Text | Visual Directive & Callouts | Citation | Preview |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for sc in scenes:
        end_s = sc["start_sec"] + float(sc["duration_sec"])
        txt = _md_cell(sc.get("narration") or sc.get("on_screen_text") or "")
        vis = _md_cell(sc.get("visual_directive", ""))
        callouts = ", ".join(_md_cell(c) for c in sc.get("callouts", []))
        if callouts:
            vis = f"{vis} *(Callouts: {callouts})*"
        md_lines.append(
            f"| `{sc['scene_id']}` | {sc['start_sec']:.1f}–{end_s:.1f}s | {_md_cell(sc['title'])} | {txt} | {vis} | {_md_cell(sc.get('citation_tag') or '—')} | `{sc['preview_image']}` |"
        )
    pedagogy_warnings = lint_storyboard_pedagogy(scenes, project["audio"]["sound_mode"])
    md_lines.append("")
    if pedagogy_warnings:
        md_lines.append("## Pedagogical Pacing & Density Checks (WARN)")
        md_lines.append("")
        for pw in pedagogy_warnings:
            md_lines.append(f"- [WARN] {pw}")
    else:
        md_lines.append("## Pedagogical Pacing & Density Checks (OK)")
        md_lines.append("")
        md_lines.append("- All scenes meet postgraduate pacing (WPM) and visual density (<= 18 on-screen words, <= 4 callouts) targets.")

    md_path = project_dir / "storyboard.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # 2. Interactive HTML Viewer (escape </ to prevent script breakout & escape title HTML)
    template_html = (TEMPLATES_DIR / "storyboard_viewer.html").read_text(encoding="utf-8")
    payload = {
        "title": project["title"],
        "video": project["video"],
        "audio": project["audio"],
        "subtitles": project["subtitles"],
        "clinical": project["clinical"],
        "brand_kit": project["brand_kit"],
        "total_duration_sec": total_dur,
        "pedagogy_warnings": pedagogy_warnings,
        "scenes": viewer_scenes,
    }
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html_out = template_html.replace("__STORYBOARD_JSON__", safe_json).replace("__TITLE__", html.escape(project["title"]))
    html_path = project_dir / "storyboard_viewer.html"
    html_path.write_text(html_out, encoding="utf-8")

    print(f"Storyboard built: {len(scenes)} scenes ({total_dur:.1f}s)")
    print(f"  Markdown : {md_path}")
    print(f"  HTML View: {html_path} ({html_path.stat().st_size // 1024} KB)")
    if pedagogy_warnings:
        print(f"  Pacing/Density: {len(pedagogy_warnings)} warning(s)")
        for pw in pedagogy_warnings[:8]:
            print(f"    [WARN] {pw}")
    else:
        print("  Pacing/Density: OK")
    if args.approve:
        print("  Gate 2   : APPROVED in project.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
