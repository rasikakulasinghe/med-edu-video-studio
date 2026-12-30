#!/usr/bin/env python3
"""End-to-end automated smoke test for med-edu-video-studio across all 4 visual modes, --preview, asset providers, and optional live engines."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


def run(cmd: list[str], expect_ok: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    print(">>", " ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if res.stdout.strip():
        print(res.stdout.strip())
    if res.stderr.strip():
        print(res.stderr.strip(), file=sys.stderr)
    if expect_ok and res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}")
    if not expect_ok and res.returncode == 0:
        raise RuntimeError(f"Expected failure, but succeeded: {' '.join(cmd)}")
    return res


def test_remotion_props_contract() -> None:
    """Verify per-scene Remotion props builder matches MedicalSceneProps contract."""
    from render_orchestrator import build_remotion_scene_props

    scene = {
        "scene_id": "S01",
        "chapter": "Hemodynamics",
        "title": "Severe Aortic Stenosis",
        "duration_sec": 4.5,
        "on_screen_text": "AVA < 1.0 cm2",
        "callouts": ["Peak LVP > 180 mmHg"],
        "citation_tag": "ACC/AHA 2020",
    }
    project = {
        "video": {"aspect_ratio": "9:16", "width": 1080, "height": 1920, "fps": 60},
        "clinical": {"specialty": "cardiology", "show_on_screen_citations": True},
    }
    brand = {
        "institution_name": "Medical Grand Rounds",
        "palette": {
            "accent_primary": "#38BDF8",
            "accent_secondary": "#F59E0B",
            "background": "#0B1220",
            "surface": "#131F33",
            "text_primary": "#F1F5F9",
        },
    }
    props = build_remotion_scene_props(scene, project, brand)
    assert props["sceneId"] == "S01"
    assert props["title"] == "Severe Aortic Stenosis"
    assert props["durationSec"] == 4.5
    assert props["fps"] == 60
    assert props["width"] == 1080 and props["height"] == 1920
    assert props["citationTag"] == "ACC/AHA 2020"
    assert "surfaceAltColor" in props and "gridColor" in props
    print("[PASS] Remotion per-scene props contract verified.")


def test_glossary_safety_and_acronyms() -> None:
    """Ensure clinical antonyms/inflections are NEVER corrupted while typos & acronyms lock accurately."""
    from clinical_glossary import correct_text_with_glossary

    terms = [
        "hyperkalemia", "hyponatremia", "hypertension", "hyperpituitarism",
        "efferent", "adduction", "ischemia", "stenosis", "myocarditis",
        "pheochromocytoma", "dapagliflozin", "HFrEF", "CYP3A4", "STEMI",
    ]
    # Dangerous clinical opposites & valid inflections must remain untouched
    sample = (
        "Treat hypokalemia, hypernatremia, hypotension, and hyperpituitarism carefully. "
        "Assess afferent fibers, shoulder abduction, ischemic myocardium, and stenotic valve. "
        "Watch for endocarditis in hfref with cyp3a4 inhibition and stemi. "
        "Rule out pheochromocitoma and start dapagliflosin."
    )
    fixed, changes = correct_text_with_glossary(sample, terms)
    for must_keep in ("hypokalemia", "hypernatremia", "hypotension", "afferent", "abduction", "ischemic", "stenotic", "endocarditis"):
        assert must_keep in fixed, f"CLINICAL SAFETY REGRESSION: '{must_keep}' was altered in: {fixed}"
    for must_fix in ("HFrEF", "CYP3A4", "STEMI", "pheochromocytoma", "dapagliflozin"):
        assert must_fix in fixed, f"Expected glossary lock for '{must_fix}', got: {fixed}"
    print(f"[PASS] Clinical glossary safety & acronym lock verified ({len(changes)} safe corrections).")


def test_subtitle_non_overlap() -> None:
    """Ensure short scenes with long text never produce overlapping or overflowing cues."""
    from subtitle_engine import build_cues_from_scenes

    scenes = [
        {
            "scene_id": "S01",
            "start_sec": 0.0,
            "duration_sec": 1.2,
            "subtitle_text": "Rapid severe aortic stenosis ventricular pressure overload and coronary perfusion decline.",
        },
        {
            "scene_id": "S02",
            "start_sec": 1.2,
            "duration_sec": 2.0,
            "subtitle_text": "Next scene immediately follows with crisp non-overlapping clinical subtitles.",
        },
    ]
    cues, _ = build_cues_from_scenes(scenes, max_chars=28, max_lines=2, glossary_terms=[], lock_glossary=False)
    assert len(cues) >= 3
    for i, c in enumerate(cues):
        assert c["start"] < c["end"], f"Invalid cue span: {c}"
        if i + 1 < len(cues):
            assert c["end"] < cues[i + 1]["start"], f"Overlapping cues: {c} vs {cues[i + 1]}"
    print("[PASS] Subtitle strict monotonicity & non-overlap verified.")


def test_scene_hash_asset_invalidation(tmp_root: Path) -> None:
    """Verify scene_content_hash detects relative asset changes when project_dir is provided."""
    import time
    from common import scene_content_hash

    pdir = tmp_root / "hash_test"
    asset = pdir / "assets" / "stills" / "scan.png"
    asset.parent.mkdir(parents=True, exist_ok=True)
    asset.write_bytes(b"v1")
    project = {"video": {"mode": "still_image", "aspect_ratio": "16:9", "width": 1920, "height": 1080, "fps": 30}, "brand_kit": "clinical-dark-studio", "clinical": {"specialty": "radiology"}}
    scene = {"scene_id": "S01", "title": "CT", "duration_sec": 3.0, "visual_directive": "Zoom", "asset_path": "assets/stills/scan.png"}
    h1 = scene_content_hash(scene, project, pdir)
    time.sleep(0.02)
    asset.write_bytes(b"v2-modified-bytes")
    h2 = scene_content_hash(scene, project, pdir)
    assert h1 != h2, "Relative asset modification failed to invalidate scene_content_hash!"
    print("[PASS] Relative asset mtime/size hash invalidation verified.")



def test_optional_live_engines(tmp_root: Path, require_live: bool) -> None:
    """Exercise live Remotion, Three.js, and Blender engines when installed on the host."""
    remotion_ready = (SKILL_ROOT / "engine" / "remotion-template" / "node_modules" / "@remotion").exists()
    three_ready = (SKILL_ROOT / "engine" / "threejs-anatomy" / "node_modules").exists()
    blender_bin = shutil.which("blender")

    if require_live and not (remotion_ready and three_ready and blender_bin):
        raise RuntimeError(
            f"--require-live-engines set, but missing runtimes: "
            f"remotion={remotion_ready}, threejs={three_ready}, blender={bool(blender_bin)}"
        )

    if remotion_ready:
        proj_rem = tmp_root / "live-remotion-vertical"
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_rem),
            "--title", "Live Remotion 9:16 Test",
            "--mode", "motion_graphic", "--aspect", "9:16", "--fps", "30", "--duration", "2",
            "--sound", "silent", "--subtitles", "off",
            "--specialty", "cardiology", "--brand", "clinical-dark-studio",
        ])
        sb = {
            "scenes": [{
                "scene_id": "S01", "chapter": "Test", "title": "Vertical Remotion Scene",
                "start_sec": 0.0, "duration_sec": 2.0, "visual_directive": "Vertical card",
                "callouts": ["1080x1920", "Dynamic Duration"],
            }]
        }
        (proj_rem / "storyboard.json").write_text(json.dumps(sb, indent=2), encoding="utf-8")
        res_prev = run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_rem), "--preview"])
        assert "remotion_still" in res_prev.stdout
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_rem), "--approve"])
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_rem)])
        print("[PASS] Live Remotion vertical still + render verified.")
    else:
        print("[SKIP] Live Remotion engine (engine/remotion-template/node_modules not installed).")

    if three_ready:
        proj_3d = tmp_root / "live-threejs-heart"
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_3d),
            "--title", "Live Three.js Heart Preset",
            "--mode", "3d_anatomy", "--engines", "procedural_threejs",
            "--aspect", "16:9", "--fps", "30", "--duration", "1",
            "--sound", "silent", "--subtitles", "off",
            "--specialty", "cardiology", "--brand", "surgical-high-contrast",
        ])
        sb = {
            "scenes": [{
                "scene_id": "S01", "chapter": "Anatomy", "title": "Left Ventricular Hypertrophy",
                "start_sec": 0.0, "duration_sec": 1.0, "visual_directive": "Heart cutaway",
                "anatomy_preset": "heart", "engine_override": "procedural_threejs",
            }]
        }
        (proj_3d / "storyboard.json").write_text(json.dumps(sb, indent=2), encoding="utf-8")
        res_prev = run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_3d), "--preview"])
        assert "3d_viewport_still" in res_prev.stdout
        print("[PASS] Live Three.js procedural heart preset still verified.")
    else:
        print("[SKIP] Live Three.js engine (engine/threejs-anatomy/node_modules not installed).")

    if blender_bin:
        proj_bpy = tmp_root / "live-blender-still"
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_bpy),
            "--title", "Live Blender Still",
            "--mode", "3d_anatomy", "--engines", "blender_bpy",
            "--aspect", "16:9", "--fps", "30", "--duration", "1",
            "--sound", "silent", "--subtitles", "off",
            "--specialty", "surgery", "--brand", "surgical-high-contrast",
        ])
        sb = {
            "scenes": [{
                "scene_id": "S01", "chapter": "3D", "title": "Blender Viewport Still",
                "start_sec": 0.0, "duration_sec": 1.0, "visual_directive": "3D tissue sphere",
                "engine_override": "blender_bpy",
            }]
        }
        (proj_bpy / "storyboard.json").write_text(json.dumps(sb, indent=2), encoding="utf-8")
        res_prev = run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_bpy), "--preview"])
        assert "3d_viewport_still" in res_prev.stdout
        print("[PASS] Live Blender still verified.")
    else:
        print("[SKIP] Live Blender engine (blender not on PATH).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Automated smoke test suite for med-edu-video-studio.")
    parser.add_argument("--require-live-engines", action="store_true", help="Fail if Remotion/Three.js/Blender are not installed.")
    args = parser.parse_args()

    tmp_root = Path(tempfile.mkdtemp(prefix="med_edu_smoke_"))
    try:
        # 0. Unit checks: Remotion props, clinical glossary safety, subtitle non-overlap, asset hash invalidation
        test_remotion_props_contract()
        test_glossary_safety_and_acronyms()
        test_subtitle_non_overlap()
        test_scene_hash_asset_invalidation(tmp_root)

        # 1. Brand kit list, invalid hex rejection & preview
        run([sys.executable, str(SCRIPTS / "brand_kit.py"), "list"])
        run([sys.executable, str(SCRIPTS / "brand_kit.py"), "new", "Bad Kit", "--bg", "NOTHEX"], expect_ok=False)
        run([sys.executable, str(SCRIPTS / "brand_kit.py"), "preview", "clinical-dark-studio", "--out", str(tmp_root / "brand_preview.png")])
        assert (tmp_root / "brand_preview.png").exists()

        # 2. Test Case A: Silent 16:9 Motion Graphic with --preview, Gate 2 block, SHA-256 cache & Burned-in + Soft Subtitles
        # Also include an apostrophe in the directory name to verify FFmpeg concat & ASS filter path escaping!
        proj_a = tmp_root / "Dr. O'Connor's Aortic Stenosis"
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_a),
            "--title", "Hemodynamics of Severe Aortic Stenosis (AVA < 1.0)",
            "--mode", "motion_graphic",
            "--aspect", "16:9", "--fps", "30", "--duration", "9",
            "--sound", "silent", "--subtitles", "both",
            "--specialty", "cardiology", "--brand", "clinical-dark-studio",
        ])
        (proj_a / "script.txt").write_text(
            "Severe aortic stenosis increases left ventricular afterload and drives concentric hypertrophy. "
            "Elevated systolic pressure impairs diastolic relaxation and reduces coronary perfusion reserve.\n",
            encoding="utf-8",
        )
        run([sys.executable, str(SCRIPTS / "clinical_glossary.py"), "build", str(proj_a), "--specialty", "cardiology"])
        run([sys.executable, str(SCRIPTS / "clinical_glossary.py"), "audit", str(proj_a)])
        run([sys.executable, str(SCRIPTS / "audio_pipeline.py"), str(proj_a), "--estimate-only"])

        storyboard = {
            "scenes": [
                {
                    "scene_id": "S01",
                    "chapter": "Afterload Mechanism",
                    "title": "Concentric Left Ventricular Hypertrophy",
                    "start_sec": 0.0,
                    "duration_sec": 4.5,
                    "narration": "Severe aortic stenosis elevates peak left ventricular systolic pressure and drives concentric hypertrophy.",
                    "on_screen_text": "Valve area < 1.0 cm2 -> Pressure overload -> Parallel sarcomere replication",
                    "subtitle_text": "Severe aortic stenosis elevates left ventricular afterload and drives concentric hypertrophy.",
                    "clinical_teaching_point": "Laplace law compensation preserves wall stress initially.",
                    "visual_directive": "Animated PV loop shifting upward with peak LVP > 180 mmHg. </script> safe check.",
                    "callouts": ["AVA < 1.0 cm2", "Mean Gradient >= 40 mmHg", "Concentric Hypertrophy"],
                    "citation_tag": "ACC/AHA VHD Guideline",
                },
                {
                    "scene_id": "S02",
                    "chapter": "Coronary Perfusion",
                    "title": "Subendocardial Ischemia Without CAD",
                    "start_sec": 4.5,
                    "duration_sec": 4.5,
                    "narration": "Elevated LVEDP and myocardial hypertrophy reduce subendocardial coronary perfusion reserve.",
                    "on_screen_text": "Increased O2 demand + reduced diastolic perfusion gradient -> Angina",
                    "subtitle_text": "Elevated LVEDP reduces subendocardial coronary perfusion reserve.",
                    "clinical_teaching_point": "Explain classic angina triad even with normal epicardial coronaries.",
                    "visual_directive": "Diastolic pressure gradient chart comparing aortic diastolic pressure vs LVEDP.",
                    "callouts": ["Elevated LVEDP", "Reduced Diastolic Gradient", "Subendocardial Ischemia"],
                    "citation_tag": "ESC 2021 VHD",
                },
            ]
        }
        (proj_a / "storyboard.json").write_text(json.dumps(storyboard, indent=2), encoding="utf-8")

        # Verify --preview works BEFORE Gate 2 approval
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a), "--preview"])
        assert (proj_a / "build" / "previews" / "S01.png").exists()
        assert (proj_a / "build" / "previews" / "S02.png").exists()

        # Build text + image storyboard preview & verify HTML/script escaping + compact JPEG data URIs
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_a)])
        assert (proj_a / "storyboard.md").exists()
        html_text = (proj_a / "storyboard_viewer.html").read_text(encoding="utf-8")
        assert "<\\/script>" in html_text, "Expected </script> to be escaped in JSON payload!"
        assert "data:image/jpeg;base64," in html_text, "Expected compact JPEG data URI in storyboard_viewer.html!"

        # Verify Gate 2 blocks unapproved rendering!
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a)], expect_ok=False)

        # Verify unknown --scenes ID fails cleanly
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a), "--scenes", "S99"], expect_ok=False)

        # Approve Gate 2 and render
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_a), "--approve"])
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a)])

        # Verify SHA-256 scene caching skips unchanged scenes on re-run
        res_skip = run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a)])
        assert "0 rendered, 2 cached/skipped" in res_skip.stdout

        # Verify editing S02 + running storyboard_build.py INVALIDATES S02 cache (no cache poisoning!)
        sb_edit = json.loads((proj_a / "storyboard.json").read_text(encoding="utf-8"))
        sb_edit["scenes"][1]["title"] = "Subendocardial Ischemia — Revised"
        (proj_a / "storyboard.json").write_text(json.dumps(sb_edit, indent=2), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_a), "--approve"])
        res_partial = run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a)])
        assert "1 rendered, 1 cached/skipped" in res_partial.stdout, f"Expected S02 re-render after edit, got: {res_partial.stdout}"

        # Subtitles, mastering & automated QA gate
        run([sys.executable, str(SCRIPTS / "subtitle_engine.py"), str(proj_a)])
        run([sys.executable, str(SCRIPTS / "audio_master.py"), str(proj_a)])
        run([sys.executable, str(SCRIPTS / "deliver_qa.py"), str(proj_a)])
        assert (proj_a / "output" / "final.mp4").exists()
        assert (proj_a / "output" / "subtitles.srt").exists()
        assert (proj_a / "output" / "subtitles.vtt").exists()
        assert (proj_a / "build" / "contact_sheet_final.jpg").exists()

        # 3. Test Case B: Narrated + Ambient Mix (-14 LUFS) 9:16 3D Anatomy mode (biliary preset)
        proj_b = tmp_root / "calot-triangle-narrated"
        test_wav = tmp_root / "sample_voice.wav"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=240:duration=6", "-ar", "48000", "-ac", "1", str(test_wav)])
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_b),
            "--title", "Critical View of Safety — Triangle of Calot",
            "--mode", "3d_anatomy",
            "--engines", "open_mesh_threejs,procedural_threejs,blender_bpy",
            "--aspect", "9:16", "--fps", "30", "--duration", "6",
            "--sound", "narration_sfx_music", "--subtitles", "soft_srt_vtt",
            "--specialty", "surgery", "--brand", "surgical-high-contrast",
            "--audio-file", str(test_wav),
        ])
        (proj_b / "script.txt").write_text(
            "Identify the hepatocystic triangle bounded by the cystic duct, common hepatic duct, and inferior liver edge.\n",
            encoding="utf-8",
        )
        run([sys.executable, str(SCRIPTS / "clinical_glossary.py"), "build", str(proj_b), "--specialty", "surgery"])
        run([sys.executable, str(SCRIPTS / "audio_pipeline.py"), str(proj_b), "--audio", str(test_wav)])
        sb_b = {
            "scenes": [
                {
                    "scene_id": "S01",
                    "chapter": "Surgical Landmarks",
                    "title": "Hepatocystic Triangle Borders",
                    "start_sec": 0.0,
                    "duration_sec": 6.0,
                    "narration": "Identify the hepatocystic triangle bounded by the cystic duct, common hepatic duct, and inferior liver edge.",
                    "on_screen_text": "Critical View of Safety: Two and only two structures entering gallbladder",
                    "subtitle_text": "Identify the hepatocystic triangle: cystic duct, common hepatic duct, inferior liver edge.",
                    "clinical_teaching_point": "Prevent common bile duct injury during laparoscopic cholecystectomy.",
                    "visual_directive": "3D biliary tree anterior-inferior oblique view with selective cutaway of hepatoduodenal ligament.",
                    "engine_override": "open_mesh_threejs",
                    "anatomy_preset": "biliary",
                    "callouts": ["Cystic Duct", "Cystic Artery", "Common Hepatic Duct"],
                    "citation_tag": "SAGES Safe Cholecystectomy",
                }
            ]
        }
        (proj_b / "storyboard.json").write_text(json.dumps(sb_b, indent=2), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_b), "--preview"])
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_b), "--approve"])
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_b)])
        run([sys.executable, str(SCRIPTS / "subtitle_engine.py"), str(proj_b)])
        run([sys.executable, str(SCRIPTS / "audio_master.py"), str(proj_b)])
        run([sys.executable, str(SCRIPTS / "deliver_qa.py"), str(proj_b)])

        # 4. Test Case C: still_image mode (16:9, narration_only, burned_in) with registered medical image
        proj_c = tmp_root / "chest-xray-still"
        from PIL import Image, ImageDraw

        sample_img = tmp_root / "sample_radiograph.png"
        im = Image.new("RGB", (1280, 720), (18, 28, 44))
        dr = ImageDraw.Draw(im)
        dr.ellipse([360, 120, 920, 620], outline=(180, 210, 230), width=6)
        dr.text((480, 340), "SYNTHETIC CHEST RADIOGRAPH", fill=(226, 232, 240))
        im.save(sample_img)

        wav_c = tmp_root / "voice_c.wav"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=320:duration=4", "-ar", "48000", "-ac", "1", str(wav_c)])
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_c),
            "--title", "Pneumothorax Radiographic Signs",
            "--mode", "still_image",
            "--aspect", "16:9", "--fps", "30", "--duration", "4",
            "--sound", "narration_only", "--subtitles", "burned_in",
            "--specialty", "radiology", "--brand", "academic-journal-light",
            "--audio-file", str(wav_c),
        ])
        run([
            sys.executable, str(SCRIPTS / "asset_fetch.py"), str(proj_c),
            "--source", "register", "--kind", "stills", "--scene", "S01",
            "--file", str(sample_img), "--license", "CC0 Synthetic", "--attribution", "Smoke Test",
        ])
        assert (proj_c / "assets" / "stills" / "sample_radiograph.png").exists()
        (proj_c / "script.txt").write_text("Identify the visceral pleural line with absent peripheral lung markings.\n", encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "clinical_glossary.py"), "build", str(proj_c), "--specialty", "radiology"])
        run([sys.executable, str(SCRIPTS / "audio_pipeline.py"), str(proj_c), "--audio", str(wav_c)])
        sb_c = {
            "scenes": [{
                "scene_id": "S01",
                "chapter": "Chest Imaging",
                "title": "Visceral Pleural Line Sign",
                "start_sec": 0.0,
                "duration_sec": 4.0,
                "narration": "Identify the visceral pleural line with absent peripheral lung markings.",
                "subtitle_text": "Identify the visceral pleural line with absent peripheral lung markings.",
                "visual_directive": "Slow Ken Burns zoom toward apical visceral pleural line.",
                "asset_path": "assets/stills/sample_radiograph.png",
                "callouts": ["Visceral Pleural Line", "Absent Lung Markings"],
                "citation_tag": "BTS Pleural Disease Guideline",
            }]
        }
        (proj_c / "storyboard.json").write_text(json.dumps(sb_c, indent=2), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_c), "--preview"])
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_c), "--approve"])
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_c)])
        run([sys.executable, str(SCRIPTS / "subtitle_engine.py"), str(proj_c)])
        run([sys.executable, str(SCRIPTS / "audio_master.py"), str(proj_c)])
        run([sys.executable, str(SCRIPTS / "deliver_qa.py"), str(proj_c)])

        # 5. Test Case D: broll_clip mode (16:9, silent, off) with synthetic B-roll MP4 + real keyframe preview
        proj_d = tmp_root / "ultrasound-broll"
        sample_clip = tmp_root / "sample_broll.mp4"
        run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(sample_clip),
        ])
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_d),
            "--title", "Point-of-Care Lung Ultrasound",
            "--mode", "broll_clip",
            "--aspect", "16:9", "--fps", "30", "--duration", "4",
            "--sound", "silent", "--subtitles", "off",
            "--specialty", "radiology", "--brand", "clinical-dark-studio",
        ])
        run([
            sys.executable, str(SCRIPTS / "asset_fetch.py"), str(proj_d),
            "--source", "register", "--kind", "broll", "--scene", "S01",
            "--file", str(sample_clip), "--license", "CC0 Synthetic", "--attribution", "Smoke Test",
        ])
        sb_d = {
            "scenes": [{
                "scene_id": "S01",
                "chapter": "POCUS",
                "title": "Pleural Sliding Clip",
                "start_sec": 0.0,
                "duration_sec": 4.0,
                "visual_directive": "Normalized clinical B-roll clip.",
                "asset_path": "assets/broll/sample_broll.mp4",
            }]
        }
        (proj_d / "storyboard.json").write_text(json.dumps(sb_d, indent=2), encoding="utf-8")
        res_broll_prev = run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_d), "--preview"])
        assert "broll_keyframe" in res_broll_prev.stdout
        assert (proj_d / "build" / "previews" / "S01.png").exists()
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_d), "--approve"])
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_d)])
        run([sys.executable, str(SCRIPTS / "audio_master.py"), str(proj_d)])
        qa_d = run([sys.executable, str(SCRIPTS / "deliver_qa.py"), str(proj_d)])
        assert "CapCut Join: PASS" in qa_d.stdout, f"Expected CapCut Join: PASS in QA output, got: {qa_d.stdout}"

        # 6. Test Case E: Asset provider CLI wiring (Pixabay, Runway, Kling fail cleanly when API keys unset)
        clean_env = {k: v for k, v in os.environ.items() if k not in {"PIXABAY_API_KEY", "RUNWAY_API_KEY", "KLING_API_KEY"}}
        for src_name, expected_var in [("pixabay", "PIXABAY_API_KEY"), ("runway", "RUNWAY_API_KEY"), ("kling", "KLING_API_KEY")]:
            res = run(
                [sys.executable, str(SCRIPTS / "asset_fetch.py"), str(proj_d), "--source", src_name, "--query", "surgical theater"],
                expect_ok=False,
                env=clean_env,
            )
            assert expected_var in res.stderr, f"Expected {expected_var} in stderr, got: {res.stderr}"
        print("[PASS] Pixabay, Runway, and Kling CLI provider wiring verified.")

        # 7. Test Case F: Unified skill_ops.py parameters & MED_EDU_OFFLINE enforcement
        test_skill_ops_cli(tmp_root, proj_d)

        # 8. Optional live engine checks (Remotion, Three.js, Blender)
        test_optional_live_engines(tmp_root, require_live=args.require_live_engines)

        print("\nALL SMOKE TESTS PASSED SUCCESSFULLY!")
        return 0
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def test_skill_ops_cli(tmp_root: Path, rendered_project: Path) -> None:
    """Verify skill_ops.py (--doctor, --update, --install, --version, --status, --resume, --clean, --qa, --brands, --glossaries, --presets, --offline)."""
    ops = str(SCRIPTS / "skill_ops.py")

    # --version --json
    ver_res = run([sys.executable, ops, "--version", "--json"])
    ver_data = json.loads(ver_res.stdout)
    assert ver_data["operation"] == "version" and ver_data["version"]

    # --doctor --json (ffmpeg/ffprobe/PIL present in smoke test environment)
    doc_res = run([sys.executable, ops, "--doctor", "--json", "--offline"])
    doc_data = json.loads(doc_res.stdout)
    assert doc_data["operation"] == "doctor" and doc_data["core"]["ffmpeg"]["ok"] and doc_data["offline"] is True

    # --brands / --glossaries / --presets --json
    brands_data = json.loads(run([sys.executable, ops, "--brands", "--json"]).stdout)
    assert brands_data["count"] >= 3
    gloss_data = json.loads(run([sys.executable, ops, "--glossaries", "--specialty", "cardiology", "--json"]).stdout)
    assert gloss_data["resolved"]["specialty"] == "cardiology" and gloss_data["resolved"]["total_unique_terms"] >= 50
    presets_data = json.loads(run([sys.executable, ops, "--presets", "--json"]).stdout)
    assert len(presets_data["visual_modes"]) == 4 and len(presets_data["3d_procedural_organ_presets"]) == 8

    # --update --offline must fail cleanly without network call
    upd_off = run([sys.executable, ops, "--update", "--offline", "--json"], expect_ok=False)
    assert upd_off.returncode == 2 and json.loads(upd_off.stdout)["status"] == "blocked_offline"

    # --install --dry-run --json
    inst_data = json.loads(run([sys.executable, ops, "--install", "--dry-run", "--json"]).stdout)
    assert inst_data["dry_run"] is True

    # --status & --qa on rendered project
    st_data = json.loads(run([sys.executable, ops, "--status", str(rendered_project), "--json"]).stdout)
    assert st_data["gates"]["storyboard_approved"] is True
    assert st_data["scene_counts"]["rendered_fresh"] == st_data["scene_total"]
    assert st_data["artifacts"]["final_mp4"] is True

    qa_data = json.loads(run([sys.executable, ops, "--qa", str(rendered_project), "--json"]).stdout)
    assert qa_data["deliver_qa_ran"] is True and qa_data["status"] in {"PASS", "PASS_WITH_WARNINGS"}

    # --resume must stay BLOCKED on unapproved project (Gate 2 integrity)
    unapproved = tmp_root / "unapproved-ops-test"
    run([
        sys.executable, str(SCRIPTS / "project_init.py"), str(unapproved),
        "--title", "Gate 2 Guard Test", "--mode", "motion_graphic",
        "--sound", "silent", "--subtitles", "off",
    ])
    res_blocked = run([sys.executable, ops, "--resume", str(unapproved), "--json"], expect_ok=False)
    assert res_blocked.returncode == 3 and json.loads(res_blocked.stdout)["status"] == "blocked_gate_2"

    # --clean refuses non-project directory
    non_proj = tmp_root / "not-a-project"
    non_proj.mkdir(parents=True, exist_ok=True)
    res_refuse = run([sys.executable, ops, "--clean", str(non_proj), "--json"], expect_ok=False)
    assert res_refuse.returncode == 2

    # --clean --dry-run preserves chunks; real --clean removes chunks but preserves output/final.mp4
    dry_clean = json.loads(run([sys.executable, ops, "--clean", str(rendered_project), "--dry-run", "--json"]).stdout)
    assert dry_clean["files_count"] >= 1 and (rendered_project / "build" / "chunks" / "S01.mp4").exists()

    real_clean = json.loads(run([sys.executable, ops, "--clean", str(rendered_project), "--json"]).stdout)
    assert real_clean["files_count"] >= 1
    assert not (rendered_project / "build" / "chunks" / "S01.mp4").exists()
    assert (rendered_project / "output" / "final.mp4").exists()

    # --resume --offline rebuilds cleaned chunks and passes QA cleanly
    resume_plan = json.loads(run([sys.executable, ops, "--resume", str(rendered_project), "--dry-run", "--json"]).stdout)
    step_names = [s["step"] for s in resume_plan["planned_steps"]]
    assert "render" in step_names and "qa" in step_names
    resume_ok = json.loads(run([sys.executable, ops, "--resume", str(rendered_project), "--offline", "--json"]).stdout)
    assert resume_ok["status"] == "complete"
    assert (rendered_project / "build" / "chunks" / "S01.mp4").exists()

    # MED_EDU_OFFLINE=1 guard in asset_fetch.py & audio_pipeline.py
    off_env = {**os.environ, "MED_EDU_OFFLINE": "1"}
    af_off = run(
        [sys.executable, str(SCRIPTS / "asset_fetch.py"), str(rendered_project), "--source", "openi", "--query", "heart"],
        expect_ok=False,
        env=off_env,
    )
    assert "offline mode" in af_off.stderr.lower()

    tts_proj = tmp_root / "offline-tts-test"
    run([
        sys.executable, str(SCRIPTS / "project_init.py"), str(tts_proj),
        "--title", "Offline TTS Test", "--mode", "motion_graphic",
        "--sound", "narration_only", "--subtitles", "off", "--level", "fellowship",
    ])
    assert json.loads((tts_proj / "project.json").read_text(encoding="utf-8"))["intake"]["target_level"] == "fellowship"
    (tts_proj / "script.txt").write_text("Test clinical narration.\n", encoding="utf-8")
    ap_off = run(
        [sys.executable, str(SCRIPTS / "audio_pipeline.py"), str(tts_proj), "--tts", "gemini"],
        expect_ok=False,
        env=off_env,
    )
    assert "offline mode" in ap_off.stderr.lower()

    # Pedagogical pacing (WPM) & slide-density linter checks in common.py, storyboard_build.py & skill_ops.py --qa
    from common import lint_storyboard_pedagogy

    dense_scenes = [{
        "scene_id": "S01",
        "title": "Overloaded Slide",
        "duration_sec": 3.0,
        "narration": "One two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen",
        "on_screen_text": " ".join(f"word{i}" for i in range(22)),
        "visual_directive": "Crowded table.",
        "callouts": ["C1", "C2", "C3", "C4", "C5"],
    }]
    p_warns = lint_storyboard_pedagogy(dense_scenes, sound_mode="narration_only")
    assert any("rushed" in w for w in p_warns), f"Expected WPM warning, got: {p_warns}"
    assert any("on_screen_text" in w for w in p_warns), f"Expected slide density warning, got: {p_warns}"
    assert any("callouts" in w for w in p_warns), f"Expected callout density warning, got: {p_warns}"

    (tts_proj / "storyboard.json").write_text(json.dumps({"scenes": dense_scenes}, indent=2), encoding="utf-8")
    sb_res = run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(tts_proj)])
    assert "Pacing/Density:" in sb_res.stdout and "[WARN]" in sb_res.stdout
    assert "Pedagogical Pacing & Density Checks (WARN)" in (tts_proj / "storyboard.md").read_text(encoding="utf-8")
    qa_ped = json.loads(run([sys.executable, ops, "--qa", str(tts_proj), "--json"]).stdout)
    assert len(qa_ped["pedagogy_warnings"]) >= 3 and qa_ped["status"] == "PASS_WITH_WARNINGS"

    # CapCut clip init parameters (--resolution, 1:1 aspect, --scene-style, --bg-music, --sfx, --reference-file)
    ref_img = tmp_root / "ref_diagram.txt"
    ref_img.write_text("User reference clinical notes.\n", encoding="utf-8")
    clip_proj = tmp_root / "capcut-clip-4k"
    run([
        sys.executable, str(SCRIPTS / "project_init.py"), str(clip_proj),
        "--title", "Triangle of Calot Clip", "--mode", "3d_anatomy",
        "--scene-style", "3d_anatomy_animation", "--aspect", "1:1", "--resolution", "4k",
        "--duration", "20", "--sound", "silent", "--bg-music", "none", "--sfx", "visual_only",
        "--subtitles", "off", "--reference-file", str(ref_img),
    ])
    clip_meta = json.loads((clip_proj / "project.json").read_text(encoding="utf-8"))
    assert clip_meta["video"]["width"] == 2160 and clip_meta["video"]["height"] == 2160
    assert clip_meta["video"]["resolution"] == "4k" and clip_meta["video"]["delivery_format"] == "capcut_clip"
    assert clip_meta["video"]["scene_style"] == "3d_anatomy_animation"
    assert clip_meta["audio"]["background_music"] == "none" and clip_meta["audio"]["event_sfx"] == "visual_only"
    assert clip_meta["intake"]["reference_files"] == ["assets/references/ref_diagram.txt"]
    assert (clip_proj / "assets" / "references" / "ref_diagram.txt").exists()

    print("[PASS] skill_ops.py CLI parameters, CapCut clip specs, pedagogy linter & MED_EDU_OFFLINE enforcement verified.")


if __name__ == "__main__":
    raise SystemExit(main())
