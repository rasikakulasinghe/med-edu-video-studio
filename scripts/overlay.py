#!/usr/bin/env python3
"""Text drawing with script fallback, and the title / label / source frame shared by still, clip and Blender scenes."""

from __future__ import annotations

import functools
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from common import _open_font, callout_text, font_files, hex_to_rgb

# Characters that join their neighbours and must stay in the same font run.
_JOINERS = {"\u200c", "\u200d", "\ufe0e", "\ufe0f"}


@functools.lru_cache(maxsize=8192)
def _font_has(path: str, ch: str) -> bool:
    """True when the font really draws this character instead of its empty 'missing glyph' box."""
    font = _open_font(path, 32)
    missing = font.getmask("\U0010fffe")
    glyph = font.getmask(ch)
    return glyph.size != missing.size or bytes(glyph) != bytes(missing)


def _neutral(ch: str) -> bool:
    return ch.isspace() or ch in _JOINERS or unicodedata.category(ch) in {"Mn", "Mc", "Me", "Cf"}


def font_for(ch: str, bold: bool = False) -> str | None:
    return next((p for p in font_files(bold) if _font_has(p, ch)), None)


def uncovered_chars(text: str) -> str:
    """Characters that would be drawn as an empty box."""
    return "".join(sorted({c for c in text if not _neutral(c) and font_for(c) is None}))


@functools.lru_cache(maxsize=2048)
def _runs(text: str, bold: bool) -> tuple[tuple[str, str], ...]:
    """Split text into (piece, font file) so each script is drawn with a font that contains it."""
    files = font_files(bold)
    runs: list[list[str]] = []
    for ch in text:
        best = (runs[-1][1] if runs else files[0]) if _neutral(ch) else font_for(ch, bold) or files[0]
        if runs and runs[-1][1] == best:
            runs[-1][0] += ch
        else:
            runs.append([ch, best])
    return tuple((a, b) for a, b in runs)


def text_width(text: str, size: int, bold: bool = False) -> float:
    return sum(_open_font(path, size).getlength(piece) for piece, path in _runs(text, bold))


def draw_text(draw: Any, xy: tuple[float, float], text: str, fill: Any, size: int, bold: bool = False) -> None:
    """Draw one line with its top-left at xy, changing font where the script changes."""
    x, y = xy
    ascent = _open_font(font_files(bold)[0], size).getmetrics()[0]
    for piece, path in _runs(text, bold):
        font = _open_font(path, size)
        draw.text((x, y + ascent), piece, fill=fill, font=font, anchor="ls")
        x += font.getlength(piece)


def line_height(size: int) -> int:
    return int(round(size * 1.36))


def wrap_px(text: str, max_width: float, size: int, bold: bool = False, max_lines: int = 0) -> list[str]:
    """Wrap by measured width. With max_lines, text that does not fit ends in an ellipsis instead of vanishing."""
    lines: list[str] = []
    for para in str(text or "").splitlines():
        cur = ""
        for word in para.split():
            trial = f"{cur} {word}" if cur else word
            if text_width(trial, size, bold) <= max_width:
                cur = trial
                continue
            if cur:
                lines.append(cur)
            cur = word
            while text_width(cur, size, bold) > max_width and len(cur) > 1:
                cut = len(cur) - 1
                while cut > 1 and text_width(cur[:cut], size, bold) > max_width:
                    cut -= 1
                lines.append(cur[:cut])
                cur = cur[cut:]
        if cur:
            lines.append(cur)
    if max_lines and len(lines) > max_lines:
        last = lines[max_lines - 1]
        while last and text_width(last + "…", size, bold) > max_width:
            last = last[:-1].rstrip()
        lines = [*lines[: max_lines - 1], last + "…"]
    return lines


def fit_px(text: str, max_width: float, size: int, bold: bool, max_lines: int, what: str) -> list[str]:
    """Wrap text that must be shown whole: words are never cut off without telling anyone."""
    lines = wrap_px(text, max_width, size, bold)
    if len(lines) > max_lines:
        raise ValueError(f"{what} needs {len(lines)} lines but has room for {max_lines}; shorten it.")
    return lines


@dataclass
class FrameLayout:
    """Where the picture sits inside the frame, with every label outside it."""

    width: int
    height: int
    media: tuple[int, int, int, int]  # x, y, w, h (all even)
    boxes: list[dict[str, Any]] = field(default_factory=list)  # labels, for engines that draw their own pointers


def caption_band_px(project: dict[str, Any], brand: dict[str, Any]) -> int:
    """Height at the bottom of the frame that burned-in captions need."""
    if project.get("subtitles", {}).get("mode") not in {"burned_in", "both"}:
        return 0
    w, h = int(project["video"]["width"]), int(project["video"]["height"])
    s = min(w, h) / 1080.0
    vertical = h > w
    margin = int(brand.get("layout", {}).get("safe_margin_9_16_bottom_px", 280)) if vertical else 68
    font = 48 if vertical else (42 if w == h else 44)
    lines = int(project["subtitles"].get("max_lines", 2))
    return int(round((margin + lines * font * 1.3 + 30) * s))


