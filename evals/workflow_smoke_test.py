#!/usr/bin/env python3
"""End-to-end automated smoke test for med-edu-video-studio (silent + narrated modes)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"


def run(cmd: list[str], expect_ok: bool = True) -> subprocess.CompletedProcess[str]:
    print(">>", " ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.stdout.strip():
        print(res.stdout.strip())
    if res.stderr.strip():
        print(res.stderr.strip(), file=sys.stderr)
    if expect_ok and res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}")
    if not expect_ok and res.returncode == 0:
        raise RuntimeError(f"Expected failure, but succeeded: {' '.join(cmd)}")
    return res


def main() -> int:
    tmp_root = Path(tempfile.mkdtemp(prefix="med_edu_smoke_"))
    try:
        # 1. Brand kit list & preview
        run([sys.executable, str(SCRIPTS / "brand_kit.py"), "list"])
        run([sys.executable, str(SCRIPTS / "brand_kit.py"), "preview", "clinical-dark-studio", "--out", str(tmp_root / "brand_preview.png")])
        assert (tmp_root / "brand_preview.png").exists()

        # 2. Test Case A: Silent 16:9 Motion Graphic with Burned-in + Soft Subtitles
        proj_a = tmp_root / "aortic-stenosis-silent"
        run([
            sys.executable, str(SCRIPTS / "project_init.py"), str(proj_a),
            "--title", "Hemodynamics of Severe Aortic Stenosis",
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
                    "visual_directive": "Animated PV loop shifting upward with peak LVP > 180 mmHg.",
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

        # Build text + image storyboard preview
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_a)])
        assert (proj_a / "storyboard.md").exists()
        assert (proj_a / "storyboard_viewer.html").exists()

        # Verify Gate 2 blocks unapproved rendering!
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a)], expect_ok=False)

        # Approve Gate 2 and render
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_a), "--approve"])
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a)])

        # Verify SHA-256 scene caching skips unchanged scenes on re-run
        res_skip = run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_a)])
        assert "0 rendered, 2 cached/skipped" in res_skip.stdout

        # Subtitles, mastering & automated QA gate
        run([sys.executable, str(SCRIPTS / "subtitle_engine.py"), str(proj_a)])
        run([sys.executable, str(SCRIPTS / "audio_master.py"), str(proj_a)])
        run([sys.executable, str(SCRIPTS / "deliver_qa.py"), str(proj_a)])
        assert (proj_a / "output" / "final.mp4").exists()
        assert (proj_a / "output" / "subtitles.srt").exists()
        assert (proj_a / "output" / "subtitles.vtt").exists()
        assert (proj_a / "build" / "contact_sheet_final.jpg").exists()

        # 3. Test Case B: Narrated + Ambient Mix (-14 LUFS) 9:16 3D Anatomy mode (fallback check)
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
                    "callouts": ["Cystic Duct", "Cystic Artery", "Common Hepatic Duct"],
                    "citation_tag": "SAGES Safe Cholecystectomy",
                }
            ]
        }
        (proj_b / "storyboard.json").write_text(json.dumps(sb_b, indent=2), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "storyboard_build.py"), str(proj_b), "--approve"])
        run([sys.executable, str(SCRIPTS / "render_orchestrator.py"), str(proj_b)])
        run([sys.executable, str(SCRIPTS / "subtitle_engine.py"), str(proj_b)])
        run([sys.executable, str(SCRIPTS / "audio_master.py"), str(proj_b)])
        run([sys.executable, str(SCRIPTS / "deliver_qa.py"), str(proj_b)])

        print("\nALL SMOKE TESTS PASSED SUCCESSFULLY!")
        return 0
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
