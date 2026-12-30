#!/usr/bin/env python3
"""Search/download open medical assets (NIH Open-i, Wikimedia, Pexels, Pixabay) or generate AI clips (Runway, Kling) and log attribution."""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from common import is_offline_mode, mesh_companion_refs, unique_dest_path
from storyboard_checks import IMAGE_EXTS, MESH_EXTS, VIDEO_EXTS

USER_AGENT = "med-edu-video-studio/1.0 (Postgraduate Medical Education Skill)"
_RASTER_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff"}
_MESH_COMPANION_EXTS = {".bin", ".mtl", ".png", ".jpg", ".jpeg", ".webp", ".ktx2"}


def _max_download_bytes() -> int:
    raw = os.environ.get("MED_EDU_MAX_DOWNLOAD_MB", "500").strip()
    try:
        mb = max(1, int(raw))
    except ValueError:
        mb = 500
    return mb * 1024 * 1024


def validate_https_url(url: str) -> str:
    """Strictly allow HTTPS URLs to prevent file://, ftp://, or local SSRF schemes."""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError(f"Blocked non-HTTPS URL scheme: '{url}'")
    return url.strip()


def licence_status(text: str) -> str:
    """'free' (public domain, CC0, CC BY), 'restricted' (share-alike, non-commercial, no changes) or 'unclear'."""
    low = re.sub(r"[\s_-]+", " ", strip_html(text).lower())
    if re.search(r"\b(nc|nd|sa|gfdl|gpl)\b|share ?alike|non ?commercial|no ?deriv|all rights reserved", low):
        return "restricted"
    if re.search(r"\bcc ?0\b|\bpublic domain\b|\bpdm?\b|\bcc by( \d|$|\b)|\bcreative commons attribution\b|\bcc zero\b", low):
        return "free"
    return "unclear"


LICENCE_NOTE = {
    "free": "free for any use with credit",
    "restricted": "NOT free for any use (share-alike, non-commercial or no changes)",
    "unclear": "licence unclear or with its own terms: read it at the source",
}


def strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", raw or ""))).strip()


def http_get_json(url: str, headers: dict[str, str] | None = None) -> Any:
    validate_https_url(url)
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        validate_https_url(resp.geturl())
        return json.loads(resp.read(20 * 1024 * 1024).decode("utf-8"))


