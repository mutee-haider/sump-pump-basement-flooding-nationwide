#!/usr/bin/env python3
"""Import openly licensed, real restoration photographs into a static website.

Source: https://idrycolumbus.com/free-restoration-photos/
License advertised by the source: Creative Commons Attribution 4.0.
Do not claim the images depict MH Restoration jobs, crews, or local service areas.
Photos are selected from the source's own gallery and their URLs are recorded.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
import time
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote

import requests
from bs4 import BeautifulSoup, Tag
from PIL import Image, ImageOps, UnidentifiedImageError

BASE = "https://idrycolumbus.com"
PAGE = BASE + "/free-restoration-photos/"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "images" / "restoration"
LIMITS = {
    "water-damage": 18,
    "drying-equipment": 7,
    "moisture-testing": 10,
    "thermal-imaging": 6,
    "crawl-space-restoration": 9,
    "mold-remediation": 9,
    "commercial-damage": 5,
    "sewage-cleanup": 6,
}
ALLOWED_HOSTS = {"idrycolumbus.com", "www.idrycolumbus.com"}
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; restoration-image-import/1.0; contact: site-owner)",
           "Referer": PAGE}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text[:80].strip("-") or "restoration-photo"


def category(title: str) -> str | None:
    label = re.sub(r"\s+", " ", title).lower().strip()
    for name in LIMITS:
        if name.replace("-", " ") in label:
            return name
    return None


def image_url(img: Tag) -> str | None:
    """Prefer the gallery's original image link, then its own high-quality src."""
    parent = img
    for _ in range(5):
        if parent is None:
            break
        if parent.name == "a":
            href = parent.get("href", "").split("?")[0]
            if re.search(r"\.(?:jpe?g|png|webp)$", href, re.I):
                u = urljoin(PAGE, href)
                if urlparse(u).hostname in ALLOWED_HOSTS:
                    return u
        parent = parent.parent
    for attr in ("data-full", "data-original", "data-src", "src"):
        value = (img.get(attr) or "").split("?")[0]
        if not value or value.startswith("data:"):
            continue
        u = urljoin(PAGE, value)
        if urlparse(u).hostname in ALLOWED_HOSTS and re.search(r"\.(?:jpe?g|png|webp)$", urlparse(u).path, re.I):
            return u
    return None


def collect() -> dict[str, list[dict]]:
    response = SESSION.get(PAGE, timeout=35)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    collected = defaultdict(list)
    seen = set()
    current = None
    for node in soup.descendants:
        if not isinstance(node, Tag):
            continue
        if node.name == "h2":
            current = category(node.get_text(" ", strip=True))
        if node.name != "img" or current not in LIMITS:
            continue
        url = image_url(node)
        if not url or "/wp-content/uploads/" not in url:
            continue
        # Same photograph may appear in a preview and a larger gallery image.
        basename = unquote(urlparse(url).path).split("/")[-1]
        normalized = re.sub(r"-\d+x\d+(?=\.)", "", basename).lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        label = re.sub(r"\s+", " ", node.get("alt", "")).strip()
        if not label or len(label) < 10:
            label = normalized.rsplit(".", 1)[0].replace("-", " ")
        label = re.sub(r"\s+during professional restoration project in columbus ohio.*$", "", label, flags=re.I)
        collected[current].append({"source_url": url, "alt": label[:180], "category": current})
    print("Gallery image candidates:", {key: len(val) for key, val in collected.items()}, flush=True)
    if sum(map(len, collected.values())) < 50:
        raise RuntimeError("Source gallery returned fewer than 50 qualifying photos; refusing unrelated filler.")
    return collected


def download_one(item: dict) -> dict | None:
    url = item["source_url"]
    try:
        res = SESSION.get(url, timeout=40)
        res.raise_for_status()
        if len(res.content) > 18_000_000:
            raise ValueError("Image is too large for safe processing")
        raw_hash = hashlib.sha256(res.content).hexdigest()
        image = Image.open(io.BytesIO(res.content))
        image = ImageOps.exif_transpose(image)
        if image.width < 500 or image.height < 350:
            raise ValueError(f"Resolution too small: {image.size}")
        image.thumbnail((1500, 1100), Image.Resampling.LANCZOS)
        if image.mode != "RGB":
            image = image.convert("RGB")
        output = io.BytesIO()
        image.save(output, "WEBP", quality=78, method=6)
        if output.tell() > 360_000:
            output = io.BytesIO()
            image.save(output, "WEBP", quality=70, method=6)
        return {**item, "bytes": output.getvalue(), "width": image.width,
                "height": image.height, "source_sha256": raw_hash}
    except (requests.RequestException, UnidentifiedImageError, OSError, ValueError) as exc:
        print("Image unavailable:", url, type(exc).__name__, str(exc)[:120], flush=True)
        return None


