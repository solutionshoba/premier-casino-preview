"""Capture the published Premier Casino Webflow pages and the files they load.

Writes pages/, assets/ and manifest.json in the format build.py reads. Keep the
snapshot outside this repository; it belongs in the private migration workspace.

    python3 snapshot.py /path/to/migration/2026-12-03/production-webflow
"""

import argparse
import hashlib
import html
import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from build import PAGES

ORIGIN = "https://www.premiercasino.tz"
ASSET_HOSTS = {
    "cdn.prod.website-files.com",
    "s3.amazonaws.com",
    "cdn.jsdelivr.net",
    "ajax.googleapis.com",
    "d3e54v103j8qbb.cloudfront.net",
}
ASSET_EXT = re.compile(r"\.(?:css|js|webp|png|jpe?g|gif|svg|avif|ico|otf|ttf|woff2?|pdf|mp4|webm|json)$", re.I)
ABSOLUTE = re.compile(r"https?://[^\s\"'<>()\\]+")
CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")\s]+)")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, response.headers.get("Content-Type", ""), response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get("Content-Type", ""), b""
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2)


def is_asset(url):
    parts = urlsplit(url)
    if parts.hostname not in ASSET_HOSTS:
        return False
    if parts.hostname == "s3.amazonaws.com" and "/webflow-prod-assets/" not in parts.path:
        return False
    return bool(ASSET_EXT.search(parts.path)) or parts.hostname != "cdn.prod.website-files.com"


def local_name(url):
    stem = re.sub(r"%([0-9A-F]{2})", r"_\1", Path(urlsplit(url).path).name)
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem)[-90:]
    return f"assets/{hashlib.sha256(url.encode()).hexdigest()[:12]}-{stem}"


def references(text, base):
    found = set()
    for raw in ABSOLUTE.findall(html.unescape(text)):
        url = raw.rstrip(".,;")
        if is_asset(url):
            found.add(url)
    for raw in CSS_URL.findall(text):
        if raw.startswith("data:"):
            continue
        url = urljoin(base, raw)
        if is_asset(url):
            found.add(url)
    return found


def capture(output, cms_media):
    (output / "pages").mkdir(parents=True, exist_ok=True)
    (output / "assets").mkdir(exist_ok=True)
    pages, queue, origin_of = [], [], {}
    for route, filename in PAGES.items():
        status, _, body = fetch(ORIGIN + route)
        text = body.decode("utf-8")
        (output / "pages" / filename).write_text(text)
        title = re.search(r"<title>(.*?)</title>", text, re.S)
        pages.append({"route": route, "finalUrl": ORIGIN + route, "status": status,
                      "title": html.unescape(title[1]) if title else None, "file": f"pages/{filename}"})
        for url in sorted(references(text, ORIGIN + route)):
            origin_of.setdefault(url, [route])
            queue.append(url)
    for url in cms_media:
        origin_of.setdefault(url, ["CMS CSV"])
        queue.append(url)

    assets, seen = [], set()
    while queue:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        status, kind, body = fetch(url)
        entry = {"url": url, "from": origin_of[url], "httpStatus": status}
        if status == 200 and body:
            file = local_name(url)
            (output / file).write_bytes(body)
            entry.update(file=file, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(), type=kind)
            if "css" in kind or "javascript" in kind or url.endswith((".css", ".js")):
                for child in sorted(references(body.decode("utf-8", "replace"), url)):
                    origin_of.setdefault(child, [url])
                    queue.append(child)
        assets.append(entry)
        print(f"{status} {url[:110]}")

    (output / "robots.txt").write_bytes(fetch(ORIGIN + "/robots.txt")[2])
    manifest = {"source": ORIGIN, "capturedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "pages": pages, "assets": assets}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    failed = [a["url"] for a in assets if not a.get("file")]
    print(f"Captured {len(pages)} pages and {len(assets) - len(failed)} assets in {output}")
    if failed:
        print("Not downloaded:\n" + "\n".join(failed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path, help="new, empty production-webflow folder")
    parser.add_argument("--cms-media", type=Path, help="media-manifest.json from the CMS export")
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        raise SystemExit("Choose an empty output folder.")
    media = []
    if args.cms_media:
        media = sorted({url for url in ABSOLUTE.findall(args.cms_media.read_text()) if is_asset(url)})
    capture(args.output, media)