def http_post_json(url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    validate_https_url(url)
    req_headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=req_headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        validate_https_url(resp.geturl())
        return json.loads(resp.read(20 * 1024 * 1024).decode("utf-8"))


def download_url(url: str, out_path: Path, headers: dict[str, str] | None = None) -> None:
    """Stream HTTPS asset to disk atomically with scheme check and byte cap."""
    validate_https_url(url)
    max_bytes = _max_download_bytes()
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.parent / f".{out_path.name}.{os.getpid()}.tmp"
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            validate_https_url(resp.geturl())
            written = 0
            with tmp_path.open("wb") as fh:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_bytes:
                        raise RuntimeError(f"Download exceeded safety cap of {max_bytes // (1024 * 1024)} MB.")
                    fh.write(chunk)
        tmp_path.replace(out_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def append_license_log(project_dir: Path, scene_id: str, asset_rel: str, provider: str, license_str: str, attribution: str) -> None:
    log_path = project_dir / "assets_license.md"
    if not log_path.exists():
        log_path.write_text(
            "# Visual & Audio Asset Attribution Log\n\n"
            "| Scene | Asset File | Provider / Repository | License | Attribution |\n"
            "| :--- | :--- | :--- | :--- | :--- |\n",
            encoding="utf-8",
        )
    safe_attr = strip_html(attribution).replace("|", "/")[:400]
    safe_lic = strip_html(license_str).replace("|", "/")[:80]
    row = f"| `{scene_id}` | `{asset_rel}` | {provider} | {safe_lic} | {safe_attr} |"
    existing = log_path.read_text(encoding="utf-8")
    if row in existing:
        return
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(row + "\n")


def stl_to_obj(src: Path, dst: Path) -> int:
    """Convert a binary or ASCII STL to OBJ, joining shared corners so the surface shades smoothly. Returns the triangle count."""
    data = src.read_bytes()
    corners: list[tuple[float, float, float]] = []
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else -1
    if count > 0 and len(data) >= 84 + count * 50:
        for i in range(count):
            v = struct.unpack_from("<9f", data, 84 + i * 50 + 12)
            corners += [v[0:3], v[3:6], v[6:9]]  # type: ignore[list-item]
    else:
        num = r"([-+\d.eE]+)"
        for m in re.finditer(rf"vertex\s+{num}\s+{num}\s+{num}", data.decode("utf-8", errors="ignore")):
            corners.append((float(m[1]), float(m[2]), float(m[3])))
    if not corners or len(corners) % 3:
        raise ValueError(f"{src.name} is not a readable STL file.")
    index: dict[tuple[float, float, float], int] = {}
    faces: list[str] = []
    for i in range(0, len(corners), 3):
        ids = [index.setdefault(c, len(index) + 1) for c in corners[i : i + 3]]
        if len(set(ids)) == 3:
            faces.append("f {} {} {}".format(*ids))
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", src.stem) or "model"
    lines = [f"o {name}", *(f"v {x:.6g} {y:.6g} {z:.6g}" for x, y, z in index), "s 1", *faces]
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(faces)


_KIND_EXTS = {"stills": IMAGE_EXTS, "broll": VIDEO_EXTS, "meshes": MESH_EXTS | {".stl"}}


# What to do with a file that the renderer cannot show.
_FORMAT_HELP = {
    ".dcm": "Export the frame you need as PNG from the DICOM viewer, with the right window and without the patient's name.",
    ".dicom": "Export the frame you need as PNG from the DICOM viewer, with the right window and without the patient's name.",
    ".heic": "Save the photo as JPEG first (on an iPhone: share it as JPEG, or set Camera > Formats > Most Compatible).",
    ".heif": "Save the photo as JPEG first.",
    ".pdf": "Export the page you need as PNG, at least 1920 pixels wide.",
    ".pptx": "Export the slide you need as PNG, at least 1920 pixels wide.",
    ".ppt": "Export the slide you need as PNG, at least 1920 pixels wide.",
    ".svg": "Export the drawing as PNG, at least 1920 pixels wide.",
    ".nii": "Segment the structure (for example in 3D Slicer) and export it as OBJ, STL or GLB.",
    ".gz": "Segment the structure (for example in 3D Slicer) and export it as OBJ, STL or GLB.",
    ".blend": "Export the model from Blender as GLB.",
    ".fbx": "Convert the model to GLB, for example in Blender.",
}


def _bundle_dir(target_dir: Path, src: Path) -> Path:
    """A folder of its own for each model, so that two models called femur.obj do not mix their material files."""
    n = 1
    while True:
        folder = target_dir / (src.stem if n == 1 else f"{src.stem}_{n}")
        kept = folder / src.name
        if not folder.exists() or kept.resolve() == src.resolve() or (kept.is_file() and kept.read_bytes() == src.read_bytes()):
            return folder
        n += 1


def stage_local_asset(project_dir: Path, src: Path, kind: str) -> tuple[Path, list[str]]:
    """Stage a local asset without silent overwrites; copies companion .bin/.mtl/textures for .gltf/.obj."""
    target_dir = project_dir / "assets" / kind
    target_dir.mkdir(parents=True, exist_ok=True)
    companions_copied: list[str] = []
    if src.suffix.lower() not in _KIND_EXTS.get(kind, {src.suffix.lower()}):
        raise ValueError(f"'{src.suffix}' files cannot be used as {kind}; expected {', '.join(sorted(_KIND_EXTS[kind]))}."
                         + (f" {_FORMAT_HELP[src.suffix.lower()]}" if src.suffix.lower() in _FORMAT_HELP else ""))

    if kind == "meshes" and src.suffix.lower() == ".stl":
        with tempfile.TemporaryDirectory() as tmp:
            made = Path(tmp) / f"{src.stem}.obj"
            n = stl_to_obj(src, made)
            bundle_dir = _bundle_dir(target_dir, made)
            bundle_dir.mkdir(parents=True, exist_ok=True)
            dst = bundle_dir / made.name
            shutil.copy2(made, dst)
        print(f"Converted {src.name} to OBJ ({n} triangles). STL has no units: set model_units in the scene if you know them.")
        return dst, companions_copied

    if kind == "meshes" and src.suffix.lower() in {".gltf", ".obj"}:
        bundle_dir = _bundle_dir(target_dir, src)
        bundle_dir.mkdir(parents=True, exist_ok=True)
        dst = bundle_dir / src.name
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)

        # Bring the buffers, material libraries and textures the model refers to
        for rel_ref in mesh_companion_refs(src):
            ref_clean = Path(rel_ref)
            if ref_clean.is_absolute() or ".." in ref_clean.parts:
                continue
            c_src = (src.parent / ref_clean).resolve()
            try:
                c_src.relative_to(src.parent.resolve())
            except ValueError:
                continue
            if c_src.is_file() and c_src.suffix.lower() in _MESH_COMPANION_EXTS:
                c_dst = bundle_dir / ref_clean
                c_dst.parent.mkdir(parents=True, exist_ok=True)
                if c_src != c_dst.resolve():
                    shutil.copy2(c_src, c_dst)
                companions_copied.append(str(c_dst.relative_to(project_dir)))
        return dst, companions_copied

    dst = unique_dest_path(target_dir, src.name, src_path=src)
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)
    return dst, companions_copied


