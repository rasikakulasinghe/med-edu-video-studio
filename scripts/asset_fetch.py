#!/usr/bin/env python3
"""Search/download open medical assets (NIH Open-i, Wikimedia, Pexels/Pixabay) and log attribution."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Search/download open medical assets or register user files.")
    parser.add_argument("project_dir")
    parser.add_argument(
        "--source",
        required=True,
        choices=["openi", "wikimedia", "pexels", "nih3d", "register"],
    )
    parser.add_argument("--query", default="", help="Search query for open repositories.")
    parser.add_argument("--file", default="", help="Local user file path when --source register.")
    parser.add_argument("--kind", default="stills", choices=["stills", "broll", "meshes"])
    parser.add_argument("--scene", default="GENERAL", help="Scene ID for attribution log.")
    parser.add_argument("--license", default="User-owned / Institutional", help="License label for registered files.")
    parser.add_argument("--attribution", default="User provided", help="Attribution text.")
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
        print("ERROR: --query is required for repository search.", file=sys.stderr)
        return 2

    if args.source == "openi":
        results = search_openi(args.query, args.limit)
        target_kind = "stills"
    elif args.source == "wikimedia":
        results = search_wikimedia(args.query, args.limit)
        target_kind = "stills"
    elif args.source == "pexels":
        results = search_pexels(args.query, args.limit)
        target_kind = "broll"
    else:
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
        out_path.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(chosen["url"], headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as resp:
            out_path.write_bytes(resp.read())
        rel = str(out_path.relative_to(project_dir))
        append_license_log(project_dir, args.scene, rel, args.source, chosen["license"], chosen["attribution"])
        print(f"\nDownloaded asset -> {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
