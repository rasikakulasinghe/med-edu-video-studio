#!/usr/bin/env python3
"""Build text (storyboard.md) and interactive visual (storyboard_viewer.html) previews."""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import sys
from pathlib import Path
from typing import Any

from common import (
    TEMPLATES_DIR,
    approval_problem,
    approve_storyboard,
    callout_texts,
    hex_to_rgb,
    lint_storyboard_pedagogy,
    load_brand_kit,
    load_project,
    load_storyboard,
    resolve_safe_subpath,
    save_json,
    save_project,
    scene_content_hash,
    scene_preview_hash,
    settings_not_asked,
    unresolved_markers,
)
from overlay import draw_text, line_height, text_width, wrap_px
from storyboard_checks import validate_storyboard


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
    """Draw a planning card for a scene whose real engine is not available here."""
    from PIL import Image, ImageDraw

    aspect = project["video"]["aspect_ratio"]
    w, h = preview_dimensions(aspect)
    pal = brand["palette"]
    img = Image.new("RGB", (w, h), hex_to_rgb(pal["background"]))
    draw = ImageDraw.Draw(img)

    grid_rgb = hex_to_rgb(pal.get("grid_line", "#1E293B"))
    for gx in range(0, w, 48):
        draw.line([(gx, 0), (gx, h)], fill=grid_rgb, width=1)
    for gy in range(0, h, 48):
        draw.line([(0, gy), (w, gy)], fill=grid_rgb, width=1)

    draw.rectangle([0, 0, w, 54], fill=hex_to_rgb(pal["surface"]))
    draw.rectangle([0, 52, w, 56], fill=hex_to_rgb(pal["accent_primary"]))
    mode_tag = scene.get("engine_override") or project["video"]["mode"]
    badge_txt = f"{mode_tag} · {scene['duration_sec']}s"
    badge_w = text_width(badge_txt, 14, True)
    head = wrap_px(f"{scene['scene_id']} | {scene['title']}", w - badge_w - 60, 19, True, max_lines=1)
    draw_text(draw, (20, 13), head[0], hex_to_rgb(pal["text_primary"]), 19, True)
    draw_text(draw, (w - badge_w - 20, 17), badge_txt, hex_to_rgb(pal["accent_primary"]), 14, True)

    stage_box = [24, 72, w - 24, int(h * 0.68)]
    draw.rounded_rectangle(stage_box, radius=14, fill=hex_to_rgb(pal["surface"]), outline=hex_to_rgb(pal.get("grid_line", "#1E293B")), width=2)

    x0, inner = stage_box[0] + 20, stage_box[2] - stage_box[0] - 40
    y_cur = stage_box[1] + 16
    draw_text(draw, (x0, y_cur), "PLAN ONLY: this scene could not be drawn here", hex_to_rgb(pal["accent_secondary"]), 14, True)
    y_cur += 26
    for line in wrap_px(scene.get("visual_directive", ""), inner, 16, max_lines=7):
        draw_text(draw, (x0, y_cur), line, hex_to_rgb(pal["text_primary"]), 16)
        y_cur += line_height(16)
    y_cur += 12
    cx = x0
    for label in callout_texts(scene)[:6]:
        label = wrap_px(label, inner - 24, 14, True, max_lines=1)[0]
        cw = text_width(label, 14, True) + 22
        if cx + cw > x0 + inner:
            cx = x0
            y_cur += 36
        if y_cur + 28 > stage_box[3] - 12:
            break
        draw.rounded_rectangle(
            [cx, y_cur, cx + cw, y_cur + 28], radius=6, width=1,
            fill=hex_to_rgb(pal.get("surface_alt", pal["surface"])), outline=hex_to_rgb(pal["accent_primary"]),
        )
        draw_text(draw, (cx + 11, y_cur + 4), label, hex_to_rgb(pal["text_primary"]), 14, True)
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
    y_sub = sub_top + 12
    draw_text(draw, (40, y_sub), f"SUBTITLE / NARRATION ({project['subtitles']['mode']})", hex_to_rgb(pal["accent_primary"]), 14, True)
    y_sub += 24
    for line in wrap_px(caption_text, w - 80, 14, max_lines=3):
        draw_text(draw, (40, y_sub), line, hex_to_rgb(pal["text_primary"]), 14)
        y_sub += line_height(14)
    if scene.get("citation_tag") and project["clinical"].get("show_on_screen_citations"):
        draw_text(draw, (40, h - 46), f"Source: {scene['citation_tag']}", hex_to_rgb(pal["accent_secondary"]), 14, True)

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