def frame_text(scene: dict[str, Any], project: dict[str, Any]) -> str:
    """The on-screen text to draw in the frame: none when the burned-in captions already show the same words."""
    text = " ".join(str(scene.get("on_screen_text") or "").split())
    captioned = project.get("subtitles", {}).get("mode") in {"burned_in", "both"}
    if captioned and " ".join(str(scene.get("subtitle_text") or scene.get("narration") or text).split()) == text:
        return ""
    return text


def _anchored(callout: Any) -> bool:
    return isinstance(callout, dict) and isinstance(callout.get("anchor"), (list, tuple)) and len(callout["anchor"]) == 2


def build_frame(
    scene: dict[str, Any],
    project: dict[str, Any],
    brand: dict[str, Any],
    base_png: Path | None,
    marks_png: Path | None = None,
    media_size: tuple[int, int] | None = None,
    schematic: bool = False,
    model_notes: tuple[str, ...] = (),
) -> FrameLayout:
    """Draw the frame around a picture: title, labels, source and disclaimer, none of it over the picture.

    marks_png gets the pointer lines for callouts that carry an [x, y] anchor (fractions of the picture).
    Without base_png nothing is saved: it only checks, by raising ValueError, that every word fits.
    """
    from PIL import Image, ImageDraw

    w, h = int(project["video"]["width"]), int(project["video"]["height"])
    vertical, square = h > w, h == w
    pal = brand["palette"]
    s = min(w, h) / 1080.0
    px = lambda v: max(1, int(round(v * s)))
    rgb = lambda key, alt="text_primary": hex_to_rgb(pal.get(key, pal[alt]))
    lay = brand.get("layout", {})
    margin = px(int(lay.get("safe_margin_9_16_side_px", 64)) if vertical else 48)
    top = px(int(lay.get("safe_margin_9_16_top_px", 220))) if vertical else px(30)
    bottom_pad = px(int(lay.get("safe_margin_9_16_bottom_px", 280))) if vertical else px(24)

    img = Image.new("RGB", (w, h) if base_png else (1, 1), rgb("background"))
    draw = ImageDraw.Draw(img)

    # Title block
    y, inner = top, w - 2 * margin
    chapter = str(scene.get("chapter") or "").strip()
    if chapter:
        for line in fit_px(chapter.upper(), inner, px(22), True, 1, "the chapter"):
            draw_text(draw, (margin, y), line, rgb("accent_primary"), px(22), True)
            y += line_height(px(22))
    title_size = px(40)
    for line in fit_px(scene.get("title", ""), inner, title_size, True, 3 if (vertical or square) else 2, "the title"):
        draw_text(draw, (margin, y), line, rgb("text_primary"), title_size, True)
        y += line_height(title_size)
    text_size = px(28)
    words = frame_text(scene, project)
    for line in fit_px(words, inner, text_size, False, 4 if (vertical or square) else 3, "on_screen_text") if words else []:
        draw_text(draw, (margin, y), line, rgb("text_secondary"), text_size)
        y += line_height(text_size)
    media_top = y + px(12)

    # Footer: source and disclaimer, above the caption band when captions are burned in
    band = caption_band_px(project, brand)
    foot_size = px(20)
    clinical = project.get("clinical", {})
    foot: list[tuple[str, Any]] = []
    if scene.get("citation_tag") and clinical.get("show_on_screen_citations", True):
        foot.append((f"Source: {scene['citation_tag']}", rgb("accent_secondary", "accent_primary")))
    if clinical.get("show_medical_disclaimer", True):
        foot.append(("For medical education only", rgb("text_secondary")))
    if schematic:
        foot.append(("Schematic model, not to scale", rgb("text_secondary")))
    foot += [(note, rgb("text_secondary")) for note in model_notes]
    bottom = h - max(band, bottom_pad)
    if foot:
        widths = [text_width(t, foot_size) for t, _ in foot]
        one_row = sum(widths) + px(40) * (len(foot) - 1) <= w - 2 * margin
        rows = [(line, colour) for text, colour in foot for line in fit_px(text, inner, foot_size, False, 3, "the source or credit line")]
        bottom -= (1 if one_row else len(rows)) * line_height(foot_size)
        if one_row:
            space = (w - 2 * margin - sum(widths)) / max(1, len(foot) - 1)
            fx = float(margin)
            for (text, colour), tw in zip(foot, widths):
                draw_text(draw, (fx, bottom), text, colour, foot_size)
                fx += tw + space
        else:
            for i, (line, colour) in enumerate(rows):
                draw_text(draw, (margin, bottom + i * line_height(foot_size)), line, colour, foot_size)
        bottom -= px(12)

    # Labels: a column beside the picture in 16:9, rows under it otherwise
    callouts = [(callout_text(c), c) for c in scene.get("callouts") or [] if callout_text(c)]
    series = [hex_to_rgb(c) for c in pal.get("data_series") or [pal["accent_primary"]]]
    size = px(28 if vertical else 26)
    boxes: list[tuple[tuple[int, int, int, int], list[str], Any, Any]] = []
    paths: list[list[list[float]]] = []  # where each pointer starts, for rows of labels
    media_left, media_right, media_bottom = margin, w - margin, bottom
    if callouts and not (vertical or square):
        col_w = int(w * 0.25)
        media_right = w - margin - col_w - px(28)
        cy = media_top
        for i, (text, raw) in enumerate(callouts):
            lines = fit_px(text, col_w - px(40), size, True, 5, f"the label '{text}'")
            bh = len(lines) * line_height(size) + px(20)
            boxes.append(((w - margin - col_w, cy, w - margin, cy + bh), lines, series[i % len(series)], raw))
            cy += bh + px(14)
        if cy > bottom:
            raise ValueError("the callouts do not fit beside the picture; shorten or split them.")
    elif callouts:
        cols = 1 if vertical and any(text_width(t, size, True) > (w - 2 * margin) / 2 - px(50) for t, _ in callouts) else 2
        gap = px(14)
        cw = (w - 2 * margin - gap * (cols - 1)) // cols
        rows_boxes: list[list[tuple[list[str], Any, Any]]] = []
        for i, (text, raw) in enumerate(callouts):
            if i % cols == 0:
                rows_boxes.append([])
            rows_boxes[-1].append((fit_px(text, cw - px(40), size, True, 4, f"the label '{text}'"), series[i % len(series)], raw))
        # Boxes of one size, so that the 3D engine can exchange them when a pointer would cross another.
        heights = [max(len(c[0]) for r in rows_boxes for c in r) * line_height(size) + px(20)] * len(rows_boxes)
        cy = bottom - sum(heights) - gap * (len(heights) - 1)
        media_bottom = cy - px(18)
        above, step = cy - px(9), min(px(12), (margin - px(8)) // max(1, len(heights) - 1))
        for ri, (r, rh) in enumerate(zip(rows_boxes, heights)):
            for ci, (lines, colour, raw) in enumerate(r):
                x0 = margin + ci * (cw + gap)
                boxes.append(((x0, cy, x0 + cw, cy + rh), lines, colour, raw))
                # A lower row points through the outer margin: a line behind the upper row would seem to start at another label.
                left = ci == 0 and (cols == 2 or ri % 2 == 1)
                edge, lane = (x0, margin - ri * step) if left else (x0 + cw, w - margin + ri * step)
                paths.append([[edge, cy + rh / 2], [lane, cy + rh / 2], [lane, above]] if ri else [[x0 + cw / 2, cy]])
            cy += rh + gap
    for (x0, y0, x1, y1), lines, colour, _raw in boxes:
        draw.rounded_rectangle([x0, y0, x1, y1], radius=px(8), fill=rgb("surface_alt", "surface"), outline=colour, width=px(2))
        draw.rectangle([x0, y0 + px(6), x0 + px(6), y1 - px(6)], fill=colour)
        ty = y0 + px(10)
        for line in lines:
            draw_text(draw, (x0 + px(20), ty), line, rgb("text_primary"), size, True)
            ty += line_height(size)

    mw = (media_right - media_left) // 2 * 2
    mh = (media_bottom - media_top) // 2 * 2
    if mw < w * 0.35 or mh < h * 0.2:
        raise ValueError("the title, text and callouts leave too little room for the picture; shorten or split them.")
    layout = FrameLayout(w, h, (media_left, media_top, mw, mh), [
        {
            "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3], "color": "#%02x%02x%02x" % tuple(colour),
            "text": callout_text(raw), "anchor": raw.get("anchor") if isinstance(raw, dict) else None,
            "path": paths[i] if paths else None,
        }
        for i, (b, _lines, colour, raw) in enumerate(boxes)
    ])
    if base_png is None:
        return layout
    base_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(base_png)

    if marks_png is not None:
        marks = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        md = ImageDraw.Draw(marks)
        src_w, src_h = media_size or (mw, mh)
        k = min(mw / src_w, mh / src_h)
        fx, fy = media_left + (mw - src_w * k) / 2, media_top + (mh - src_h * k) / 2
        for i, ((x0, y0, x1, y1), _lines, colour, raw) in enumerate(boxes):
            if not _anchored(raw):
                continue
            tx = fx + float(raw["anchor"][0]) * src_w * k
            ty = fy + float(raw["anchor"][1]) * src_h * k
            start = [tuple(p) for p in paths[i]] if paths else [(x0, (y0 + y1) / 2)]
            for width, col in ((px(7), (0, 0, 0, 170)), (px(3), (*colour, 255))):
                md.line([*start, (tx, ty)], fill=col, width=width, joint="curve")
                r = px(9) if width > px(3) else px(6)
                md.ellipse([tx - r, ty - r, tx + r, ty + r], fill=col)
        for (x0, y0, x1, y1), *_ in boxes:
            md.rectangle([x0 + 1, y0 + 1, x1 - 1, y1 - 1], fill=(0, 0, 0, 0))  # pointers pass behind other labels
        marks.save(marks_png)
    return layout


def has_anchored_callouts(scene: dict[str, Any]) -> bool:
    return any(_anchored(c) for c in scene.get("callouts") or [])
