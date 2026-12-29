#!/usr/bin/env python3
"""Search/download open medical assets (NIH Open-i, Wikimedia, Pexels, Pixabay) or generate AI clips (Runway, Kling) and log attribution."""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "med-edu-video-studio/1.0 (Postgraduate Medical Education Skill)"


def http_get_json(url: str, headers: dict[str, str] | None = None) -> Any:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_post_json(url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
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
        return json.loads(resp.read().decode("utf-8"))


def download_url(url: str, out_path: Path, headers: dict[str, str] | None = None) -> None:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=120) as resp:
        out_path.write_bytes(resp.read())


def append_license_log(project_dir: Path, scene_id: str, asset_rel: str, provider: str, license_str: str, attribution: str) -> None:
    log_path = project_dir / "assets_license.md"
    if not log_path.exists():
        log_path.write_text(
            "# Visual & Audio Asset Attribution Log\n\n"
            "| Scene | Asset File | Provider / Repository | License | Attribution |\n"
            "| :--- | :--- | :--- | :--- | :--- |\n",
            encoding="utf-8",
        )
    safe_attr = attribution.replace("|", "/").replace("\n", " ")[:180]
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"| `{scene_id}` | `{asset_rel}` | {provider} | {license_str} | {safe_attr} |\n")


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
                "title": item.get("title", "NIH Open-i Figure"),
                "url": full_url,
                "license": item.get("licenseType", "Open Access / PMC"),
                "attribution": f"NIH Open-i / {item.get('journal_title', 'PMC')} (PMID: {item.get('pmid', 'N/A')})",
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
            "gsrlimit": str(limit),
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
        meta = info.get("extmetadata", {})
        results.append(
            {
                "title": page.get("title", "Wikimedia File"),
                "url": info.get("url", ""),
                "license": meta.get("LicenseShortName", {}).get("value", "CC / Public Domain"),
                "attribution": meta.get("Artist", {}).get("value", "Wikimedia Commons contributor"),
            }
        )
    return results


def search_pexels(query: str, limit: int) -> list[dict[str, str]]:
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("PEXELS_API_KEY is not set in environment.")
    url = f"https://api.pexels.com/videos/search?query={urllib.parse.quote(query)}&per_page={limit}"
    data = http_get_json(url, headers={"Authorization": api_key})
    results: list[dict[str, str]] = []
    for vid in data.get("videos", [])[:limit]:
        files = sorted(vid.get("video_files", []), key=lambda f: f.get("width", 0), reverse=True)
        hd = next((f for f in files if f.get("width", 0) <= 1920), files[0] if files else None)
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
    if kind == "stills":
        params = urllib.parse.urlencode({"key": api_key, "q": query, "per_page": str(per_page), "safesearch": "true"})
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

    params = urllib.parse.urlencode({"key": api_key, "q": query, "per_page": str(per_page), "safesearch": "true"})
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
    ratio = "720:1280" if aspect == "9:16" else "1280:720"
    dur = 10 if duration >= 8 else 5

    if image_file:
        img_path = Path(image_file).resolve()
        if not img_path.exists():
            raise FileNotFoundError(f"Reference image not found: {img_path}")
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
    else:
        endpoint = "https://api.dev.runwayml.com/v1/text_to_video"
        payload = {
            "model": "gen4_turbo",
            "promptText": prompt,
            "ratio": ratio,
            "duration": dur,
        }

    created = http_post_json(endpoint, payload, headers=headers)
    task_id = created.get("id")
    if not task_id:
        raise RuntimeError(f"Runway task creation failed: {created}")

    deadline = time.time() + timeout_sec
    video_url = ""
    while time.time() < deadline:
        status_data = http_get_json(f"https://api.dev.runwayml.com/v1/tasks/{task_id}", headers=headers)
        st = str(status_data.get("status", "")).upper()
        if st == "SUCCEEDED":
            outputs = status_data.get("output") or []
            video_url = outputs[0] if isinstance(outputs, list) and outputs else str(outputs)
            break
        if st in {"FAILED", "CANCELLED"}:
            raise RuntimeError(f"Runway generation {st}: {status_data.get('failure', status_data)}")
        time.sleep(5)

    if not video_url:
        raise TimeoutError(f"Runway task {task_id} did not finish within {timeout_sec}s.")

    out_path = project_dir / "assets" / "broll" / f"{scene_id.lower()}_runway.mp4"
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
    base_url = os.environ.get("KLING_API_BASE", "https://api.klingai.com").rstrip("/")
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
        raise RuntimeError(f"Kling task creation failed: {created}")

    deadline = time.time() + timeout_sec
    video_url = ""
    while time.time() < deadline:
        status_data = http_get_json(f"{base_url}/v1/videos/text2video/{task_id}", headers=headers)
        data = status_data.get("data", status_data)
        st = str(data.get("task_status", "")).lower()
        if st == "succeed":
            videos = data.get("task_result", {}).get("videos", [])
            if videos:
                video_url = videos[0].get("url", "")
            break
        if st == "failed":
            raise RuntimeError(f"Kling generation failed: {data.get('task_status_msg', data)}")
        time.sleep(5)

    if not video_url:
        raise TimeoutError(f"Kling task {task_id} did not finish within {timeout_sec}s.")

    out_path = project_dir / "assets" / "broll" / f"{scene_id.lower()}_kling.mp4"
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
    parser.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"], help="Aspect ratio for AI video generation.")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--download-index", type=int, default=-1, help="0-based search result index to download.")
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()

    if args.source == "register":
        src = Path(args.file).resolve()
        if not src.exists():
            print(f"ERROR: Local asset not found: {src}", file=sys.stderr)
            return 2
        dst = project_dir / "assets" / args.kind / src.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        rel = str(dst.relative_to(project_dir))
        append_license_log(project_dir, args.scene, rel, "user_upload", args.license, args.attribution)
        print(f"Registered asset: {rel}")
        return 0

    if args.source == "nih3d":
        print("Open-Source 3D Anatomy Mesh Repositories (glTF/GLB/OBJ):")
        print("  1. BodyParts3D (DBCLS, CC-BY-SA 2.1 JP): https://lifesciencedb.jp/bp3d/")
        print("  2. Z-Anatomy (Open-source Blender/glTF full human atlas): https://www.z-anatomy.com/")
        print("  3. NIH 3D (National Institutes of Health open models): https://3d.nih.gov/")
        print(f"Stage downloaded .glb/.gltf files via: asset_fetch.py {project_dir} --source register --kind meshes --file <model.glb>")
        return 0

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
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not results:
        print("No results found.")
        return 0

    for idx, item in enumerate(results):
        print(f"[{idx}] {item['title']}\n    URL: {item['url']}\n    License: {item['license']} | {item['attribution']}")

    if 0 <= args.download_index < len(results):
        chosen = results[args.download_index]
        ext = Path(urllib.parse.urlparse(chosen["url"]).path).suffix or (".mp4" if target_kind == "broll" else ".png")
        out_name = f"{args.scene.lower()}_{args.source}_{args.download_index}{ext}"
        out_path = project_dir / "assets" / target_kind / out_name
        download_url(chosen["url"], out_path)
        rel = str(out_path.relative_to(project_dir))
        append_license_log(project_dir, args.scene, rel, args.source, chosen["license"], chosen["attribution"])
        print(f"\nDownloaded asset -> {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
