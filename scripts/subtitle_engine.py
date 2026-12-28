#!/usr/bin/env python3
"""Generate glossary-locked .srt, .vtt, and styled burned-in .ass subtitles."""

from __future__ import annotations

import argparse
import textwrap
from pathlib import Path
from typing import Any

from clinical_glossary import correct_text_with_glossary
from common import load_brand_kit, load_json, load_project


def fmt_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_vtt_time(seconds: float) -> str:
    return fmt_srt_time(seconds).replace(",", ".")


def fmt_ass_time(seconds: float) -> str:
    cs = int(round(max(0.0, seconds) * 100))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def hex_to_ass_bgr(hex_color: str, alpha_hex: str = "00") -> str:
    c = hex_color.strip().lstrip("#")
    if len(c) != 6:
        return f"&H{alpha_hex}FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{alpha_hex}{b}{g}{r}".upper()


def wrap_caption(text: str, max_chars: int, max_lines: int) -> list[str]:
    lines = textwrap.wrap(text.strip(), width=max_chars)
    if len(lines) <= max_lines:
        return lines
    # Chunk into balanced multi-cue pieces handled by caller; here truncate safely if single cue
    return lines[:max_lines]


def build_cues_from_scenes(
    scenes: list[dict[str, Any]],
    max_chars: int,
    max_lines: int,
    glossary_terms: list[str],
    lock_glossary: bool,
) -> tuple[list[dict[str, Any]], int]:
    cues: list[dict[str, Any]] = []
    corrections = 0
    for sc in scenes:
        raw = (sc.get("subtitle_text") or sc.get("narration") or sc.get("on_screen_text") or "").strip()
        if not raw:
            continue
        if lock_glossary and glossary_terms:
            raw, changes = correct_text_with_glossary(raw, glossary_terms)
            corrections += len(changes)
        start = float(sc["start_sec"])
        dur = float(sc["duration_sec"])
        wrapped_all = textwrap.wrap(raw, width=max_chars)
        groups = [wrapped_all[i : i + max_lines] for i in range(0, len(wrapped_all), max_lines)]
        if not groups:
            continue
        slice_dur = dur / len(groups)
        for idx, grp in enumerate(groups):
            c_start = start + idx * slice_dur
            c_end = min(start + dur, c_start + slice_dur - 0.04)
            cues.append({"start": round(c_start, 3), "end": round(max(c_start + 0.3, c_end), 3), "lines": grp})
    return cues, corrections


def main() -> int:
    parser = argparse.ArgumentParser(description="Build glossary-locked medical subtitles (.srt, .vtt, .ass).")
    parser.add_argument("project_dir")
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    project = load_project(project_dir)
    sub_cfg = project.get("subtitles", {})
    mode = sub_cfg.get("mode", "off")
    if mode == "off":
        print("Subtitles disabled (mode=off); nothing to generate.")
        return 0

    brand = load_brand_kit(project_dir)
    glossary_path = project_dir / "glossary.json"
    terms = load_json(glossary_path).get("terms", []) if glossary_path.exists() else []

    sb_path = project_dir / "storyboard.json"
    scenes = load_json(sb_path).get("scenes", []) if sb_path.exists() else project.get("scenes", [])
    if not scenes:
        print("ERROR: No scenes found in storyboard.json or project.json.")
        return 2

    max_chars = int(sub_cfg.get("max_chars_per_line", 42))
    max_lines = int(sub_cfg.get("max_lines", 2))
    lock_glossary = bool(sub_cfg.get("glossary_lock", True))

    cues, corrections = build_cues_from_scenes(scenes, max_chars, max_lines, terms, lock_glossary)

    out_dir = project_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    # SRT
    srt_lines: list[str] = []
    for idx, cue in enumerate(cues, 1):
        srt_lines.append(str(idx))
        srt_lines.append(f"{fmt_srt_time(cue['start'])} --> {fmt_srt_time(cue['end'])}")
        srt_lines.extend(cue["lines"])
        srt_lines.append("")
    srt_path = out_dir / "subtitles.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # VTT
    vtt_lines = ["WEBVTT", ""]
    for cue in cues:
        vtt_lines.append(f"{fmt_vtt_time(cue['start'])} --> {fmt_vtt_time(cue['end'])}")
        vtt_lines.extend(cue["lines"])
        vtt_lines.append("")
    vtt_path = out_dir / "subtitles.vtt"
    vtt_path.write_text("\n".join(vtt_lines), encoding="utf-8")

    # Styled ASS for burned-in rendering
    w = int(project["video"]["width"])
    h = int(project["video"]["height"])
    is_vertical = project["video"]["aspect_ratio"] == "9:16"
    font_name = brand.get("typography", {}).get("body_font", "Inter")
    font_size = 44 if not is_vertical else 48
    margin_v = 68 if not is_vertical else int(brand.get("layout", {}).get("safe_margin_9_16_bottom_px", 280))
    primary_ass = hex_to_ass_bgr(brand["palette"].get("text_primary", "#F8FAFC"), "00")
    back_ass = hex_to_ass_bgr(brand["palette"].get("background", "#0B1220"), "30")

    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: MedicalCaption,{font_name},{font_size},{primary_ass},&H0000FFFF,{back_ass},{back_ass},0,0,0,0,100,100,0,0,3,12,0,2,64,64,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass_events = []
    for cue in cues:
        text_escaped = "\\N".join(cue["lines"]).replace("{", "(").replace("}", ")")
        ass_events.append(
            f"Dialogue: 0,{fmt_ass_time(cue['start'])},{fmt_ass_time(cue['end'])},MedicalCaption,,0,0,0,,{text_escaped}"
        )
    ass_path = project_dir / "build" / "captions_burned.ass"
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(ass_header + "\n".join(ass_events) + "\n", encoding="utf-8")

    print(f"Subtitles built: {len(cues)} cues ({corrections} glossary corrections)")
    print(f"  SRT : {srt_path}")
    print(f"  VTT : {vtt_path}")
    print(f"  ASS : {ass_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
