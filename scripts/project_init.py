#!/usr/bin/env python3
"""Initialize a new med-edu-video-studio project directory and state machine."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from common import (
    SETTINGS,
    VOICE_MODES,
    find_brand_kit,
    load_json,
    save_json,
    settings_not_asked,
    slugify,
    unique_dest_path,
    utc_now,
    validate_project_basic,
)


def safe_copy(src: Path, dst: Path) -> None:
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Initialize a postgraduate medical educational video project."
    )
    parser.add_argument("project_dir", help="Target directory for the project workspace.")
    parser.add_argument("--title", required=True, help="Video title or clinical topic.")
    parser.add_argument(
        "--mode",
        required=True,
        choices=["motion_graphic", "still_image", "broll_clip", "3d_anatomy"],
        help="Single visual mode locked for this video.",
    )
    parser.add_argument(
        "--engines",
        default="",
        help="Comma-separated 3D engines when mode=3d_anatomy: open_mesh_threejs,procedural_threejs,blender_bpy",
    )
    parser.add_argument("--aspect", default="16:9", choices=["16:9", "9:16", "1:1"])
    parser.add_argument(
        "--resolution",
        default="1080p",
        choices=["720p", "1080p", "4k"],
        help="Target output resolution tier (default: 1080p).",
    )
    parser.add_argument("--fps", type=int, default=30, choices=[24, 30, 60])
    parser.add_argument("--duration", type=float, default=30.0, help="Target clip/section duration in seconds.")
    parser.add_argument(
        "--scene-style",
        default="",
        help="Optional descriptive scene style (e.g. infographic, 2d_animation, 3d_anatomy_animation, still_image).",
    )
    parser.add_argument(
        "--sound",
        default="silent",
        choices=["silent", "narration_only", "narration_sfx_music", "music_only"],
        help="Default silent. music_only is music and/or soft cues without a voice.",
    )
    parser.add_argument(
        "--bg-music",
        default="none",
        choices=["none", "ambient_bed", "custom"],
        help="Background music preference (default: none for CapCut editing).",
    )
    parser.add_argument(
        "--music-file",
        default="",
        help="Optional user-supplied background music track path (used when --bg-music custom).",
    )
    parser.add_argument(
        "--sfx",
        default="none",
        choices=["none", "visual_only", "subtle_clinical", "custom"],
        help="Event animation & action sound preference.",
    )
    parser.add_argument(
        "--sfx-file",
        default="",
        help="Optional user-supplied SFX audio file path (used when --sfx custom).",
    )
    parser.add_argument(
        "--tts",
        default="none",
        choices=["none", "user_upload", "kokoro", "gemini", "elevenlabs"],
    )
    parser.add_argument(
        "--subtitles",
        default="off",
        choices=["off", "burned_in", "soft_srt_vtt", "both"],
    )
    parser.add_argument("--specialty", default="internal_medicine", help="Medical specialty tag.")
    parser.add_argument("--brand", default="clinical-dark-studio", help="Medical Brand Kit ID.")
    parser.add_argument(
        "--level",
        default="postgraduate",
        choices=["postgraduate", "fellowship", "residency", "undergraduate", "patient"],
        help="Target medical audience level (default: postgraduate).",
    )
    parser.add_argument("--topic", default="", help="Optional raw topic description.")
    parser.add_argument("--script-file", default="", help="Optional existing script path to copy in.")
    parser.add_argument("--audio-file", default="", help="Optional existing audio path to register.")
    parser.add_argument(
        "--reference-file",
        action="append",
        default=[],
        help="Optional user reference attachment path (graphics, 3D model, slide, or notes); repeatable.",
    )
    parser.add_argument("--idea", default="", help="Title of the clip concept the user picked. Records Gate 1 as approved.")
    parser.add_argument("--treatment", default="", help="Visual treatment the user picked, if they chose between treatments.")
    parser.add_argument("--spelling", default="keep", choices=["keep", "british", "american"], help="Spelling used in the subtitles.")
    parser.add_argument(
        "--asked", default="",
        help=f"Comma-separated settings the user chose or stated ({', '.join(k for k, _, _ in SETTINGS)}), or 'all'. The others are listed as not asked.",
    )
    parser.add_argument("--user-delegated", action="store_true", help="The user told the skill to decide the settings that were not asked.")
    parser.add_argument("--force", action="store_true", help="Replace the settings of an existing project (a copy is kept).")
    parser.add_argument("--no-citations", action="store_true", help="Disable on-screen citation tags.")
    parser.add_argument("--no-disclaimer", action="store_true", help="Disable educational disclaimer.")
    return parser.parse_args()


def _resolve_dimensions(aspect: str, resolution: str) -> tuple[int, int]:
    table = {
        ("16:9", "720p"): (1280, 720),
        ("16:9", "1080p"): (1920, 1080),
        ("16:9", "4k"): (3840, 2160),
        ("9:16", "720p"): (720, 1280),
        ("9:16", "1080p"): (1080, 1920),
        ("9:16", "4k"): (2160, 3840),
        ("1:1", "720p"): (720, 720),
        ("1:1", "1080p"): (1080, 1080),
        ("1:1", "4k"): (2160, 2160),
    }
    return table[(aspect, resolution)]


def main() -> int:
    args = parse_args()
    project_dir = Path(args.project_dir).resolve()

    existing = project_dir / "project.json"
    if existing.exists() and not args.force:
        print(
            f"ERROR: {project_dir} already holds a project. Starting again would lose its settings and approvals. "
            "Use another folder, or --force to replace the settings (the storyboard and assets stay, a copy of project.json is kept).",
            file=sys.stderr,
        )
        return 2

    if args.duration <= 0 or args.duration > 3600:
        print(f"ERROR: --duration must be between 1 and 3600 seconds (got {args.duration}).", file=sys.stderr)
        return 2

    known = [k for k, _, _ in SETTINGS]
    asked = {a.strip().lower() for a in args.asked.split(",") if a.strip()}
    if asked - {*known, "all"}:
        print(f"ERROR: --asked does not know {', '.join(sorted(asked - set(known)))}; use {', '.join(known)} or all.", file=sys.stderr)
        return 2

    width, height = _resolve_dimensions(args.aspect, args.resolution)

    engines_3d: list[str] = []
    if args.mode == "3d_anatomy":
        allowed = {"open_mesh_threejs", "procedural_threejs", "blender_bpy"}
        if args.engines.strip():
            engines_3d = [e.strip() for e in args.engines.split(",") if e.strip()]
            invalid = [e for e in engines_3d if e not in allowed]
            if invalid:
                print(f"ERROR: Invalid 3D engines: {invalid}. Allowed: {sorted(allowed)}", file=sys.stderr)
                return 2
        else:
            engines_3d = ["open_mesh_threejs", "procedural_threejs"]

    brand_path = find_brand_kit(args.brand)
    if brand_path is None:
        print(f"ERROR: Brand kit '{args.brand}' not found. Run brand_kit.py list.", file=sys.stderr)
        return 2

    def _check_opt_file(raw: str, label: str) -> Path | None:
        if not raw:
            return None
        p = Path(raw).resolve()
        if not p.is_file():
            print(f"ERROR: {label} file not found: {p}", file=sys.stderr)
            raise SystemExit(2)
        return p

    src_script = _check_opt_file(args.script_file, "Script")
    src_audio = _check_opt_file(args.audio_file, "Audio")
    src_music = _check_opt_file(args.music_file, "Music")
    src_sfx = _check_opt_file(args.sfx_file, "SFX")

    src_refs: list[Path] = []
    for rf in args.reference_file:
        rp = _check_opt_file(rf, "Reference")
        if rp is not None:
            src_refs.append(rp)

    for sub in (
        "assets/stills",
        "assets/broll",
        "assets/meshes",
        "assets/audio",
        "assets/references",
        "scenes",
        "build/previews",
        "build/chunks",
        "build/stems",
        "output",
    ):
        (project_dir / sub).mkdir(parents=True, exist_ok=True)

    safe_copy(brand_path, project_dir / "brand.json")

    has_script = False
    if src_script is not None:
        safe_copy(src_script, project_dir / "script.txt")
        has_script = True
    elif not (project_dir / "script.txt").exists():
        (project_dir / "script.txt").write_text("", encoding="utf-8")

    source_audio: list[str] = []
    has_audio = False
    if src_audio is not None:
        dst_audio = unique_dest_path(project_dir / "assets" / "audio", src_audio.name, src_path=src_audio)
        safe_copy(src_audio, dst_audio)
        source_audio.append(str(dst_audio.relative_to(project_dir)))
        has_audio = True

    custom_music_rel: str | None = None
    bg_music = args.bg_music
    if src_music is not None:
        dst_music = unique_dest_path(project_dir / "assets" / "audio", src_music.name, src_path=src_music)
        safe_copy(src_music, dst_music)
        custom_music_rel = str(dst_music.relative_to(project_dir))
        if bg_music == "none":
            bg_music = "custom"

    custom_sfx_rel: str | None = None
    event_sfx = args.sfx
    if src_sfx is not None:
        dst_sfx = unique_dest_path(project_dir / "assets" / "audio", src_sfx.name, src_path=src_sfx)
        safe_copy(src_sfx, dst_sfx)
        custom_sfx_rel = str(dst_sfx.relative_to(project_dir))
        if event_sfx in {"none", "visual_only"}:
            event_sfx = "custom"

    staged_refs: list[str] = []
    for rp in src_refs:
        dst_ref = unique_dest_path(project_dir / "assets" / "references", rp.name, src_path=rp)
        safe_copy(rp, dst_ref)
        staged_refs.append(str(dst_ref.relative_to(project_dir)))

    sound = args.sound
    if sound == "silent" and (bg_music != "none" or event_sfx in {"subtle_clinical", "custom"}):
        sound = "music_only"
        print("Note: music or sound effects were asked for, so the sound mode is 'music_only' instead of 'silent'.")
    if sound == "silent" and (has_audio or args.tts != "none"):
        sound = "narration_only"
        print("Note: a voice was given, so the sound mode is 'narration_only' instead of 'silent'.")
    if sound in VOICE_MODES and args.tts == "none" and not has_audio:
        print("Note: the clip has a voice, but none is chosen yet. Ask: own recording (--audio-file), kokoro, gemini or elevenlabs.")
    if bg_music == "custom" and custom_music_rel is None:
        print("ERROR: --bg-music custom needs --music-file.", file=sys.stderr)
        return 2
    if event_sfx == "custom" and custom_sfx_rel is None:
        print("ERROR: --sfx custom needs --sfx-file.", file=sys.stderr)
        return 2
    if existing.exists():
        backup = unique_dest_path(project_dir, "project.backup.json")
        shutil.copy2(existing, backup)
        print(f"Note: the previous settings are kept in {backup.name}.")

    max_chars_map = {"16:9": 42, "1:1": 34, "9:16": 28}
    now = utc_now()
    project = {
        "schema_version": "1.0.0",
        "project_id": slugify(project_dir.name),
        "title": args.title,
        "created_at": now,
        "updated_at": now,
        "stage": "idea_selected" if args.idea.strip() else "initialized",
        "intake": {
            "has_script": has_script,
            "has_audio": has_audio,
            "source_audio_files": source_audio,
            "reference_files": staged_refs,
            "topic": args.topic or args.title,
            "target_level": args.level,
        },
        "video": {
            "mode": args.mode,
            "scene_style": args.scene_style or args.mode,
            "delivery_format": "capcut_clip",
            "engines_3d": engines_3d,
            "aspect_ratio": args.aspect,
            "resolution": args.resolution,
            "width": width,
            "height": height,
            "fps": args.fps,
            "target_duration_sec": args.duration,
            "measured_duration_sec": None,
        },
        "audio": {
            "sound_mode": sound,
            "background_music": bg_music,
            "custom_music_path": custom_music_rel,
            "event_sfx": event_sfx,
            "custom_sfx_path": custom_sfx_rel,
            "tts_provider": "user_upload" if has_audio else args.tts,
            "voice_id": "",
            "target_lufs": -20.0 if sound == "music_only" else -14.0,
            "voice_wav": None,
            "words_json": None,
        },
        "subtitles": {
            "mode": args.subtitles,
            "glossary_lock": True,
            "max_chars_per_line": max_chars_map[args.aspect],
            "max_lines": 2,
            "spelling": args.spelling,
        },
        "clinical": {
            "specialty": args.specialty,
            "accuracy_policy": "user_first_with_evidence_fallback",
            "show_on_screen_citations": not args.no_citations,
            "show_medical_disclaimer": not args.no_disclaimer,
            "terminology_standard": "Terminologia Anatomica / INN",
        },
        "brand_kit": args.brand,
        "gates": {
            "idea_approved": bool(args.idea.strip()),
            "selected_idea_title": args.idea.strip() or None,
            "selected_treatment": args.treatment.strip() or None,
            "storyboard_approved": False,
            "storyboard_approved_at": None,
        },
        "decisions": {k: "user" if k in asked or "all" in asked else "delegated" if args.user_delegated else "default" for k in known},
        "scenes": [],
    }

    errors = validate_project_basic(project)
    if errors:
        for err in errors:
            print(f"VALIDATION ERROR: {err}", file=sys.stderr)
        return 1

    save_json(project_dir / "project.json", project)

    facts_file = project_dir / "clinical_facts.md"
    if not facts_file.exists():
        facts_file.write_text(
            f"# Clinical Facts & Provenance Log — {args.title}\n\n"
            f"- **Specialty:** `{args.specialty}`\n"
            f"- **Policy:** User-provided medical content is primary truth; supplemental claims must include verifiable sources (PubMed PMID/DOI, guideline body, or Terminologia Anatomica).\n\n"
            f"| Claim ID | Claim / Mechanism / Value | Origin (`user_script` / `supplemental`) | Verification Source | Status |\n"
            f"| :--- | :--- | :--- | :--- | :--- |\n",
            encoding="utf-8",
        )

    license_file = project_dir / "assets_license.md"
    if not license_file.exists():
        license_file.write_text(
            f"# Visual & Audio Asset Attribution Log — {args.title}\n\n"
            f"| Scene | Asset File | Provider / Repository | License | Attribution |\n"
            f"| :--- | :--- | :--- | :--- | :--- |\n",
            encoding="utf-8",
        )

    brand_data = load_json(project_dir / "brand.json")
    print(f"Initialized project: {project_dir}")
    print(f"  Title     : {project['title']}")
    print(f"  Mode      : {args.mode}" + (f" ({', '.join(engines_3d)})" if engines_3d else ""))
    print(f"  Format    : {args.aspect} ({width}x{height} @ {args.fps} fps), target {args.duration}s")
    print(f"  Audio     : {sound} (music={bg_music}, sfx={event_sfx}) | Subtitles: {args.subtitles}")
    print(f"  Brand Kit : {brand_data['name']} ({args.brand})")
    if settings_not_asked(project):
        print(f"  Not asked : {'; '.join(settings_not_asked(project))}. Ask the user, or tell them now.")
    if not project["gates"]["idea_approved"]:
        print("  Gate 1    : PENDING. Approval of the storyboard is refused until the user has picked an idea (storyboard_build.py --idea).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