def write_sheets(scenes: list[dict[str, Any]], project: dict[str, Any], project_dir: Path, per_sheet: int = 6) -> list[Path]:
    """All previews in one or a few pictures: easy to look at on a phone and in the chat, and cheaper than one file per scene."""
    from PIL import Image, ImageDraw

    for old in project_dir.glob("storyboard_sheet_*.jpg"):
        old.unlink()
    cols, width = (3, 480) if project["video"]["aspect_ratio"] == "9:16" else (2, 760)
    out: list[Path] = []
    for start in range(0, len(scenes), per_sheet):
        cells = []
        for sc in scenes[start : start + per_sheet]:
            with Image.open(project_dir / sc["preview_image"]) as raw:
                im = raw.convert("RGB")
            cells.append((sc, im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)))
        cell_h = max(im.height for _, im in cells) + 34
        used = min(cols, len(cells))
        sheet = Image.new("RGB", (used * width, -(-len(cells) // cols) * cell_h), (20, 24, 32))
        draw = ImageDraw.Draw(sheet)
        for i, (sc, im) in enumerate(cells):
            x, y = i % cols * width, i // cols * cell_h
            sheet.paste(im, (x, y + 34))
            head = wrap_px(f"{sc['scene_id']}  {sc['title']}", width - 20, 18, True, max_lines=1)[0]
            draw_text(draw, (x + 10, y + 5), head, (241, 245, 249), 18, True)
        path = project_dir / f"storyboard_sheet_{start // per_sheet + 1}.jpg"
        sheet.save(path, quality=88)
        out.append(path)
    return out


def has_real_preview(scene: dict[str, Any], project: dict[str, Any], project_dir: Path) -> bool:
    """True when the scene has a picture by its real engine that shows it as it is now."""
    rel = scene.get("preview_image")
    return bool(rel) and (project_dir / rel).is_file() and scene.get("preview_hash") == scene_preview_hash(scene, project, project_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build storyboard.md and interactive storyboard_viewer.html.")
    parser.add_argument("project_dir")
    parser.add_argument("--approve", action="store_true", help="Mark storyboard as explicitly approved in project.json.")
    parser.add_argument("--idea", default="", help="Title of the idea the user picked, if project_init.py did not record it (Gate 1).")
    parser.add_argument(
        "--without-previews", action="store_true",
        help="With --approve: the user was told that some scenes have only a planning card, and approved them anyway.",
    )
    parser.add_argument("--force-previews", action="store_true", help="Regenerate fallback preview stills.")
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
        brand = load_brand_kit(project_dir)
        sb_path = project_dir / "storyboard.json"
        sb = load_storyboard(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    scenes: list[dict[str, Any]] = sb.get("scenes", [])
    errors, check_warnings = validate_storyboard(project, scenes, project_dir)
    if errors:
        print(f"ERROR: storyboard.json has {len(errors)} problem(s) to fix:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 2

    markers = unresolved_markers(project_dir)
    if args.approve and markers:
        found = ", ".join(f"{name} ({n})" for name, n in markers.items())
        print(
            f"BLOCKED: cannot approve while facts are marked TODO, TBD or UNVERIFIED: {found}. "
            "Check each one against a source, or take the claim out.",
            file=sys.stderr,
        )
        return 3
    if args.idea.strip():
        project["gates"].update(idea_approved=True, selected_idea_title=args.idea.strip())
        save_project(project_dir, project)
    if args.approve and not project["gates"].get("idea_approved"):
        print(
            "BLOCKED (Gate 1): no idea is recorded. Ask the user which idea to use, then run storyboard_build.py "
            f'{project_dir} --idea "<the picked idea>" --approve.',
            file=sys.stderr,
        )
        return 3
    unseen = [str(s["scene_id"]) for s in scenes if not has_real_preview(s, project, project_dir)]
    if args.approve and unseen and not args.without_previews:
        print(
            f"BLOCKED (Gate 2): the user cannot have seen {', '.join(unseen)} as it is now. Run render_orchestrator.py {project_dir} --preview, "
            "build the storyboard again and show it. If the engine is missing and the user agrees to planning cards, add --without-previews.",
            file=sys.stderr,
        )
        return 3

    cursor = 0.0
    viewer_scenes: list[dict[str, Any]] = []
    for sc in scenes:
        sid = str(sc["scene_id"])
        dur = float(sc["duration_sec"])
        sc["start_sec"] = round(cursor, 3)
        cursor += dur
        new_hash = scene_content_hash(sc, project, project_dir)
        sc["content_hash"] = new_hash
        # A changed scene is no longer rendered, and its old preview no longer shows what will be made.
        if sc.get("render_status") == "rendered" and sc.get("rendered_hash") != new_hash:
            sc["render_status"] = "previewed"

        preview_rel = sc.get("preview_image") or f"build/previews/{sid}.png"
        try:
            preview_abs = resolve_safe_subpath(project_dir, preview_rel)
        except ValueError as exc:
            print(f"ERROR: Scene {sid} has unsafe preview_image path: {exc}", file=sys.stderr)
            return 2
        preview_rel = str(preview_abs.relative_to(project_dir))

        # A planning card costs nothing, so it always follows the storyboard; a real picture stays until it is drawn again.
        if args.force_previews or not preview_abs.exists() or not sc.get("preview_hash"):
            render_fallback_preview_still(sc, project, brand, preview_abs, project_dir)
            sc["preview_hash"] = None
        elif sc["preview_hash"] != scene_preview_hash(sc, project, project_dir):
            check_warnings.append(f"Scene {sid}: its preview shows an earlier version; run render_orchestrator.py --preview --scenes {sid}.")
        if sc.get("unpointed_labels"):
            check_warnings.append(f"Scene {sid}: no pointer for {', '.join(sc['unpointed_labels'])} (cut away, out of view, or not in the model).")
        sc["preview_image"] = preview_rel
        if sc.get("render_status", "pending") == "pending" and sc.get("preview_hash"):
            sc["render_status"] = "previewed"

        v_sc = dict(sc)
        v_sc["callouts"] = callout_texts(sc)
        v_sc["preview_data_uri"] = file_to_data_uri(preview_abs)
        viewer_scenes.append(v_sc)

    total_dur = round(cursor, 3)
    sb["scenes"] = scenes
    save_json(sb_path, sb)

    project["scenes"] = scenes
    reopened: str | None = None
    if args.approve:
        project["stage"] = "storyboard_approved"
        approve_storyboard(project, scenes, project_dir)
    elif project["gates"].get("storyboard_approved"):
        reopened = approval_problem(project, scenes, project_dir)
        if reopened:
            project["stage"] = "storyboard_ready"
            project["gates"]["storyboard_approved"] = False
    else:
        project["stage"] = "storyboard_ready"
    save_project(project_dir, project)

    not_asked = settings_not_asked(project)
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
        *([f"- **Not asked yet:** {'; '.join(not_asked)}", ""] if not_asked else []),
        "| Scene | Time | Title | Narration / On-Screen Text | Visual Directive & Callouts | Citation | Preview |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for sc in scenes:
        end_s = sc["start_sec"] + float(sc["duration_sec"])
        txt = _md_cell(sc.get("narration") or sc.get("on_screen_text") or "")
        vis = _md_cell(sc.get("visual_directive", ""))
        callouts = ", ".join(_md_cell(c) for c in callout_texts(sc))
        if callouts:
            vis = f"{vis} *(Callouts: {callouts})*"
        md_lines.append(
            f"| `{sc['scene_id']}` | {sc['start_sec']:.1f}–{end_s:.1f}s | {_md_cell(sc['title'])} | {txt} | {vis} | {_md_cell(sc.get('citation_tag') or '—')} | `{sc['preview_image']}` |"
        )
    pedagogy_warnings = lint_storyboard_pedagogy(scenes, project["audio"]["sound_mode"])
    if markers:
        check_warnings.append("Facts still marked TODO, TBD or UNVERIFIED: " + ", ".join(f"{k} ({v})" for k, v in markers.items()))
    if check_warnings:
        md_lines += ["", "## Storyboard Checks (WARN)", ""] + [f"- [WARN] {cw}" for cw in check_warnings]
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
        "not_asked": not_asked,
        "total_duration_sec": total_dur,
        "pedagogy_warnings": check_warnings + pedagogy_warnings,
        "scenes": viewer_scenes,
    }
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html_out = template_html.replace("__STORYBOARD_JSON__", safe_json).replace("__TITLE__", html.escape(project["title"]))
    html_path = project_dir / "storyboard_viewer.html"
    html_path.write_text(html_out, encoding="utf-8")

    print(f"Storyboard built: {len(scenes)} scenes ({total_dur:.1f}s)")
    print(f"  Markdown : {md_path}")
    sheets = write_sheets(scenes, project, project_dir)
    print(f"  Pictures : {', '.join(str(p) for p in sheets)}")
    print(f"  HTML View: {html_path} ({html_path.stat().st_size // 1024} KB)")
    if pedagogy_warnings:
        print(f"  Pacing/Density: {len(pedagogy_warnings)} warning(s)")
        for pw in pedagogy_warnings[:8]:
            print(f"    [WARN] {pw}")
    else:
        print("  Pacing/Density: OK")
    for cw in check_warnings[:12]:
        print(f"  [WARN] {cw}")
    if len(check_warnings) > 12:
        print(f"  ... and {len(check_warnings) - 12} more in storyboard.md")
    if unseen:
        print(f"  Previews : {len(scenes) - len(unseen)} of {len(scenes)} are real pictures of the present version; missing: {', '.join(unseen)}")
    if not_asked:
        print(f"  Not asked: {'; '.join(not_asked)}. Name these when you ask for approval.")
    if reopened:
        print(f"  Gate 2   : REOPENED ({reopened}); show the new version and ask for approval again.")
    if args.approve:
        print("  Gate 2   : APPROVED in project.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
