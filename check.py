"""Check a built site without accessing external services.

    python3 check.py [docs]                 # GitHub Pages preview (default)
    python3 check.py site --production      # live site for www.premiercasino.tz
"""

import base64
import hashlib
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

CRM_HOST = re.compile(r"premier-hr-crm[\w-]*\.vercel\.app")
PRODUCTION_URL = "https://www.premiercasino.tz/"
# Production pages that stay out of search results (hidden Lucky page, error page).
NOINDEX_PAGES = {"lucky.html", "404.html"}
UNLISTED_PAGES = {"lucky.html", "career-role.html", "404.html"}
WEBFLOW_FILES = re.compile(r"https?://(?:cdn\.prod\.website-files\.com|s3\.amazonaws\.com/webflow-prod-assets|[\w-]+\.webflow\.io)/")


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.references = []
        self.violations = []
        self.noindex = False
        self.canonical = None
        self.hreflang = set()
        self.forms = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "form":
            self.forms.append(attrs.get("class") or attrs.get("id") or "")
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href")
        if tag == "link" and attrs.get("rel") == "alternate" and attrs.get("hreflang"):
            self.hreflang.add(attrs["hreflang"])
        if tag == "meta" and attrs.get("name") == "robots":
            self.noindex |= "noindex" in attrs.get("content", "")
        for name in ("src", "href", "poster"):
            if attrs.get(name):
                secured = (tag, name) in {("script", "src"), ("link", "href")}
                integrity = attrs.get("integrity") if secured else None
                self.references.append((attrs[name], integrity))
        if attrs.get("srcset"):
            self.references.extend(
                (entry.strip().split()[0], None)
                for entry in attrs["srcset"].split(",")
                if entry.strip()
            )


def resolve_route(root, path):
    """Production file for a root-absolute, extensionless address (Vercel cleanUrls)."""
    local = (root / unquote(path).lstrip("/")).resolve()
    if local.is_file():
        return local
    if local.with_suffix(".html").is_file() and not path.endswith("/"):
        return local.with_suffix(".html")
    return local / "index.html"


def check(root, production=False):
    errors = []

    def verify(file, url, integrity=None):
        parsed = urlsplit(url)
        if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith("//"):
            return
        if parsed.path.startswith("/"):
            if not production:
                return
            if parsed.path.endswith(".html") and not parsed.path.startswith("/assets/"):
                errors.append(f"{file.name}: page link with .html: {url}")
            local = resolve_route(root, parsed.path)
        else:
            if production and file.suffix == ".html":
                errors.append(f"{file.name}: relative link breaks on extensionless addresses: {url}")
                return
            local = (file.parent / unquote(parsed.path)).resolve()
        if not local.is_relative_to(root):
            errors.append(f"{file.name}: link leaves output: {url}")
            return
        if local.is_dir():
            local /= "index.html"
        if not local.is_file():
            errors.append(f"{file.name}: missing {url}")
        elif integrity:
            algorithm, expected = integrity.split("-", 1)
            actual = base64.b64encode(hashlib.new(algorithm, local.read_bytes()).digest()).decode()
            if actual != expected:
                errors.append(f"{file.name}: integrity mismatch: {url}")

    pages = sorted(root.glob("*.html")) + sorted(root.glob("*/*.html"))
    for file in pages:
        text = file.read_text()
        page = Page()
        page.feed(text)
        errors.extend(f"{file.name}: {message}" for message in page.violations)
        name = file.name
        if production:
            errors.extend(f"{name}: unexpected form {form!r}" for form in page.forms if form != "form-block pc-contact")
            if page.noindex != (name in NOINDEX_PAGES):
                errors.append(f"{name}: {'noindex missing' if name in NOINDEX_PAGES else 'page asks not to be indexed'}")
            if name not in UNLISTED_PAGES and not (page.canonical or "").startswith(PRODUCTION_URL):
                errors.append(f"{name}: canonical link missing or not on {PRODUCTION_URL}")
            if name != "404.html" and not {"en", "zh-Hans", "x-default"} <= page.hreflang:
                errors.append(f"{name}: hreflang links missing")
            if re.search(r"<title>[^<]*preview", text, re.I):
                errors.append(f"{name}: preview title")
        else:
            if page.forms:
                errors.append(f"{name}: A live form appears in the preview")
            if not page.noindex:
                errors.append(f"{name}: noindex missing")
            if CRM_HOST.search(text) or any(h in text for h in ("challenges.cloudflare.com/turnstile", "casinosystem.app")):
                errors.append(f"{name}: live CRM, CAPTCHA or third-party service detected")
        if WEBFLOW_FILES.search(text):
            errors.append(f"{file.name}: file still loaded from the Webflow CDN")
        if "pc-preview" in text:
            errors.append(f"{file.name}: preview banner present")
        for url, integrity in page.references:
            verify(file, url, integrity)
        for url in set(re.findall(r'[\'"](\.{0,2}/assets/[^\'"<>\s]+)[\'"]', text)):
            verify(file, url)

    for file in sorted((root / "assets").glob("*.css")) + sorted((root / "assets").glob("*.js")):
        if WEBFLOW_FILES.search(file.read_text(errors="replace")) and file.suffix == ".css":
            errors.append(f"{file.name}: file still loaded from the Webflow CDN")
    for file in sorted((root / "assets").glob("*.css")):
        for url in re.findall(r'url\(\s*[\'"]?(\./[^\'"\)\s]+)', file.read_text()):
            verify(file, url)

    if production:
        for required in ("index.html", "404.html", "robots.txt", "sitemap.xml"):
            if not (root / required).is_file():
                errors.append(f"Missing {required}")
        if (root / "robots.txt").is_file() and f"Sitemap: {PRODUCTION_URL}sitemap.xml" not in (root / "robots.txt").read_text():
            errors.append("robots.txt does not name the sitemap")
        if (root / "sitemap.xml").is_file():
            for loc in re.findall(r"<loc>([^<]+)</loc>", (root / "sitemap.xml").read_text()):
                if not loc.startswith(PRODUCTION_URL) or not resolve_route(root, "/" + loc.removeprefix(PRODUCTION_URL)).is_file():
                    errors.append(f"sitemap.xml: no page for {loc}")
    elif not (root / ".nojekyll").is_file() or not (root / "index.html").is_file():
        errors.append("Missing GitHub Pages entry point")
    if errors:
        raise SystemExit("\n".join(sorted(set(errors))))
    print(f"Checked {len(pages)} pages and {len(list((root / 'assets').iterdir()))} local assets.")


if __name__ == "__main__":
    arguments = [a for a in sys.argv[1:] if a != "--production"]
    root = Path(arguments[0]) if arguments else Path(__file__).parent / "docs"
    check(root.resolve(), production="--production" in sys.argv)