def search_openi(query: str, limit: int) -> list[dict[str, str]]:
    url = f"https://openi.nlm.nih.gov/api/search?query={urllib.parse.quote(query)}&m=1&n={limit}&it=xg"
    data = http_get_json(url)
    results: list[dict[str, str]] = []
    for item in data.get("list", [])[:limit]:
        img_rel = item.get("imgLarge") or item.get("imgThumbLarge") or ""
        if not img_rel:
            continue
        full_url = f"https://openi.nlm.nih.gov{img_rel}" if img_rel.startswith("/") else img_rel
        results.append(
            {
                "title": strip_html(str(item.get("title") or "NIH Open-i Figure")),
                "url": full_url,
                "license": str(item.get("licenseType") or "not stated"),
                "attribution": f"NIH Open-i / {item.get('journal_title') or 'PMC'} (PMID: {item.get('pmid') or 'N/A'})",
            }
        )
    return results


def search_wikimedia(query: str, limit: int) -> list[dict[str, str]]:
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": query,
            "gsrlimit": str(min(50, limit * 3)),
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
        }
    )
    data = http_get_json(f"https://commons.wikimedia.org/w/api.php?{params}")
    pages = data.get("query", {}).get("pages", {})
    results: list[dict[str, str]] = []
    for page in pages.values():
        infos = page.get("imageinfo", [])
        if not infos:
            continue
        info = infos[0]
        url = info.get("url", "")
        if not url:
            continue
        ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if ext not in _RASTER_EXTS:
            continue
        meta = info.get("extmetadata", {})
        results.append(
            {
                "title": strip_html(page.get("title", "Wikimedia File")),
                "url": url,
                "license": strip_html(meta.get("LicenseShortName", {}).get("value", "not stated")),
                "attribution": strip_html(meta.get("Artist", {}).get("value", "Wikimedia Commons contributor")),
                "page": str(info.get("descriptionurl") or url),
            }
        )
        if len(results) >= limit:
            break
    return results


def search_pexels(query: str, limit: int) -> list[dict[str, str]]:
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("PEXELS_API_KEY is not set in environment.")
    url = f"https://api.pexels.com/videos/search?query={urllib.parse.quote(query)}&per_page={limit}"
    data = http_get_json(url, headers={"Authorization": api_key})
    results: list[dict[str, str]] = []
    for vid in data.get("videos", [])[:limit]:
        raw_files = [f for f in vid.get("video_files", []) if f.get("link") and (f.get("width") or 0) > 0]
        files = sorted(raw_files, key=lambda f: f.get("width") or 0, reverse=True)
        hd = next((f for f in files if (f.get("width") or 0) <= 1920), files[0] if files else None)
        if not hd:
            continue
        results.append(
            {
                "title": f"Pexels Video {vid.get('id')}",
                "url": hd["link"],
                "license": "Pexels License (Free Stock)",
                "attribution": f"Pexels / {vid.get('user', {}).get('name', 'Contributor')} ({vid.get('url', '')})",
            }
        )
    return results


