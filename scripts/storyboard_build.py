#!/usr/bin/env python3
"""Build text (storyboard.md) and interactive visual (storyboard_viewer.html) previews."""

from __future__ import annotations

import argparse
import base64
import json
import textwrap
from pathlib import Path
from typing import Any

from common import (
    TEMPLATES_DIR,
    hex_to_rgb,
    load_brand_kit,
    load_json,
    load_project,
    save_json,
    save_project,
    scene_content_hash,
    utc_now,
)


def render_fallback_preview_still(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    out_png: Path,
    project_dir: Path,
) -> None:
    """Create a branded preview frame (compositing scene asset if available) via Pillow."""
    from PIL import Image, ImageDraw

    is_vert = project["video"]["aspect_ratio"] == "9:16"
    w, h = (540, 960) if is_vert else (960, 540)
    pal = brand["palette"]
    img = Image.new("RGB", (w, h), hex_to_rgb(pal["background"]))
    draw = ImageDraw.Draw(img)

    # Subtle grid
    grid_rgb = hex_to_rgb(pal.get("grid_line", "#1E293B"))
    for gx in range(0, w, 48):
        draw.line([(gx, 0), (gx, h)], fill=grid_rgb, width=1)
    for gy in range(0, h, 48):
        draw.line([(0, gy), (w, gy)], fill=grid_rgb, width=1)

    # Top header bar
    draw.rectangle([0, 0, w, 54], fill=hex_to_rgb(pal["surface"]))
    draw.rectangle([0, 52, w, 56], fill=hex_to_rgb(pal["accent_primary"]))
    mode_tag = scene.get("engine_override") or project["video"]["mode"]
    draw.text((24, 18), f"{scene['scene_id']}  |  {scene['title']}", fill=hex_to_rgb(pal["text_primary"]))
    draw.text((w - 220, 18), f"{mode_tag} · {scene['duration_sec']}s", fill=hex_to_rgb(pal["accent_primary"]))

    # Optional asset thumbnail in visual stage area
    stage_box = [28, 74, w - 28, int(h * 0.68)]
    draw.rounded_rectangle(stage_box, radius=14, fill=hex_to_rgb(pal["surface"]), outline=hex_to_rgb(pal["grid_line"]), width=2)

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
        # Render structured visual directive + callout chips inside stage
        y_cur = stage_box[1] + 22
        draw.text((stage_box[0] + 20, y_cur), "VISUAL FRAME PREVIEW:", fill=hex_to_rgb(pal["accent_secondary"]))
        y_cur += 26
        for line in textwrap.wrap(scene.get("visual_directive", ""), width=54 if is_vert else 92)[:8]:
            draw.text((stage_box[0] + 20, y_cur), line, fill=hex_to_rgb(pal["text_primary"]))
            y_cur += 20
        callouts = scene.get("callouts", [])
        if callouts:
            y_cur += 14
            draw.text((stage_box[0] + 20, y_cur), "ANATOMICAL / CLINICAL CALLOUTS:", fill=hex_to_rgb(pal["accent_primary"]))
            y_cur += 24
            cx = stage_box[0] + 20
            for callout in callouts[:6]:
                cw = min(240, max(96, len(callout) * 8 + 24))
                if cx + cw > stage_box[2] - 20:
                    cx = stage_box[0] + 20
                    y_cur += 34
                draw.rounded_rectangle([cx, y_cur, cx + cw, y_cur + 26], radius=6, fill=hex_to_rgb(pal["surface_alt"]), outline=hex_to_rgb(pal["accent_primary"]), width=1)
                draw.text((cx + 10, y_cur + 6), callout[:28], fill=hex_to_rgb(pal["text_primary"]))
                cx += cw + 10

    # Lower third / subtitle preview strip
    sub_top = int(h * 0.72)
    draw.rounded_rectangle([28, sub_top, w - 28, h - 24], radius=12, fill=hex_to_rgb(pal["surface_alt"]), outline=hex_to_rgb(pal["grid_line"]), width=1)
    caption_text = scene.get("subtitle_text") or scene.get("narration") or scene.get("on_screen_text") or ""
    y_sub = sub_top + 16
    draw.text((44, y_sub), f"SUBTITLE / NARRATION ({project['subtitles']['mode']}):", fill=hex_to_rgb(pal["accent_primary"]))
    y_sub += 22
    for line in textwrap.wrap(caption_text, width=48 if is_vert else 88)[:4]:
        draw.text((44, y_sub), line, fill=hex_to_rgb(pal["text_primary"]))
        y_sub += 19
    if scene.get("citation_tag") and project["clinical"].get("show_on_screen_citations"):
        draw.text((44, h - 46), f"Source: {scene['citation_tag']}", fill=hex_to_rgb(pal["accent_secondary"]))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)


def file_to_data_uri(path: Path) -> str | None:
    if not path.exists():
        return None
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
    project = load_project(project_dir)
    brand = load_brand_kit(project_dir)

    sb_path = project_dir / "storyboard.json"
    if not sb_path.exists():
        raise FileNotFoundError(f"storyboard.json not found in {project_dir}")
    sb = load_json(sb_path)
    scenes: list[dict[str, Any]] = sb.get("scenes", [])
    if not scenes:
        raise ValueError("storyboard.json contains no scenes.")

    # Recalculate sequential start_sec & content hashes
    cursor = 0.0
    viewer_scenes: list[dict[str, Any]] = []
    for sc in scenes:
        sc["start_sec"] = round(cursor, 3)
        dur = float(sc["duration_sec"])
        cursor += dur
        sc["content_hash"] = scene_content_hash(sc, project)

        preview_rel = sc.get("preview_image") or f"build/previews/{sc['scene_id']}.png"
        preview_abs = project_dir / preview_rel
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
    project["stage"] = "storyboard_approved" if args.approve else "storyboard_ready"
    if args.approve:
        project["gates"]["storyboard_approved"] = True
        project["gates"]["storyboard_approved_at"] = utc_now()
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
        txt = (sc.get("narration") or sc.get("on_screen_text") or "").replace("\n", " ")
        vis = sc.get("visual_directive", "").replace("\n", " ")
        callouts = ", ".join(sc.get("callouts", []))
        if callouts:
            vis = f"{vis} *(Callouts: {callouts})*"
        md_lines.append(
            f"| `{sc['scene_id']}` | {sc['start_sec']:.1f}–{end_s:.1f}s | {sc['title']} | {txt} | {vis} | {sc.get('citation_tag') or '—'} | `{sc['preview_image']}` |"
        )
    md_path = project_dir / "storyboard.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # 2. Interactive HTML Viewer
    template_html = (TEMPLATES_DIR / "storyboard_viewer.html").read_text(encoding="utf-8")
    payload = {
        "title": project["title"],
        "video": project["video"],
        "audio": project["audio"],
        "subtitles": project["subtitles"],
        "clinical": project["clinical"],
        "brand_kit": project["brand_kit"],
        "total_duration_sec": total_dur,
        "scenes": viewer_scenes,
    }
    html_out = (
        template_html.replace("__TITLE__", project["title"])
        .replace("__STORYBOARD_JSON__", json.dumps(payload, ensure_ascii=False))
    )
    html_path = project_dir / "storyboard_viewer.html"
    html_path.write_text(html_out, encoding="utf-8")

    print(f"Storyboard built: {len(scenes)} scenes ({total_dur:.1f}s)")
    print(f"  Markdown : {md_path}")
    print(f"  HTML View: {html_path}")
    if args.approve:
        print("  Gate 2   : APPROVED in project.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