def download_library(candidates: dict[str, list[dict]]) -> list[dict]:
    saved = []
    used = set()
    image_hashes = set()
    for cat, limit in LIMITS.items():
        count = 0
        for item in candidates.get(cat, []):
            if count >= limit:
                break
            photo = download_one(item)
            if photo is None or photo["source_sha256"] in image_hashes:
                continue
            image_hashes.add(photo["source_sha256"])
            name = slugify(photo["alt"])
            filename = f"{name}.webp"
            index = 2
            while f"{cat}/{filename}" in used:
                filename = f"{name}-{index:02}.webp"
                index += 1
            used.add(f"{cat}/{filename}")
            dest = IMAGES / cat / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(photo.pop("bytes"))
            photo["filename"] = dest.relative_to(ROOT).as_posix()
            photo["credit"] = "iDry Columbus"
            photo["license"] = "CC BY 4.0"
            photo["license_url"] = LICENSE
            photo["source_gallery"] = PAGE
            photo["modifications"] = "Resized and recompressed as optimized WebP; no scene edits"
            saved.append(photo)
            count += 1
            time.sleep(0.08)
        print(cat, "imported", count, "of", limit, flush=True)
    if len(saved) < 50:
        raise RuntimeError(f"Only {len(saved)} usable photos imported; need at least 50. Do not commit partial library.")
    return saved


def best_photo(photos: list[dict], page: Path, ordinal: int) -> dict:
    rel = page.relative_to(ROOT).as_posix()
    if rel == "index.html":
        keywords = ["flooded basement", "standing water", "flood damage"]
    elif "services/" in rel:
        terms = rel.split("/")[1].replace("-", " ")
        keywords = [terms, terms.replace("restoration", "").strip(), "water damage"]
    elif "blog/" in rel:
        keywords = ["flooded basement", "water damage"]
    elif "locations/" in rel:
        keywords = ["basement", "flood", "water", "drying"]
    else:
        keywords = ["water damage", "flood cleanup"]
    def score(photo: dict) -> int:
        haystack = (photo["alt"] + " " + photo["category"].replace("-", " ")).lower()
        points = sum(10 for x in keywords if x and x in haystack)
        terms = set(" ".join(keywords).split()) - {"and", "after", "water", "the", "damage"}
        points += sum(1 for t in terms if t in haystack)
        if "locations/" in rel and photo["category"] in ("water-damage", "drying-equipment"):
            points += 8
        if "mold" not in rel and photo["category"] == "mold-remediation":
            points -= 8
        if "sewage" not in rel and "contaminated" not in rel and photo["category"] == "sewage-cleanup":
            points -= 8
        return points
    ranked = sorted(photos, key=lambda p: (-score(p), p["filename"]))
    top = ranked[: min(len(ranked), 8)]
    return top[ordinal % len(top)]


def add_image_to_page(page: Path, photo: dict, *, eager: bool = False) -> bool:
    source = page.read_text(encoding="utf-8")
    if 'class="restoration-photo"' in source:
        return False
    alt = html.escape(photo["alt"], quote=True)
    src = "/" + photo["filename"]
    image = (
        '<figure class="restoration-photo">'
        f'<img src="{src}" alt="{alt}" width="{photo["width"]}" height="{photo["height"]}" '
        f'loading="{"eager" if eager else "lazy"}" decoding="async" '
        f'{"fetchpriority=\"high\" " if eager else ""}'
        'sizes="(max-width: 800px) 100vw, 1100px">'
        '<figcaption>Real restoration photo by iDry Columbus (CC BY 4.0), '
        '<a href="/image-credits/">used as an example</a>; not an MH Restoration job.</figcaption>'
        '</figure>'
    )
    # Insert at the end of the hero, after the CTA buttons, using the site's existing markup.
    needle = '</div></div></section><div class="wrap main-content">'
    if needle not in source:
        print("Skipping page with different hero structure:", page, flush=True)
        return False
    source = source.replace(needle, '</div>' + image + '</div></section><div class="wrap main-content">', 1)
    footer_needle = '<a href="/privacy-policy.html">Privacy</a>'
    if footer_needle in source:
        source = source.replace(footer_needle, '<a href="/image-credits/">Photo credits</a>' + footer_needle, 1)
    page.write_text(source, encoding="utf-8")
    return True