def search_pixabay(query: str, limit: int, kind: str) -> list[dict[str, str]]:
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("PIXABAY_API_KEY is not set in environment.")
    per_page = max(3, min(limit, 50))
    params = urllib.parse.urlencode({"key": api_key, "q": query, "per_page": str(per_page), "safesearch": "true"})
    if kind == "stills":
        data = http_get_json(f"https://pixabay.com/api/?{params}")
        results: list[dict[str, str]] = []
        for hit in data.get("hits", [])[:limit]:
            img_url = hit.get("largeImageURL") or hit.get("webformatURL") or ""
            if not img_url:
                continue
            results.append(
                {
                    "title": f"Pixabay Image {hit.get('id')} ({hit.get('tags', '')})",
                    "url": img_url,
                    "license": "Pixabay Content License",
                    "attribution": f"Pixabay / {hit.get('user', 'Contributor')} ({hit.get('pageURL', '')})",
                }
            )
        return results

    data = http_get_json(f"https://pixabay.com/api/videos/?{params}")
    results = []
    for hit in data.get("hits", [])[:limit]:
        videos = hit.get("videos", {})
        chosen = videos.get("large") or videos.get("medium") or videos.get("small") or {}
        vid_url = chosen.get("url", "")
        if not vid_url:
            continue
        results.append(
            {
                "title": f"Pixabay Video {hit.get('id')} ({hit.get('tags', '')})",
                "url": vid_url,
                "license": "Pixabay Content License",
                "attribution": f"Pixabay / {hit.get('user', 'Contributor')} ({hit.get('pageURL', '')})",
            }
        )
    return results


