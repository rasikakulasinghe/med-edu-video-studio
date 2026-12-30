#!/usr/bin/env python3
"""Generate glossary-locked .srt, .vtt, and styled burned-in .ass subtitles."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

from clinical_glossary import apply_spelling, correct_text_with_glossary, mixed_spelling_warning, suggest_spelling
from common import (
    gate_2_blocked,
    load_brand_kit,
    load_json,
    load_project,
    save_project,
    subtitle_fingerprint,
    which_any,
)
from overlay import _runs, uncovered_chars
from storyboard_checks import validate_storyboard

NBSP = "\u00a0"
# Subtitle guidelines for adults allow about 17 to 20 characters a second.
MAX_CHARS_PER_SEC = 20.0
_UNITS = (
    r"(?:mmHg|mm|cm2|cm|m2|µm|μm|um|nm|m|kg|mg|µg|μg|mcg|ng|pg|g|mL|dL|L|ml|l|mmol|µmol|μmol|nmol|pmol|mol|mEq|IU|U|units?|"
    r"ms|sec|s|min|h|hours?|days?|weeks?|months?|years?|bpm|Hz|kHz|MHz|kPa|Pa|cmH2O|°C|°F|%|mSv|Gy|kcal|kJ|J|mV|V|mA)"
)


def keep_values_together(text: str) -> str:
    """Join numbers to their unit and comparison sign, so '5 mg' never breaks over two lines or two cues."""
    text = re.sub(r"(\d)\s+(?=" + _UNITS + r"(?:\b|/|(?<=%)|$))", r"\1" + NBSP, text)
    return re.sub(r"([<>≤≥=±~≈])\s+(?=[\d.])", r"\1" + NBSP, text)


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
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return f"&H{alpha_hex}FFFFFF"
    try:
        int(c, 16)
    except ValueError:
        return f"&H{alpha_hex}FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{alpha_hex}{b}{g}{r}".upper()


def _escape_ass_line(line: str) -> str:
    return line.replace("\\", r"\\").replace("{", "(").replace("}", ")")


_ASS_FAMILY = {"NotoSansSinhala": "Noto Sans Sinhala", "NotoSansTamil": "Noto Sans Tamil", "NotoSansMath": "Noto Sans Math"}


def _ass_text(line: str) -> str:
    """Escape a caption line, naming the font for scripts that the caption font lacks."""
    out = []
    for piece, path in _runs(line, False):
        family = _ASS_FAMILY.get(Path(path).stem.split("-")[0])
        clean = _escape_ass_line(piece)
        out.append(f"{{\\fn{family}}}{clean}{{\\r}}" if family else clean)
    return "".join(out)


def caption_font(wanted: str) -> str:
    """Use the brand's font when this machine has it, otherwise the bundled Noto Sans."""
    fc = which_any("fc-list")
    if fc and re.fullmatch(r"[A-Za-z0-9 _-]{1,60}", wanted or ""):
        res = subprocess.run([fc, wanted, "family"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return wanted
    return "Noto Sans"


def reading_speed_warnings(cues: list[dict[str, Any]]) -> list[str]:
    out = []
    for i, cue in enumerate(cues, 1):
        chars = len(" ".join(cue["lines"]))
        rate = chars / max(0.05, cue["end"] - cue["start"])
        if chars > 12 and rate > MAX_CHARS_PER_SEC:
            out.append(
                f"Caption {i} ({cue['start']:.1f} s) needs {rate:.0f} characters a second; most people read up to "
                f"{MAX_CHARS_PER_SEC:.0f}. Lengthen the scene or shorten: \"{' '.join(cue['lines'])[:50]}\""
            )
    return out


def _word_aligned_span(
    words_in_scene: list[dict[str, Any]],
    word_offset: int,
    word_count: int,
) -> tuple[float, float] | None:
    if not words_in_scene or word_count <= 0:
        return None
    end_idx = min(len(words_in_scene) - 1, word_offset + word_count - 1)
    if word_offset >= len(words_in_scene):
        return None
    return float(words_in_scene[word_offset]["start"]), float(words_in_scene[end_idx]["end"])


def balanced_lines(text: str, max_chars: int) -> list[str]:
    """Lines of similar length: the last caption of a sentence is then not a single word."""
    lines = textwrap.wrap(text, width=max_chars, break_on_hyphens=False)
    for width in range(max_chars - 1, max_chars // 2, -1):
        narrower = textwrap.wrap(text, width=width, break_on_hyphens=False)
        if len(narrower) > len(lines) or max(map(len, narrower), default=0) > max_chars:
            break
        lines = narrower
    return lines


def build_cues_from_scenes(
    scenes: list[dict[str, Any]],
    max_chars: int,
    max_lines: int,
    glossary_terms: list[str],
    lock_glossary: bool,
    word_timings: list[dict[str, Any]] | None = None,
    spelling: str = "keep",
) -> tuple[list[dict[str, Any]], int]:
    cues: list[dict[str, Any]] = []
    corrections = 0
    all_words = word_timings or []

    for sc in scenes:
        raw = (sc.get("subtitle_text") or sc.get("narration") or sc.get("on_screen_text") or "").strip()
        if not raw:
            continue
        if lock_glossary and glossary_terms:
            raw, changes = correct_text_with_glossary(raw, glossary_terms)
            corrections += len(changes)
        raw = keep_values_together(apply_spelling(raw, spelling))
        start = float(sc["start_sec"])
        dur = max(0.2, float(sc["duration_sec"]))
        scene_end = start + dur
        window = sc.get("voice_sec")
        if isinstance(window, (list, tuple)) and len(window) == 2 and sc.get("narration"):
            # A generated voice is placed inside its scene; captions follow the speech, not the silence around it.
            scene_start, start = start, start + float(window[0])
            dur = max(0.2, min(scene_end, scene_start + float(window[1]) + 0.3) - start)
            scene_end = start + dur

        wrapped_all = balanced_lines(raw, max_chars)
        groups = [wrapped_all[i : i + max_lines] for i in range(0, len(wrapped_all), max_lines)]
        if not groups:
            continue

        # Check if word-level timings exist within this scene's window and match group word counts reasonably
        scene_words = [w for w in all_words if start - 0.15 <= float(w.get("start", -1)) < scene_end]
        total_group_words = sum(len(" ".join(g).split()) for g in groups)
        use_word_sync = (
            len(scene_words) >= 2
            and total_group_words > 0
            and abs(len(scene_words) - total_group_words) <= max(2, int(total_group_words * 0.25))
        )

        if use_word_sync:
            w_cursor = 0
            for idx, grp in enumerate(groups):
                g_words = max(1, len(" ".join(grp).split()))
                span = _word_aligned_span(scene_words, w_cursor, g_words)
                w_cursor += g_words
                if span is not None:
                    c_start = max(start, span[0])
                    c_end = min(scene_end, max(c_start + 0.15, span[1]))
                else:
                    c_start = cues[-1]["end"] + 0.02 if cues else start
                    c_end = scene_end
                cues.append({"start": round(c_start, 3), "end": round(c_end, 3), "lines": grp})
        else:
            weights = [max(4, sum(len(line) for line in grp)) for grp in groups]
            total_wt = sum(weights)
            cursor = start
            for idx, (grp, wt) in enumerate(zip(groups, weights)):
                slice_dur = dur * (wt / total_wt)
                c_start = cursor
                next_start = scene_end if idx == len(groups) - 1 else (cursor + slice_dur)
                gap = 0.04 if (next_start - c_start) > 0.25 else 0.01
                c_end = max(c_start + 0.05, min(scene_end, next_start - gap))
                cues.append({"start": round(c_start, 3), "end": round(c_end, 3), "lines": grp})
                cursor = next_start

    # Enforce strict monotonic non-overlapping cue boundaries
    for i in range(len(cues) - 1):
        if cues[i]["end"] >= cues[i + 1]["start"]:
            cues[i]["end"] = round(max(cues[i]["start"] + 0.05, cues[i + 1]["start"] - 0.02), 3)
    for cue in cues:
        cue["lines"] = [line.replace(NBSP, " ") for line in cue["lines"]]

    return cues, corrections


def main() -> int:
    parser = argparse.ArgumentParser(description="Build glossary-locked medical subtitles (.srt, .vtt, .ass).")
    parser.add_argument("project_dir")
    parser.add_argument(
        "--spelling", choices=["keep", "british", "american"],
        help="Spelling of the subtitles (remembered). 'keep' leaves the author's words alone.",
    )
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    try:
        project = load_project(project_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    sub_cfg = project.get("subtitles", {})
    mode = sub_cfg.get("mode", "off")
    if mode == "off":
        print("Subtitles disabled (mode=off); nothing to generate.")
        return 0

    if args.spelling:
        sub_cfg["spelling"] = args.spelling
    spelling = sub_cfg.get("spelling", "keep")

    brand = load_brand_kit(project_dir)
    glossary_path = project_dir / "glossary.json"
    terms = load_json(glossary_path).get("terms", []) if glossary_path.exists() else []

    words_path = project_dir / "build" / "words.json"
    word_timings = []
    if words_path.exists():
        wdata = load_json(words_path)
        if wdata.get("source") == "whisper":
            word_timings = wdata.get("words", [])

    sb_path = project_dir / "storyboard.json"
    scenes = load_json(sb_path).get("scenes", []) if sb_path.exists() else project.get("scenes", [])
    if not scenes:
        print("ERROR: No scenes found in storyboard.json or project.json.", file=sys.stderr)
        return 2
    errors, _ = validate_storyboard(project, scenes, project_dir, need_media=False)
    if errors:
        print("ERROR: storyboard.json has problems to fix:\n  - " + "\n  - ".join(errors), file=sys.stderr)
        return 2
    if gate_2_blocked(project, scenes, project_dir):
        return 3
    cursor = 0.0
    for sc in scenes:
        sc["start_sec"] = round(cursor, 3)
        cursor += float(sc["duration_sec"])

    max_chars = int(sub_cfg.get("max_chars_per_line", 42))
    max_lines = int(sub_cfg.get("max_lines", 2))
    lock_glossary = bool(sub_cfg.get("glossary_lock", True))

    cues, corrections = build_cues_from_scenes(
        scenes, max_chars, max_lines, terms, lock_glossary, word_timings=word_timings, spelling=spelling
    )

    everything = " ".join(" ".join(c["lines"]) for c in cues)
    if mode in {"burned_in", "both"} and uncovered_chars(everything):
        print(f"ERROR: no available font can draw these caption characters: {uncovered_chars(everything)[:20]}", file=sys.stderr)
        return 2

    out_dir = project_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    srt_lines: list[str] = []
    for idx, cue in enumerate(cues, 1):
        srt_lines.append(str(idx))
        srt_lines.append(f"{fmt_srt_time(cue['start'])} --> {fmt_srt_time(cue['end'])}")
        srt_lines.extend(cue["lines"])
        srt_lines.append("")
    srt_path = out_dir / "subtitles.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    vtt_lines = ["WEBVTT", ""]
    for cue in cues:
        vtt_lines.append(f"{fmt_vtt_time(cue['start'])} --> {fmt_vtt_time(cue['end'])}")
        vtt_lines.extend(cue["lines"])
        vtt_lines.append("")
    vtt_path = out_dir / "subtitles.vtt"
    vtt_path.write_text("\n".join(vtt_lines), encoding="utf-8")

    w = int(project["video"]["width"])
    h = int(project["video"]["height"])
    aspect = project["video"]["aspect_ratio"]
    is_vertical = aspect == "9:16"
    # Scale ASS typography and margins cleanly across 720p, 1080p, 4K, and 1:1
    scale = min(w, h) / 1080.0
    font_name = caption_font(str(brand.get("typography", {}).get("body_font", "Inter")))
    base_font = 48 if is_vertical else (42 if aspect == "1:1" else 44)
    font_size = max(20, int(round(base_font * scale)))
    outline_px = max(6, int(round(12 * scale)))
    margin_lr = max(32, int(round(64 * scale)))
    base_margin_v = int(brand.get("layout", {}).get("safe_margin_9_16_bottom_px", 280)) if is_vertical else 68
    margin_v = max(28, int(round(base_margin_v * scale)))
    primary_ass = hex_to_ass_bgr(brand["palette"].get("text_primary", "#F8FAFC"), "00")
    back_ass = hex_to_ass_bgr(brand["palette"].get("background", "#0B1220"), "30")

    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: MedicalCaption,{font_name},{font_size},{primary_ass},&H0000FFFF,{back_ass},{back_ass},0,0,0,0,100,100,0,0,3,{outline_px},0,2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass_events = []
    for cue in cues:
        text_escaped = "\\N".join(_ass_text(line) for line in cue["lines"])
        ass_events.append(
            f"Dialogue: 0,{fmt_ass_time(cue['start'])},{fmt_ass_time(cue['end'])},MedicalCaption,,0,0,0,,{text_escaped}"
        )
    ass_path = project_dir / "build" / "captions_burned.ass"
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(ass_header + "\n".join(ass_events) + "\n", encoding="utf-8")

    project["subtitles"]["built_for"] = subtitle_fingerprint(project, scenes)
    save_project(project_dir, project)

    checks = reading_speed_warnings(cues)
    checks += [f"Check the spelling of '{a}': the glossary has '{b}'. Not changed." for a, b in suggest_spelling(everything, terms)]
    mixed = mixed_spelling_warning(everything)
    if mixed:
        checks.append(mixed)
    checks_path = project_dir / "build" / "subtitle_checks.txt"
    if checks:
        checks_path.write_text("\n".join(checks) + "\n", encoding="utf-8")
    else:
        checks_path.unlink(missing_ok=True)

    print(f"Subtitles built: {len(cues)} cues ({corrections} letter-case corrections)")
    for c in checks[:12]:
        print(f"  [WARN] {c}")
    if len(checks) > 12:
        print(f"  ... {len(checks) - 12} more in {checks_path}")
    print(f"  SRT : {srt_path}")
    print(f"  VTT : {vtt_path}")
    print(f"  ASS : {ass_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
