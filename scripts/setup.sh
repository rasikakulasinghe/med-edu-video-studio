#!/usr/bin/env bash
# Cross-platform macOS/Linux environment preflight & hardware probe for med-edu-video-studio.
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="check"
if [[ "${1:-}" == "--install" ]]; then
  MODE="install"
fi

echo "=== med-edu-video-studio Environment Preflight (Unix) ==="
echo "Skill directory : ${SKILL_DIR}"
echo "OS / Arch       : $(uname -s) / $(uname -m)"

check_cmd() {
  local label="$1"; shift
  for bin in "$@"; do
    if command -v "$bin" >/dev/null 2>&1; then
      printf "  [OK]      %-16s -> %s\n" "$label" "$(command -v "$bin")"
      return 0
    fi
  done
  printf "  [MISSING] %-16s (optional or required depending on mode)\n" "$label"
  return 1
}

MISSING_CORE=0
check_cmd "python3" python3 || MISSING_CORE=1
check_cmd "ffmpeg" ffmpeg || MISSING_CORE=1
check_cmd "ffprobe" ffprobe || MISSING_CORE=1
check_cmd "node" node || MISSING_CORE=1
check_cmd "npm" npm || MISSING_CORE=1
check_cmd "chrome/chromium" google-chrome chromium chromium-browser || true
check_cmd "blender (3D)" blender || true

echo ""
echo "=== Python Modules ==="
python3 - <<'PY'
for mod, role in [
    ("PIL", "required for storyboard/brand previews & contact sheets"),
    ("whisper", "optional local transcription/alignment"),
    ("faster_whisper", "optional fast local transcription/alignment"),
    ("kokoro", "optional free offline TTS"),
]:
    try:
        __import__(mod)
        print(f"  [OK]      {mod:<16} ({role})")
    except Exception:
        print(f"  [ABSENT]  {mod:<16} ({role})")
PY

echo ""
echo "=== Hardware & Render Speed Estimate ==="
SKILL_DIR="${SKILL_DIR}" python3 - <<'PY'
import os, sys
sys.path.insert(0, os.path.join(os.environ["SKILL_DIR"], "scripts"))
from common import detect_hardware
hw = detect_hardware()
print(f"  CPU cores : {hw['cpu_count']}")
print(f"  GPU       : {hw['gpu']} (has_gpu={hw['has_gpu']})")
if hw["has_gpu"]:
    print("  Renderer  : Hardware acceleration available.")
    print("  Est. speed: Motion/Still/B-Roll ~0.5-1.5x realtime | Three.js 3D ~1-2x | Blender ~2-5x")
else:
    print("  Renderer  : CPU SOFTWARE FALLBACK (use REMOTION_GL=swangle; Blender Cycles-CPU).")
    print("  Est. speed: Still/B-Roll ~1-2x | Motion Graphic ~2-4x | Three.js 3D ~3-6x | Blender Cycles ~8-20x")
    print("  Note      : Warn user before rendering >3 min 3D/Blender lectures on CPU-only hardware.")
PY

echo ""
echo "=== Optional API Keys (env vars only) ==="
for key in GEMINI_API_KEY ELEVENLABS_API_KEY PEXELS_API_KEY PIXABAY_API_KEY RUNWAY_API_KEY KLING_API_KEY; do
  if [[ -n "${!key:-}" ]]; then
    printf "  [SET]     %s\n" "$key"
  else
    printf "  [UNSET]   %s\n" "$key"
  fi
done

if [[ "$MODE" == "install" ]]; then
  echo ""
  echo "=== Installing Local Engine Packages ==="
  if [[ -f "${SKILL_DIR}/engine/remotion-template/package.json" ]] && command -v npm >/dev/null 2>&1; then
    (cd "${SKILL_DIR}/engine/remotion-template" && npm install)
  fi
  if [[ -f "${SKILL_DIR}/engine/threejs-anatomy/package.json" ]] && command -v npm >/dev/null 2>&1; then
    (cd "${SKILL_DIR}/engine/threejs-anatomy" && npm install)
  fi
fi

if [[ "$MISSING_CORE" -ne 0 ]]; then
  echo ""
  echo "ACTION NEEDED: Install missing core tools (ffmpeg, python3, node/npm)."
  echo "  Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y ffmpeg"
  echo "  macOS        : brew install ffmpeg node python"
  exit 1
fi
echo ""
echo "Preflight complete."
