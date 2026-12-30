#!/usr/bin/env bash
# Cross-platform macOS/Linux environment preflight & hardware probe for med-edu-video-studio.
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="check"
if [[ "${1:-}" == "--install" ]]; then
  MODE="install"
fi

echo "=== med-edu-video-studio Preflight ($(uname -s)/$(uname -m)) ==="
echo "Skill: ${SKILL_DIR}"

check_cmd() {
  local label="$1" req="$2"; shift 2
  for bin in "$@"; do
    if command -v "$bin" >/dev/null 2>&1; then
      printf "  [OK]      %-16s -> %s\n" "$label" "$(command -v "$bin")"
      return 0
    fi
  done
  printf "  [MISSING] %-16s (%s)\n" "$label" "$req"
  return 1
}

MISSING_CORE=0
check_cmd "python3" "required" python3 || MISSING_CORE=1
check_cmd "ffmpeg" "required" ffmpeg || MISSING_CORE=1
check_cmd "ffprobe" "required" ffprobe || MISSING_CORE=1
check_cmd "node" "optional: Remotion/Three.js" node || true
check_cmd "npm" "optional: Remotion/Three.js" npm || true
check_cmd "chrome/chromium" "optional: Remotion/Three.js" google-chrome chromium chromium-browser || true
check_cmd "blender (3D)" "optional: blender_bpy" blender || true

SKILL_DIR="${SKILL_DIR}" python3 - <<'PY'
import os, sys
sys.path.insert(0, os.path.join(os.environ["SKILL_DIR"], "scripts"))
from common import detect_hardware

mods = []
for mod in ("PIL", "faster_whisper", "whisper", "kokoro"):
    try:
        __import__(mod)
        mods.append(f"{mod}=OK")
    except Exception:
        mods.append(f"{mod}=absent")
print("Python : " + ", ".join(mods))

hw = detect_hardware()
mode_str = f"GPU ({hw['gpu']})" if hw["has_gpu"] else "CPU fallback (REMOTION_GL=swangle, SwiftShader, Cycles-CPU)"
print(f"HW     : {hw['cpu_count']} cores | {mode_str}")

keys = [k for k in ("GEMINI_API_KEY", "ELEVENLABS_API_KEY", "PEXELS_API_KEY", "PIXABAY_API_KEY", "RUNWAY_API_KEY", "KLING_API_KEY") if os.environ.get(k)]
print("APIKey : " + (", ".join(keys) if keys else "none set (100% local free mode)"))
PY

if [[ "$MODE" == "install" ]]; then
  echo "Installing local Node engine packages..."
  if [[ -f "${SKILL_DIR}/engine/remotion-template/package.json" ]] && command -v npm >/dev/null 2>&1; then
    (cd "${SKILL_DIR}/engine/remotion-template" && npm install)
  fi
  if [[ -f "${SKILL_DIR}/engine/threejs-anatomy/package.json" ]] && command -v npm >/dev/null 2>&1; then
    (cd "${SKILL_DIR}/engine/threejs-anatomy" && npm install)
  fi
fi

if ! python3 -c "import PIL" >/dev/null 2>&1; then
  printf "  [MISSING] %-16s (%s)\n" "Pillow (PIL)" "required"
  MISSING_CORE=1
fi

if [[ "$MISSING_CORE" -ne 0 ]]; then
  echo "ACTION NEEDED: Install missing required tools (python3, Pillow, ffmpeg, ffprobe)."
  echo "  Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y ffmpeg python3-pil"
  echo "  macOS        : brew install ffmpeg python && pip3 install pillow"
  exit 1
fi
echo "Preflight OK."