def generate_runway_clip(
    prompt: str,
    project_dir: Path,
    scene_id: str,
    duration: int = 5,
    aspect: str = "16:9",
    image_file: str = "",
    timeout_sec: int = 300,
) -> Path:
    api_key = os.environ.get("RUNWAY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("RUNWAY_API_KEY is not set in environment.")
    headers = {"Authorization": f"Bearer {api_key}", "X-Runway-Version": "2024-11-06"}
    ratio = "720:1280" if aspect == "9:16" else ("960:960" if aspect == "1:1" else "1280:720")
    dur = 10 if duration >= 8 else 5

    if not image_file:
        raise RuntimeError("Runway gen4_turbo animates an image and cannot work from text alone. Give the first frame with --file <image>.")
    img_path = Path(image_file).resolve()
    if not img_path.is_file():
        raise FileNotFoundError(f"Reference image not found: {img_path}")
    print(
        "WARNING (PHI Check): Uploading local image to external Runway API — confirm all patient PHI/DICOM headers are removed.",
        file=sys.stderr,
    )
    mime = "image/jpeg" if img_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
    data_uri = f"data:{mime};base64,{base64.b64encode(img_path.read_bytes()).decode('ascii')}"
    endpoint = "https://api.dev.runwayml.com/v1/image_to_video"
    payload: dict[str, Any] = {
        "model": "gen4_turbo",
        "promptImage": data_uri,
        "promptText": prompt,
        "ratio": ratio,
        "duration": dur,
    }

    created = http_post_json(endpoint, payload, headers=headers)
    task_id = created.get("id")
    if not task_id:
        raise RuntimeError("Runway task creation failed (no task ID returned).")

    deadline = time.time() + timeout_sec
    video_url = ""
    while time.time() < deadline:
        status_data = http_get_json(f"https://api.dev.runwayml.com/v1/tasks/{urllib.parse.quote(str(task_id), safe='')}", headers=headers)
        st = str(status_data.get("status", "")).upper()
        if st == "SUCCEEDED":
            outputs = status_data.get("output")
            if isinstance(outputs, list) and outputs:
                video_url = str(outputs[0])
            elif isinstance(outputs, str) and outputs.strip():
                video_url = outputs.strip()
            else:
                raise RuntimeError(f"Runway task {task_id} succeeded with empty output.")
            break
        if st in {"FAILED", "CANCELLED"}:
            raise RuntimeError(f"Runway generation {st}: {status_data.get('failure', 'unknown error')}")
        time.sleep(5)

    if not video_url:
        raise TimeoutError(f"Runway task {task_id} did not finish within {timeout_sec}s.")

    out_path = unique_dest_path(project_dir / "assets" / "broll", f"{scene_id.lower()}_runway.mp4")
    download_url(video_url, out_path)
    rel = str(out_path.relative_to(project_dir))
    append_license_log(project_dir, scene_id, rel, "runway", "AI-Generated (Runway API)", f"Prompt: {prompt[:120]}")
    return out_path


def generate_kling_clip(
    prompt: str,
    project_dir: Path,
    scene_id: str,
    duration: int = 5,
    aspect: str = "16:9",
    timeout_sec: int = 300,
) -> Path:
    api_key = os.environ.get("KLING_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("KLING_API_KEY is not set in environment.")
    base_url = validate_https_url(os.environ.get("KLING_API_BASE", "https://api.klingai.com").rstrip("/"))
    headers = {"Authorization": f"Bearer {api_key}"}
    dur_str = "10" if duration >= 8 else "5"
    payload = {
        "model_name": "kling-v1-6",
        "prompt": prompt,
        "duration": dur_str,
        "aspect_ratio": aspect if aspect in {"16:9", "9:16", "1:1"} else "16:9",
        "mode": "std",
    }
    created = http_post_json(f"{base_url}/v1/videos/text2video", payload, headers=headers)
    task_id = created.get("data", {}).get("task_id") or created.get("task_id")
    if not task_id:
        raise RuntimeError("Kling task creation failed (no task ID returned).")

    deadline = time.time() + timeout_sec
    video_url = ""
    while time.time() < deadline:
        status_data = http_get_json(f"{base_url}/v1/videos/text2video/{urllib.parse.quote(str(task_id), safe='')}", headers=headers)
        data = status_data.get("data", status_data)
        st = str(data.get("task_status", "")).lower()
        if st == "succeed":
            videos = data.get("task_result", {}).get("videos", [])
            if videos:
                video_url = videos[0].get("url", "")
            if not video_url:
                raise RuntimeError(f"Kling task {task_id} succeeded without video URL.")
            break
        if st == "failed":
            raise RuntimeError(f"Kling generation failed: {data.get('task_status_msg', 'unknown error')}")
        time.sleep(5)

    if not video_url:
        raise TimeoutError(f"Kling task {task_id} did not finish within {timeout_sec}s.")

    out_path = unique_dest_path(project_dir / "assets" / "broll", f"{scene_id.lower()}_kling.mp4")
    download_url(video_url, out_path)
    rel = str(out_path.relative_to(project_dir))
    append_license_log(project_dir, scene_id, rel, "kling", "AI-Generated (Kling API)", f"Prompt: {prompt[:120]}")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Search/download open medical assets, generate AI clips, or register user files.")
    parser.add_argument("project_dir")
    parser.add_argument(
        "--source",
        required=True,
        choices=["openi", "wikimedia", "pexels", "pixabay", "runway", "kling", "nih3d", "register"],
    )
    parser.add_argument("--query", default="", help="Search query or AI video prompt.")
    parser.add_argument("--file", default="", help="Local user file path (for register or Runway image-to-video).")
    parser.add_argument("--kind", default="stills", choices=["stills", "broll", "meshes"])
    parser.add_argument("--scene", default="GENERAL", help="Scene ID for attribution log.")
    parser.add_argument("--license", default="User-owned / Institutional", help="License label for registered files.")
    parser.add_argument("--attribution", default="User provided", help="Attribution text.")
    parser.add_argument("--duration", type=int, default=5, help="Clip duration in seconds (Runway/Kling: 5 or 10).")
    parser.add_argument("--aspect", default="16:9", choices=["16:9", "9:16", "1:1"], help="Aspect ratio for AI video generation.")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--download-index", type=int, default=-1, help="0-based search result index to download.")
    parser.add_argument(
        "--accept-licence", action="store_true",
        help="Download although the licence is not public domain, CC0 or CC BY. Only after the user was told the licence and agreed.",
    )
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()

    if args.source == "register":
        if not args.file.strip():
            print("ERROR: --file is required when --source register.", file=sys.stderr)
            return 2
        src = Path(args.file).resolve()
        if not src.is_file():
            print(f"ERROR: Local asset file not found: {src}", file=sys.stderr)
            return 2
        try:
            dst, companions = stage_local_asset(project_dir, src, args.kind)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        rel = str(dst.relative_to(project_dir))
        append_license_log(project_dir, args.scene, rel, "user_upload", args.license, args.attribution)
        if licence_status(args.license) == "restricted":
            print(f"WARNING: '{args.license}' is {LICENCE_NOTE['restricted']}. Tell the user before it is used.", file=sys.stderr)
        print(f"Registered asset: {rel}" + (f" (+{len(companions)} companion file(s))" if companions else ""))
        return 0

    if args.source == "nih3d":
        print("3D anatomy that is free for any use with credit (check the licence of each file):")
        print("  Bundled with this skill      : anatomy_library.py (heart, kidney, liver, lungs, brain)")
        print("  HuBMAP 3D library (CC BY 4.0): https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html")
        print("  BodyParts3D (CC BY 4.0)      : https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html")
        print("  NIH 3D (licence per model)   : https://3d.nih.gov/ - take only CC0, CC BY or public domain")
        print("  Not suitable: Z-Anatomy and other share-alike or non-commercial models.")
        print(f"Stage via: asset_fetch.py {project_dir} --source register --kind meshes --file <model.glb>")
        return 0

    if is_offline_mode():
        print(
            f"ERROR: Remote asset source '{args.source}' is disabled in offline mode (MED_EDU_OFFLINE=1). "
            "Use --source register for local files.",
            file=sys.stderr,
        )
        return 2

    if not args.query.strip():
        print("ERROR: --query is required for repository search or AI generation.", file=sys.stderr)
        return 2

    try:
        if args.source == "runway":
            out_path = generate_runway_clip(
                args.query, project_dir, args.scene, duration=args.duration, aspect=args.aspect, image_file=args.file
            )
            print(f"Generated Runway clip -> {out_path.relative_to(project_dir)}")
            return 0
        if args.source == "kling":
            out_path = generate_kling_clip(
                args.query, project_dir, args.scene, duration=args.duration, aspect=args.aspect
            )
            print(f"Generated Kling clip -> {out_path.relative_to(project_dir)}")
            return 0

        if args.source == "openi":
            results = search_openi(args.query, args.limit)
            target_kind = "stills"
        elif args.source == "wikimedia":
            results = search_wikimedia(args.query, args.limit)
            target_kind = "stills"
        elif args.source == "pexels":
            results = search_pexels(args.query, args.limit)
            target_kind = "broll"
        elif args.source == "pixabay":
            target_kind = "stills" if args.kind == "stills" else "broll"
            results = search_pixabay(args.query, args.limit, target_kind)
        else:
            return 2

        if not results:
            print("No results found.")
            return 0

        for idx, item in enumerate(results):
            print(f"[{idx}] {item['title'][:80]} | {item['license']} ({LICENCE_NOTE[licence_status(item['license'])]}) | {item['url']}")

        if args.download_index >= 0:
            if args.download_index >= len(results):
                print(
                    f"ERROR: --download-index {args.download_index} out of range (0..{len(results) - 1}).",
                    file=sys.stderr,
                )
                return 2
            chosen = results[args.download_index]
            status = licence_status(chosen["license"])
            if status != "free" and not args.accept_licence:
                print(
                    f"BLOCKED: the licence '{chosen['license']}' is {LICENCE_NOTE[status]}. Choose another picture, "
                    "or tell the user and add --accept-licence if they agree.",
                    file=sys.stderr,
                )
                return 3
            ext = Path(urllib.parse.urlparse(chosen["url"]).path).suffix or (".mp4" if target_kind == "broll" else ".png")
            out_name = f"{args.scene.lower()}_{args.source}_{args.download_index}{ext}"
            out_path = unique_dest_path(project_dir / "assets" / target_kind, out_name)
            download_url(chosen["url"], out_path)
            rel = str(out_path.relative_to(project_dir))
            append_license_log(project_dir, args.scene, rel, args.source, chosen["license"], f"{chosen['attribution']}; {chosen.get('page') or chosen['url']}")
            print(f"Downloaded asset -> {rel}")
    except (RuntimeError, ValueError, urllib.error.URLError, TimeoutError, FileNotFoundError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
