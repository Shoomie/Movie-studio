#!/usr/bin/env python3
"""
Reusable, polite, rate-limited multi-angle reference photo collector for
Sundsvall heritage buildings using the Wikimedia Commons API.

Examples:
    python3 fetch_building_refs.py \
        --config stora_torget_refs_config.json \
        --out-dir refs/by_building \
        --max-per-building 8

    python3 fetch_building_refs.py \
        --query "knaust=Hotell Knaust Sundsvall;Knaust facade" \
        --query "hirschska_huset=Hirschska huset Sundsvall" \
        --out-dir refs/by_building \
        --max-per-building 6
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = (
    "SundsvallHeritageRefCollector/1.0 "
    "(architectural heritage research; polite rate-limited client) "
    "Python-urllib/3"
)

ALLOWED_MIMES = {"image/jpeg", "image/png", "image/webp"}
MIN_DIM = 400
MAX_DOWNLOAD_WIDTH = 1920

ANGLE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("closeup_detail", re.compile(r"\b(detail|detalj|close[\s_-]?up|närbild|portal|relief|ornament|balcony|balkong|window|fönster|clock|ur|statue|staty|plaque|plakett|gable|gavel|tower|torn|cupola|kupol|cornice|trappa|stair)\b", re.I)),
    ("interior", re.compile(r"\b(interiör|interior|inside|insida|hall|lobby|trappan|trapphus|staircase|stairwell|innergård|courtyard|atrium)\b", re.I)),
    ("aerial_overview", re.compile(r"\b(aerial|flyg|overview|vy|view|panoram|från\s+norra\s+berget|tak|roof)\b", re.I)),
    ("back_rear", re.compile(r"\b(back|rear|baksida|bakifrån|baksidan|gård|courtyard)\b", re.I)),
    ("side_angle", re.compile(r"\b(side|sida|sidan|sidvy|från\s+sidan|hörn|corner|diagonal|profile|profil)\b", re.I)),
    ("north_side", re.compile(r"\b(norr|norra|north)\b", re.I)),
    ("south_side", re.compile(r"\b(söder|södra|south)\b", re.I)),
    ("east_side", re.compile(r"\b(öster|östra|east)\b", re.I)),
    ("west_side", re.compile(r"\b(väster|västra|west)\b", re.I)),
    ("front_facade", re.compile(r"\b(front|fasad|facade|fram|framsida|entr[eé]|entrance)\b", re.I)),
]


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def slugify(value: str) -> str:
    s = value.lower()
    repl = {"å": "a", "ä": "a", "ö": "o", "é": "e", "ü": "u"}
    for k, v in repl.items():
        s = s.replace(k, v)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "image"


def infer_angle_notes(title: str, description: str = "") -> str:
    combined = f"{title} {description}"
    tags: list[str] = []
    for label, pat in ANGLE_PATTERNS:
        if pat.search(combined):
            tags.append(label)
    if not tags:
        return "inspect_visually"
    return ", ".join(tags) + " (inferred; verify visually)"


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_image_dimensions(path: Path) -> tuple[int | None, int | None]:
    """Read image width/height using Pillow if available, else minimal stdlib parser."""
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as im:
            return int(im.width), int(im.height)
    except Exception:
        pass

    try:
        data = path.read_bytes()
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)
        if data[:2] == b"\xff\xd8":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                i += 2
                if marker in (0xD8, 0xD9):
                    continue
                if i + 2 > len(data):
                    break
                seg_len = struct.unpack(">H", data[i : i + 2])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                    return int(w), int(h)
                i += seg_len
    except Exception:
        pass
    return None, None


class PoliteClient:
    def __init__(self, delay: float = 0.8, timeout: float = 25.0, max_retries: int = 4):
        self.delay = max(0.2, delay)
        self.timeout = timeout
        self.max_retries = max_retries
        self._last_req = 0.0

    def _sleep_if_needed(self) -> None:
        elapsed = time.monotonic() - self._last_req
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

    def fetch_bytes(self, url: str) -> bytes:
        for attempt in range(self.max_retries + 1):
            self._sleep_if_needed()
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    self._last_req = time.monotonic()
                    return resp.read()
            except urllib.error.HTTPError as e:
                self._last_req = time.monotonic()
                if e.code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    retry_after = e.headers.get("Retry-After")
                    wait = float(retry_after) if retry_after and retry_after.isdigit() else (2.0 ** (attempt + 1))
                    wait = min(max(wait, 1.5), 30.0)
                    print(f"  [retry {attempt + 1}] HTTP {e.code} for {url[:80]}... sleeping {wait:.1f}s", file=sys.stderr)
                    time.sleep(wait)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError) as e:
                self._last_req = time.monotonic()
                if attempt < self.max_retries:
                    wait = min(2.0 ** (attempt + 1), 20.0)
                    print(f"  [retry {attempt + 1}] {e} for {url[:80]}... sleeping {wait:.1f}s", file=sys.stderr)
                    time.sleep(wait)
                    continue
                raise
        raise RuntimeError(f"Failed after {self.max_retries} retries: {url}")

    def api_get(self, params: dict[str, Any]) -> dict[str, Any]:
        full_params = {"format": "json", "formatversion": "2", **params}
        url = f"{COMMONS_API}?{urllib.parse.urlencode(full_params)}"
        raw = self.fetch_bytes(url)
        return json.loads(raw.decode("utf-8"))


def _extract_imageinfo_pages(data: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for page in data.get("query", {}).get("pages", []):
        if page.get("missing") or "imageinfo" not in page:
            continue
        ii = page["imageinfo"][0]
        ext = ii.get("extmetadata", {})
        results.append(
            {
                "title": page.get("title", ""),
                "url": ii.get("url", ""),
                "thumburl": ii.get("thumburl", ""),
                "descriptionurl": ii.get("descriptionurl", ""),
                "width": ii.get("width"),
                "height": ii.get("height"),
                "thumbwidth": ii.get("thumbwidth"),
                "thumbheight": ii.get("thumbheight"),
                "size": ii.get("size"),
                "mime": ii.get("mime", ""),
                "sha1": ii.get("sha1", ""),
                "license": strip_html(ext.get("LicenseShortName", {}).get("value")),
                "license_url": strip_html(ext.get("LicenseUrl", {}).get("value")),
                "author": strip_html(ext.get("Artist", {}).get("value")),
                "description": strip_html(ext.get("ImageDescription", {}).get("value")),
                "datetime": strip_html(ext.get("DateTimeOriginal", {}).get("value")),
            }
        )
    return results


def commons_category_imageinfo(client: PoliteClient, category: str, limit: int = 25) -> list[dict[str, Any]]:
    if not category.startswith("Category:"):
        category = f"Category:{category}"
    try:
        data = client.api_get(
            {
                "action": "query",
                "generator": "categorymembers",
                "gcmtitle": category,
                "gcmtype": "file",
                "gcmlimit": min(limit, 50),
                "prop": "imageinfo",
                "iiprop": "url|size|mime|sha1|extmetadata",
                "iiurlwidth": MAX_DOWNLOAD_WIDTH,
                "maxlag": 5,
            }
        )
        return _extract_imageinfo_pages(data)
    except Exception as e:
        print(f"  [warn] category lookup failed for {category}: {e}", file=sys.stderr)
        return []


def commons_search_imageinfo(client: PoliteClient, query: str, limit: int = 20) -> list[dict[str, Any]]:
    try:
        data = client.api_get(
            {
                "action": "query",
                "generator": "search",
                "gsrnamespace": 6,  # File:
                "gsrsearch": query,
                "gsrlimit": min(limit, 50),
                "prop": "imageinfo",
                "iiprop": "url|size|mime|sha1|extmetadata",
                "iiurlwidth": MAX_DOWNLOAD_WIDTH,
                "maxlag": 5,
            }
        )
        return _extract_imageinfo_pages(data)
    except Exception as e:
        print(f"  [warn] search failed for {query!r}: {e}", file=sys.stderr)
        return []


def score_candidate(info: dict[str, Any], spec: dict[str, Any]) -> float:
    title = info.get("title", "")
    desc = info.get("description", "")
    text = f"{title} {desc}".lower()

    mime = info.get("mime", "")
    if mime not in ALLOWED_MIMES:
        return -999.0

    w = info.get("width") or 0
    h = info.get("height") or 0
    if w < MIN_DIM or h < MIN_DIM:
        return -999.0

    must_any = [k.lower() for k in spec.get("must_contain_any", [])]
    if must_any and not any(k in text for k in must_any):
        return -100.0

    exclude = [k.lower() for k in spec.get("exclude_keywords", [])]
    score = 0.0
    for kw in exclude:
        if kw in title.lower():
            return -200.0
        if kw in text:
            score -= 8.0

    for kw in spec.get("prefer_keywords", []):
        if kw.lower() in text:
            score += 4.0

    if "sundsvall" in text:
        score += 5.0

    # Slight boost for higher resolution landscape/square photos suitable for facade reading
    if w >= 1200 and h >= 800:
        score += 3.0
    elif w >= 800 and h >= 600:
        score += 1.5

    # Prefer diversity keywords (side/back/detail/front/facade)
    if re.search(r"\b(fasad|facade|front|side|sida|back|baksida|detail|detalj|gavel|hörn|corner)\b", text):
        score += 3.0

    # Penalize pure interior photos slightly unless none else
    if re.search(r"\b(interiör|interior|inside|insida|trappan|stair)\b", text):
        score -= 1.5

    # Deprioritize very old black-and-white/historical scans slightly compared to modern color photos
    if re.search(r"\b(18[5-9]\d|19[0-5]\d|vykort|postcard|arkivet|old)\b", text):
        score -= 2.0

    return score


def extension_for_mime(mime: str, url: str) -> str:
    if mime == "image/png":
        return ".png"
    if mime == "image/webp":
        return ".webp"
    if mime == "image/jpeg":
        return ".jpg"
    ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
    return ext if ext in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"


def normalize_title(title: str) -> str:
    return re.sub(r"\s+", " ", title.replace("_", " ")).strip().lower()


def load_existing_manifest(manifest_path: Path) -> list[dict[str, Any]]:
    if manifest_path.exists():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "images" in data:
                return list(data["images"])
            if isinstance(data, list):
                return data
        except Exception as e:
            print(f"[warn] could not read existing manifest {manifest_path}: {e}", file=sys.stderr)
    return []


def save_manifest(manifest_path: Path, district: str, entries: list[dict[str, Any]]) -> None:
    by_slug: dict[str, int] = {}
    for e in entries:
        s = e.get("building_slug", "unknown")
        by_slug[s] = by_slug.get(s, 0) + 1
    payload = {
        "district": district,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_images": len(entries),
        "counts_by_building": dict(sorted(by_slug.items())),
        "images": entries,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def register_local_seed_photos(
    out_dir: Path,
    entries: list[dict[str, Any]],
    seen_sha1: set[str],
    seen_titles: set[str],
    local_seeds: list[dict[str, Any]],
) -> int:
    added = 0
    for seed in local_seeds:
        src = Path(seed["src"])
        if not src.exists():
            print(f"  [skip missing local] {src}")
            continue
        slug = seed["slug"]
        digest = sha1_file(src)
        dest_dir = out_dir / slug
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_name = seed.get("dest_name") or f"local_{slugify(src.stem)}{src.suffix.lower()}"
        dest = dest_dir / dest_name

        # If already registered by sha1, skip duplicate copy
        if digest in seen_sha1:
            if not dest.exists():
                continue
            continue

        if not dest.exists():
            shutil.copy2(src, dest)
        w, h = get_image_dimensions(dest)
        title = seed.get("title") or src.name
        entries.append(
            {
                "building_slug": slug,
                "filename": dest.name,
                "local_path": str(dest),
                "title": title,
                "source": "local_existing",
                "source_url": seed.get("source_url") or str(src),
                "page_url": seed.get("page_url") or "",
                "license": seed.get("license") or "local_reference",
                "author": seed.get("author") or "unknown",
                "width": w,
                "height": h,
                "size_bytes": dest.stat().st_size,
                "sha1": digest,
                "angle_notes": seed.get("angle_notes") or infer_angle_notes(src.name),
                "description": seed.get("description") or f"Copied from existing local photo {src.name}",
            }
        )
        seen_sha1.add(digest)
        seen_titles.add(normalize_title(title))
        added += 1
        print(f"  [local] {slug}/{dest.name} ({w}x{h})")
    return added


def default_stora_torget_local_seeds(base_refs: Path, raw_photos_dir: Path) -> list[dict[str, Any]]:
    # Read existing refs/manifest.json if present for source URLs/titles
    old_meta: dict[str, dict[str, Any]] = {}
    old_manifest = base_refs / "manifest.json"
    if old_manifest.exists():
        try:
            for item in json.loads(old_manifest.read_text(encoding="utf-8")):
                if "file" in item:
                    old_meta[item["file"]] = item
        except Exception:
            pass

    seeds: list[dict[str, Any]] = [
        {
            "slug": "hirschska_huset",
            "src": raw_photos_dir / "01_stenstan_hirschska.jpg",
            "dest_name": "local_01_stenstan_hirschska.jpg",
            "angle_notes": "front_facade across Stora Torget (local raw photo; verify visually)",
        },
        {
            "slug": "holmstromska_huset",
            "src": raw_photos_dir / "01b_stenstan_holmstromska.jpg",
            "dest_name": "local_01b_stenstan_holmstromska.jpg",
            "angle_notes": "front_facade north side (local raw photo; verify visually)",
        },
        {
            "slug": "stadshuset",
            "src": raw_photos_dir / "02_stora_torget_stadshuset.jpg",
            "dest_name": "local_02_stora_torget_stadshuset.jpg",
            "angle_notes": "front_facade from Stora Torget (local raw photo; verify visually)",
        },
        {
            "slug": "gustav_ii_adolf_statue",
            "src": raw_photos_dir / "02b_stora_torget_statue.jpg",
            "dest_name": "local_02b_stora_torget_statue.jpg",
            "angle_notes": "statue in Stora Torget (local raw photo; verify angle visually)",
        },
        {
            "slug": "ahlens_block",
            "src": raw_photos_dir / "01c_stenstan_storgatan.jpg",
            "dest_name": "local_01c_stenstan_storgatan.jpg",
            "angle_notes": "Storgatan street view / Stenstan context (local raw photo; verify visually)",
        },
    ]

    for fname, slug in [
        ("hirschska_1.jpg", "hirschska_huset"),
        ("hirschska_2.jpg", "hirschska_huset"),
        ("knaust_1.jpg", "knaust"),
        ("knaust_2.jpg", "knaust"),
    ]:
        meta = old_meta.get(fname, {})
        seeds.append(
            {
                "slug": slug,
                "src": base_refs / fname,
                "dest_name": f"local_{fname}",
                "title": meta.get("title") or fname,
                "source_url": meta.get("url") or str(base_refs / fname),
                "angle_notes": infer_angle_notes(meta.get("title") or fname),
                "license": "Wikimedia Commons (see original title)",
            }
        )
    return seeds


def parse_cli_queries(query_args: list[str]) -> list[dict[str, Any]]:
    buildings: list[dict[str, Any]] = []
    for raw in query_args:
        if "=" in raw:
            slug_part, qs_part = raw.split("=", 1)
            slug = slugify(slug_part)
            queries = [q.strip() for q in qs_part.split(";") if q.strip()]
        else:
            slug = slugify(raw)
            queries = [raw.strip()]
        buildings.append(
            {
                "slug": slug,
                "name": slug,
                "categories": [],
                "queries": queries,
                "must_contain_any": [],
                "prefer_keywords": ["sundsvall", "fasad", "facade"],
                "exclude_keywords": ["karta", "map", "ritning"],
            }
        )
    return buildings


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect multi-angle building reference photos from Wikimedia Commons.")
    parser.add_argument("--config", type=Path, help="Path to JSON district config file.")
    parser.add_argument(
        "--query",
        action="append",
        default=[],
        help="Ad-hoc query: 'slug=query1;query2' (repeatable).",
    )
    parser.add_argument("--out-dir", type=Path, default=Path("refs/by_building"), help="Output directory.")
    parser.add_argument("--max-per-building", type=int, default=8, help="Max total images per building slug.")
    parser.add_argument("--delay", type=float, default=0.8, help="Polite delay between HTTP requests in seconds.")
    parser.add_argument("--seed-stora-torget-locals", action="store_true", help="Copy/register existing Stora Torget local photos.")
    parser.add_argument(
        "--raw-photos-dir",
        type=Path,
        default=Path("/run/media/simon/Dunderdisken/Programmering/Anime/projects/002_sundsvall_future/references/raw_photos"),
    )
    parser.add_argument(
        "--base-refs-dir",
        type=Path,
        default=Path("/run/media/simon/Dunderdisken/Programmering/Anime/experiments/pipelines/stora_torget_heritage_full/refs"),
    )
    parser.add_argument("--only", help="Comma-separated list of building slugs to process.")
    args = parser.parse_args()

    district = "custom"
    buildings: list[dict[str, Any]] = []
    if args.config:
        cfg = json.loads(args.config.read_text(encoding="utf-8"))
        district = cfg.get("district", district)
        buildings.extend(cfg.get("buildings", []))
    if args.query:
        buildings.extend(parse_cli_queries(args.query))
    if not buildings:
        parser.error("Provide --config and/or --query.")

    if args.only:
        wanted = {s.strip() for s in args.only.split(",") if s.strip()}
        buildings = [b for b in buildings if b["slug"] in wanted]

    out_dir: Path = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"

    entries = load_existing_manifest(manifest_path)
    seen_sha1: set[str] = {e["sha1"] for e in entries if e.get("sha1")}
    seen_titles: set[str] = {normalize_title(e["title"]) for e in entries if e.get("title")}

    # Prune entries whose local files were deleted
    valid_entries: list[dict[str, Any]] = []
    for e in entries:
        lp = Path(e.get("local_path", ""))
        if lp.exists():
            valid_entries.append(e)
    entries = valid_entries

    if args.seed_stora_torget_locals:
        print("[seed] Registering existing local reference photos...")
        seeds = default_stora_torget_local_seeds(args.base_refs_dir.resolve(), args.raw_photos_dir.resolve())
        register_local_seed_photos(out_dir, entries, seen_sha1, seen_titles, seeds)
        save_manifest(manifest_path, district, entries)

    client = PoliteClient(delay=args.delay)

    for spec in buildings:
        slug = spec["slug"]
        target_max = int(spec.get("max_images", args.max_per_building))
        if args.max_per_building > 0:
            target_max = min(target_max, args.max_per_building)

        existing_for_slug = [e for e in entries if e.get("building_slug") == slug]
        if len(existing_for_slug) >= target_max:
            print(f"[{slug}] Already has {len(existing_for_slug)}/{target_max} images, skipping search.")
            continue

        print(f"\n[{slug}] Searching Wikimedia Commons (have {len(existing_for_slug)}/{target_max})...")
        infos: list[dict[str, Any]] = []
        seen_cand_norm: set[str] = set()

        for cat in spec.get("categories", []):
            for info in commons_category_imageinfo(client, cat, limit=25):
                nt = normalize_title(info.get("title", ""))
                if nt and nt not in seen_cand_norm:
                    seen_cand_norm.add(nt)
                    infos.append(info)

        # Only run text queries if categories didn't already yield plenty of candidates
        if len(infos) < target_max * 2:
            for q in spec.get("queries", []):
                for info in commons_search_imageinfo(client, q, limit=18):
                    nt = normalize_title(info.get("title", ""))
                    if nt and nt not in seen_cand_norm:
                        seen_cand_norm.add(nt)
                        infos.append(info)
                if len(infos) >= target_max * 3:
                    break

        if not infos:
            print(f"  [{slug}] No candidates found.")
            continue

        scored: list[tuple[float, dict[str, Any]]] = []
        for info in infos:
            sc = score_candidate(info, spec)
            if sc > -50.0:
                scored.append((sc, info))
        scored.sort(key=lambda x: x[0], reverse=True)

        print(f"  [{slug}] {len(infos)} titles -> {len(scored)} eligible candidates.")

        slug_dir = out_dir / slug
        slug_dir.mkdir(parents=True, exist_ok=True)
        need = target_max - len(existing_for_slug)
        downloaded = 0

        for sc, info in scored:
            if downloaded >= need:
                break
            title = info["title"]
            nt = normalize_title(title)
            sha = info.get("sha1", "")
            if nt in seen_titles or (sha and sha in seen_sha1):
                continue

            # Prefer 1920px thumbnail for huge originals to be polite to Wikimedia and fast to read
            use_thumb = bool(info.get("thumburl")) and (info.get("width") or 0) > MAX_DOWNLOAD_WIDTH
            dl_url = info["thumburl"] if use_thumb else info["url"]
            if not dl_url:
                continue

            ext = extension_for_mime(info.get("mime", ""), dl_url)
            stem = slugify(title.removeprefix("File:").rsplit(".", 1)[0])[:64]
            dest = slug_dir / f"wm_{stem}{ext}"
            if dest.exists():
                existing_sha = sha1_file(dest)
                seen_sha1.add(existing_sha)
                seen_titles.add(nt)
                continue

            try:
                data = client.fetch_bytes(dl_url)
            except Exception as e:
                print(f"  [warn] download failed for {title}: {e}", file=sys.stderr)
                continue

            dest.write_bytes(data)
            actual_sha = sha1_file(dest)
            # Deduplicate against already downloaded exact bytes too
            if actual_sha in seen_sha1 or (sha and sha in seen_sha1):
                dest.unlink(missing_ok=True)
                continue

            w, h = get_image_dimensions(dest)
            entry = {
                "building_slug": slug,
                "filename": dest.name,
                "local_path": str(dest),
                "title": title,
                "source": "wikimedia_commons",
                "source_url": info.get("url", dl_url),
                "download_url": dl_url,
                "page_url": info.get("descriptionurl", ""),
                "license": info.get("license") or "unknown",
                "license_url": info.get("license_url") or "",
                "author": info.get("author") or "unknown",
                "datetime": info.get("datetime") or "",
                "width": w or info.get("thumbwidth") or info.get("width"),
                "height": h or info.get("thumbheight") or info.get("height"),
                "orig_width": info.get("width"),
                "orig_height": info.get("height"),
                "size_bytes": len(data),
                "sha1": sha or actual_sha,
                "local_sha1": actual_sha,
                "score": round(sc, 2),
                "angle_notes": infer_angle_notes(title, info.get("description", "")),
                "description": (info.get("description") or "")[:400],
            }
            entries.append(entry)
            seen_titles.add(nt)
            if sha:
                seen_sha1.add(sha)
            seen_sha1.add(actual_sha)
            downloaded += 1
            print(f"  [ok] {slug}/{dest.name} ({entry['width']}x{entry['height']}, score={sc:.1f}, lic={entry['license']})")

        # Persist manifest after every building so other workers can inspect immediately!
        save_manifest(manifest_path, district, entries)
        print(f"  [{slug}] saved manifest ({len(existing_for_slug) + downloaded}/{target_max} total).")

    print(f"\nDone. Total registered images: {len(entries)}. Manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
