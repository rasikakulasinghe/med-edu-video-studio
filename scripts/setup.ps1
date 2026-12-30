# Cross-platform Windows PowerShell environment preflight & hardware probe for med-edu-video-studio.
param(
    [switch]$Check,
    [switch]$Install
)

$ErrorActionPreference = "Stop"
$SkillDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

Write-Host "=== med-edu-video-studio Environment Preflight (Windows) ==="
Write-Host "Skill directory : $SkillDir"
if ($SkillDir.Length -gt 65) {
    Write-Warning "Path length ($($SkillDir.Length) chars) may cause headless Chromium issues on Windows. Consider a shorter path like C:\med-edu-video-studio."
}

function Test-Tool($Label, $Names) {
    foreach ($n in $Names) {
        $cmd = Get-Command $n -ErrorAction SilentlyContinue
        if ($cmd) {
            Write-Host ("  [OK]      {0,-16} -> {1}" -f $Label, $cmd.Source)
            return $true
        }
    }
    Write-Host ("  [MISSING] {0,-16}" -f $Label)
    return $false
}

$MissingCore = $false
if (-not (Test-Tool "python" @("python", "python3"))) { $MissingCore = $true }
if (-not (Test-Tool "ffmpeg" @("ffmpeg"))) { $MissingCore = $true }
if (-not (Test-Tool "ffprobe" @("ffprobe"))) { $MissingCore = $true }
Test-Tool "node (optional)" @("node") | Out-Null
Test-Tool "npm (optional)" @("npm") | Out-Null
Test-Tool "chrome/edge" @("chrome", "msedge") | Out-Null
Test-Tool "blender (3D)" @("blender") | Out-Null

Write-Host ""
Write-Host "=== Hardware & GPU Probe ==="
$gpu = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name
if ($gpu) {
    Write-Host "  GPU(s)    : $($gpu -join ', ')"
} else {
    Write-Host "  GPU       : None detected (CPU software fallback active)"
}
Write-Host "  CPU cores : $([Environment]::ProcessorCount)"

Write-Host ""
Write-Host "=== Optional API Keys (env vars only) ==="
foreach ($k in @("GEMINI_API_KEY", "ELEVENLABS_API_KEY", "PEXELS_API_KEY", "PIXABAY_API_KEY", "RUNWAY_API_KEY", "KLING_API_KEY")) {
    if ([Environment]::GetEnvironmentVariable($k)) {
        Write-Host "  [SET]     $k"
    } else {
        Write-Host "  [UNSET]   $k"
    }
}

if ($Install) {
    Write-Host ""
    Write-Host "=== Installing Local Engine Packages ==="
    foreach ($sub in @("engine\remotion-template", "engine\threejs-anatomy")) {
        $dir = Join-Path $SkillDir $sub
        if (Test-Path (Join-Path $dir "package.json")) {
            Push-Location $dir
            npm install
            Pop-Location
        }
    }
}

$PyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PyCmd) { $PyCmd = Get-Command python3 -ErrorAction SilentlyContinue }
if ($PyCmd) {
    & $PyCmd.Source -c "import PIL" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host ("  [MISSING] {0,-16}" -f "Pillow (PIL)")
        $MissingCore = $true
    } else {
        Write-Host ("  [OK]      {0,-16} -> installed" -f "Pillow (PIL)")
    }
}

if ($MissingCore) {
    Write-Warning "Install missing core tools: winget install Gyan.FFmpeg Python.Python.3.12 && pip install pillow"
    exit 1
}
Write-Host "Preflight complete."