def credit_page(photos: list[dict]) -> None:
    lines = []
    for photo in photos:
        label = html.escape(photo["alt"])
        local = html.escape("/" + photo["filename"], quote=True)
        original = html.escape(photo["source_url"], quote=True)
        lines.append(f'<li><a href="{local}">{label}</a> — '
                     f'<a href="{original}" rel="noopener">original</a>. '
                     'Photographer/source: iDry Columbus; resized and WebP compressed.</li>')
    content = """<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="robots" content="index,follow">
    <link rel="canonical" href="https://floodedbasementsumppump.us/image-credits/">
    <link rel="stylesheet" href="/css/style.css">
    <title>Photo Credits and Licenses | MH Restoration</title>
    <meta name="description" content="Source and attribution for real licensed restoration images used as illustrations on this website.">
    </head><body><main class="wrap main-content"><p><a href="/">Home</a></p>
    <h1>Photo Credits &amp; Image Licenses</h1>
    <p>These are real restoration photographs supplied by <a href="https://idrycolumbus.com/free-restoration-photos/">iDry Columbus</a>.
    They show source projects from Ohio, not MH Restoration personnel, work, customer properties or local service areas.</p>
    <p>Used under <a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons Attribution 4.0</a>.
    Photos have been resized and converted to WebP. Original copyright remains with its respective owner.
    This credit does not imply endorsement or partnership.</p>
    <ol>""" + "\n".join(lines) + """</ol></main></body></html>"""
    dest = ROOT / "image-credits" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")


def integrate(photos: list[dict]) -> int:
    targets = [ROOT / "index.html", ROOT / "services" / "index.html",
               ROOT / "locations" / "index.html", ROOT / "blog" / "index.html"]
    targets.extend(sorted((ROOT / "services").glob("*/index.html")))
    targets.extend(sorted((ROOT / "locations").glob("*/index.html")))
    targets.extend(sorted((ROOT / "locations").glob("*/*/index.html")))
    targets.extend(sorted((ROOT / "locations").glob("*/*/*/index.html")))
    targets.extend(sorted((ROOT / "blog").glob("*/index.html")))
    changed = 0
    for i, target in enumerate(targets):
        if target.exists() and add_image_to_page(target, best_photo(photos, target, i),
                                                   eager=target == ROOT / "index.html"):
            changed += 1
    css = ROOT / "css" / "style.css"
    styles = css.read_text(encoding="utf-8")
    if ".restoration-photo{" not in styles:
        styles += """
/* Real licensed photo presentation; source attribution remains visible */
.restoration-photo{max-width:1040px;margin:30px 0 0}
.restoration-photo img{display:block;width:100%;height:auto;max-height:540px;object-fit:cover;
  border-radius:16px;box-shadow:0 12px 32px rgba(9,39,63,.14)}
.restoration-photo figcaption{font-size:.78rem;color:#526778;margin-top:9px}
.restoration-photo figcaption a{color:#175b97}
"""
        css.write_text(styles, encoding="utf-8")
    sitemap = ROOT / "sitemap.xml"
    xml = sitemap.read_text(encoding="utf-8")
    if "/image-credits/" not in xml:
        xml = xml.replace("</urlset>", "  <url><loc>https://floodedbasementsumppump.us/image-credits/</loc></url>\n</urlset>")
        sitemap.write_text(xml, encoding="utf-8")
    credit_page(photos)
    return changed


def main() -> None:
    library = download_library(collect())
    metadata = sorted(library, key=lambda p: p["filename"])
    (ROOT / "images" / "photo-library.json").write_text(
        json.dumps({"source": PAGE, "license": LICENSE, "count": len(metadata),
                    "imported": str(date.today()), "photos": metadata},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    counts = defaultdict(int)
    for item in metadata:
        counts[item["category"]] += 1
    (ROOT / "images" / "PHOTO-CREDITS.md").write_text(
        "# Real restoration image credits\n\n"
        "All photographs supplied by iDry Columbus: " + PAGE + "\n\n"
        "License: Creative Commons Attribution 4.0: " + LICENSE + "\n\n"
        "These are real Columbus, Ohio source projects; not MH Restoration jobs. "
        "Modified only by resizing and WebP compression. "
        "Original source URL, dimensions, and full license recorded in photo-library.json.\n\n"
        "Categories: " + json.dumps(counts) + "\n", encoding="utf-8"
    )
    changed = integrate(metadata)
    print(f"SUCCESS: {len(metadata)} real photos downloaded into images/restoration/; {changed} pages integrated.", flush=True)


if __name__ == "__main__":
    main()
