"""Check a built site without accessing external services.

    python3 check.py [docs]                 # GitHub Pages preview (default)
    python3 check.py site --production      # live site for www.premiercasino.tz
    python3 check.py stand --test-stand     # live site for a test address (development CRM)

The expectations for the live site are written out here on purpose, not imported from the
builder, so that a mistake there does not pass unnoticed. test_check.py breaks a good build
in every way listed here and makes sure that the check fails.
"""

import base64
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ElementTree
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

CRM_HOST = re.compile(r"premier-hr-crm[\w-]*\.vercel\.app")
PRODUCTION_URL = "https://www.premiercasino.tz"
CRM_URLS = {"production": "https://premier-hr-crm.vercel.app", "stand": "https://premier-hr-crm-dev.vercel.app"}
PRODUCTION_HOSTS = ["www.premiercasino.tz", "premiercasino.tz", "staging.premiercasino.tz"]
ROUTES = ("/", "/arusha", "/dodoma", "/mbeya", "/mwanza", "/careers", "/career-role", "/lucky", "/privacy")
LANGUAGES = {"en": "", "zh-Hans": "/zh"}
UNLISTED = {"/career-role", "/lucky"}  # no canonical link, not in the sitemap
HIDDEN = {"/lucky"}  # asks search engines not to index it
CASINOS = {"/arusha": "阿鲁沙", "/dodoma": "多多马", "/mbeya": "姆贝亚", "/mwanza": "姆万扎"}
WORDMARK = "3570266ca1e4397ecb5851a2782ff2808577c747e7ffef7e866ca5b0becfa174"  # SHA-256 of the header logo "20 CASINO 15"
SOCIAL_IMAGE = "31cd8debc686e0b304e1bb3e10be6b25a273b979b1f947ae9a8d1e69ae022b13"  # SHA-256 of og-image-2015.jpg
COPYRIGHT = {"en": "©2015 Premier Casino. All rights reserved.", "zh-Hans": "©2015 Premier Casino。保留所有权利。"}
EVENT_HEADINGS = {  # of the "Events <city>" and "Soon in …" blocks
    "en": lambda route: [f"Events {route[1:].capitalize()}", f"Soon in {route[1:].capitalize()}"],
    "zh-Hans": lambda route: [f"{CASINOS[route]}活动", f"{CASINOS[route]}即将呈现"],
}
HIDDEN_EVENTS = {"/mbeya"}  # Webflow has no blocks here: hidden, without "No items found.", until filled
NOTICE_DATE = "2026-12-24"
NOTICE_TEXT = {  # SHA-256 of the approved text
    "en": "2cf05379477875b7aecaf36d007bb521853ea660f577f8ba5517ad28b349f0aa",
    "zh-Hans": "48811d91039a9422ab2713aaef56ae60079ce98f2de9e7c0f9b2587dbf6ee612",
}
SITEMAP = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
XHTML = "{http://www.w3.org/1999/xhtml}"
# What overrides/pc-live.js needs on a page; test_check.py compares these with the script.
CONTACT_DIALOG = {  # class: (element, class of the element around it)
    "pc-dialog": ("dialog", ""), "pop_bg": ("div", "pc-dialog"), "pop_block": ("div", "pc-dialog"),
    "pc-close": ("button", "pop_block"), "pc-close-link": ("a", "pop_block"), "pc-form": ("div", "pop_block"),
    "w-form-done": ("div", "pc-form"), "pc-again": ("button", "pc-form"), "pc-contact": ("form", "pc-form"),
    "pc-fields": ("fieldset", "pc-contact"), "pc-privacy": ("a", "pc-contact"), "pc-status": ("p", "pc-contact"),
    "pc-retry": ("button", "pc-contact"), "pc-captcha": ("div", "pc-contact"),
    "pc-message": ("div", "pc-fields"), "pc-hp": ("div", "pc-fields"),
}
CONTACT_FIELDS = {  # name: (element, longest text, class of the element around it)
    "name": ("input", "120", "pc-fields"), "email": ("input", "254", "pc-fields"),
    "message": ("textarea", "5000", "pc-message"), "website": ("input", None, "pc-hp"),
}
LIVE_TEXTS = {"loading", "unavailable", "validation", "captcha", "captchaRejected", "sending", "failed", "uncertain",
              "conflict", "rateLimited", "allLocations", "disclaimer", "casinos"}
EVENT_WRAPPERS = ("me_list-wrapper", "events_list-wrapper")
# Texts of the preview and of the archived vacancies; people must not meet them on the live site.
NOT_LIVE = re.compile(r"\bpreview\b|\barchived?\b|预览|存档|official careers page|示例职位", re.I)
WEBFLOW_FILES = re.compile(r"https?://(?:cdn\.prod\.website-files\.com|s3\.amazonaws\.com/webflow-prod-assets|[\w-]+\.webflow\.io)/")


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.references = []
        self.noindex = False
        self.lang = None
        self.canonical = []
        self.hreflang = []
        self.forms = []
        self.elements = []  # (tag, attributes) of everything the live checks look at
        self.shown = []  # texts for people: page text, titles, labels, descriptions
        self._silent = 0
        self._open = []  # classes of the open elements; reliable for our own markup

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        attrs[":parent"] = self._open[-1] if self._open else ""
        if tag not in ("input", "img", "br", "meta", "link"):
            self._open.append(attrs.get("class") or "")
        if tag in ("script", "style"):
            self._silent += 1
        if tag == "html":
            self.lang = attrs.get("lang")
        if tag == "form":
            self.forms.append(attrs)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical.append(attrs.get("href"))
        if tag == "link" and attrs.get("rel") == "alternate" and attrs.get("hreflang"):
            self.hreflang.append((attrs["hreflang"], attrs.get("href")))
        if tag == "meta":
            if attrs.get("name") == "robots":
                self.noindex |= "noindex" in attrs.get("content", "")
            elif attrs.get("name") != "viewport":
                self.shown.append(attrs.get("content") or "")
        self.elements.append((tag, attrs))
        self.shown.extend(attrs[name] for name in ("alt", "title", "aria-label", "placeholder") if attrs.get(name))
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

    def handle_endtag(self, tag):
        if self._open:
            self._open.pop()
        if tag in ("script", "style"):
            self._silent -= 1

    def handle_data(self, data):
        if not self._silent and data.strip():
            self.shown.append(data)

    def with_class(self, name):
        return [attrs for _, attrs in self.elements if name in (attrs.get("class") or "").split()]


def address(route, prefix):
    return (prefix or "/") if route == "/" else prefix + route


def page_file(route, prefix):
    return (prefix + ("/index" if route == "/" else route) + ".html").lstrip("/")


def alternates(route, site):
    links = {(lang, site + address(route, prefix)) for lang, prefix in LANGUAGES.items()}
    return links | {("x-default", site + address(route, ""))}


def check_founding_year(name, text, page):
    """Premier Casino was founded in 2015. Webflow says 2025 in the header (drawn), the hero, the footer and the social image."""
    logos = [hashlib.sha256(logo.encode()).hexdigest() for logo in re.findall(r'<div class="logo w-embed">(.*?)</div>', text, re.S)]
    if logos != [WORDMARK] * len(page.with_class("navbar")):
        yield "header logo is not the one with 2015"
    lines = re.findall(r'<div class="footer_legal"><div[^>]*>([^<]*)</div>', text)
    if lines != [COPYRIGHT.get(page.lang)] * text.count("<footer"):
        yield f"copyright line is {lines}"
    hero = re.findall(r'class="[^"]*\bhome-heading-number\b[^"]*"[^>]*>([^<]*)', text)
    if hero != (["20", "15"] if name in ("index.html", "zh/index.html") else []):
        yield f"year in the hero is {hero}"
    if any(re.search(r"©\s*2025", shown) for shown in page.shown) or "M156.134 47.5251" in text or "_baner.jpg" in text:
        yield "the year 2025 is back"


def check_social_image(root):
    image = root / "assets" / "og-image-2015.jpg"
    if not image.is_file() or hashlib.sha256(image.read_bytes()).hexdigest() != SOCIAL_IMAGE:
        yield "assets: og-image-2015.jpg is missing or changed"
    if list((root / "assets").glob("*_baner.jpg")):
        yield "assets: the old social image with 2025 is published"


def check_live_page(root, route, lang, text, page, mode, site):
    """What visitors and search engines need on one page of the live site."""
    crm, prefix = CRM_URLS[mode], LANGUAGES[lang]
    if page.lang != lang:
        yield f"page language is {page.lang!r}"
    hidden = mode == "stand" or route in HIDDEN
    if page.noindex != hidden:
        yield "noindex missing" if hidden else "page asks not to be indexed"
    canonical = [] if mode == "stand" or route in UNLISTED else [site + address(route, prefix)]
    if page.canonical != canonical:
        yield f"canonical link is {page.canonical}, expected {canonical}"
    if len(page.hreflang) != 3 or set(page.hreflang) != alternates(route, site):
        yield f"hreflang links are {sorted(page.hreflang)}"
    for shown in page.shown:
        if found := NOT_LIVE.search(shown):
            yield f"preview or archive text {found[0]!r} in {' '.join(shown.split())[:60]!r}"
    if "preview-roles" in text or "pc-preview" in text:
        yield "preview script or banner present"
    if others := {host for host in CRM_HOST.findall(text) if "https://" + host != crm}:
        yield f"wrong CRM: {sorted(others)}"
    if re.search(r"\blocalhost\b|\b127\.0\.0\.1\b", text):
        yield "local address present"

    # contact link, dialog, form and the script behind them
    expected = 0 if route == "/lucky" else 1
    dialogs = [attrs for tag, attrs in page.elements if tag == "dialog" and attrs.get("id") == "_contact"]
    links = [attrs for tag, attrs in page.elements if tag == "a" and attrs.get("href") == "#_contact"
             and "pc-contact-link" in (attrs.get("class") or "").split()]
    footers = page.with_class("footer_cta")
    if not len(links) == len(dialogs) == len(footers) == expected:
        yield f"{len(footers)} contact footers, {len(links)} contact links and {len(dialogs)} dialogs"
    if [form.get("class") for form in page.forms] != ["form-block pc-contact"] * expected:
        yield f"unexpected or missing form: {page.forms}"
    if any(form.get("method") != "post" for form in page.forms):
        yield "contact form can put a message into the address bar"
    if any("disabled" not in attrs or "hidden" not in attrs for attrs in page.with_class("pc-fields")):
        yield "contact fields are offered before the script runs"
    if expected:
        yield from check_contact_dialog(text)
    config = re.findall(r'<script type="application/json" id="pc-live">(.*?)</script>', text, re.S)
    try:
        [config] = map(json.loads, config)
    except ValueError:
        yield "live configuration missing or unreadable"
    else:
        wanted = {"api": crm + "/api/public/v1", "lang": lang, "casino": route[1:] if route in CASINOS else None}
        if {key: config.get(key) for key in wanted} != wanted:
            yield f"live configuration is wrong: {({key: config.get(key) for key in wanted})}"
        yield from check_live_texts(root, lang, config)
    scripts = re.findall(r'<script src="/assets/pc-live\.([0-9a-f]{12})\.js" defer></script>', text)
    file = root / "assets" / f"pc-live.{scripts[0]}.js" if scripts else None
    if len(scripts) != 1 or not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest()[:12] != scripts[0]:
        yield "live script missing or different from its name"
    yield from check_event_blocks(route, lang, text, page)
    yield from check_jackpots(route, text, page)
    notices = [attrs.get("href") for tag, attrs in page.elements if tag == "a"
               and attrs.get("class") == "footer_link" and "privacy" in attrs.get("href", "")]
    if notices != [address("/privacy", prefix)] * expected:
        yield f"privacy notice links in the footer: {notices}"
    if route == "/privacy":
        digest = notice_digest(text)
        if digest != NOTICE_TEXT[lang]:
            yield f"privacy notice is not the approved text (SHA-256 {digest})"

    # careers module, and no vacancies before it has asked the CRM
    if route in ("/careers", "/career-role"):
        if text.count(f'const CRM = "{crm}";') != 1:
            yield "careers module missing or on another CRM"
        hosts = re.search(r"const allowedHosts = new Set\((\[.*?\])\);", text)
        hosts = re.findall(r'"([^"]*)"', hosts[1]) if hosts else []
        if mode == "production" and hosts != PRODUCTION_HOSTS:
            yield f"careers module runs on {hosts}"
        if mode == "stand" and (not hosts or set(hosts) & set(PRODUCTION_HOSTS[:2])):
            yield f"test careers module runs on {hosts}"
        cards = page.with_class("careers-role-card")
        if any("hidden" not in card or card.get("href") for card in cards) or len(cards) != (route == "/careers"):
            yield "archived vacancy cards present"
        if page.with_class("role-preview-list") or page.with_class("role-preview-category"):
            yield "archived vacancy description present"
    elif "const CRM =" in text:
        yield "careers module on another page"


def check_contact_dialog(text):
    """The elements of the dialog, each once, of the right kind and in the right place."""
    dialog = Page()
    markup = re.search(r'<dialog id="_contact".*?</dialog>', text, re.S)
    dialog.feed(markup[0] if markup else "")
    for name, (element, parent) in CONTACT_DIALOG.items():
        found = [(tag, attrs[":parent"]) for tag, attrs in dialog.elements if name in (attrs.get("class") or "").split()]
        if len(found) != 1 or found[0][0] != element or parent not in ["", *found[0][1].split()]:
            yield f"contact dialog: .{name} is {found}, expected <{element}> in .{parent}"
    fields = [(attrs.get("name"), (tag, attrs.get("maxlength"), attrs[":parent"])) for tag, attrs in dialog.elements
              if tag in ("input", "textarea", "select")]
    if sorted(fields, key=str) != sorted(CONTACT_FIELDS.items(), key=str):
        yield f"contact fields are {fields}"
    for link in dialog.with_class("pc-privacy"):  # the script shows it with the address from the CRM
        if "hidden" not in link or link.get("href") or link.get("target") != "_blank" or "noopener" not in link.get("rel", ""):
            yield f"privacy notice link is wrong: {link}"
    if [attrs[":parent"] for tag, attrs in dialog.elements if tag == "button" and attrs.get("type") == "submit"] != ["pc-message"]:
        yield "contact form has no single submit button among its fields"


def check_live_texts(root, lang, config):
    texts = dict(config.get("t") or {})
    if set(texts) != LIVE_TEXTS:
        yield f"live texts differ: {sorted(set(texts) ^ LIVE_TEXTS)}"
    casinos = texts.pop("casinos", None) or {}
    if set(casinos) != {route[1:] for route in CASINOS}:
        yield f"casino names differ: {sorted(casinos)}"
    for key, value in {**texts, **casinos}.items():
        if not isinstance(value, str) or not value.strip():
            yield f"live text {key} is empty"
        elif lang == "zh-Hans" and not re.search(r"[\u4e00-\u9fff]", value):
            yield f"live text {key} is not translated"
    if "{time}" not in str(texts.get("rateLimited")):
        yield "live text rateLimited does not say when"
    if not resolve_route(root, str(config.get("unionIcon"))).is_file():
        yield "event icon missing"


def check_event_blocks(route, lang, text, page):
    lists = len(page.with_class("w-dyn-list"))
    if lists != (2 if route in CASINOS else 1 if route == "/" else 0):
        yield f"{lists} event lists"
    if route == "/" and not re.search(r'<section class="section-events">.*?class="events_list-wrapper w-dyn-list"', text, re.S):
        yield "event list wrapper missing"
    if route not in CASINOS:
        return
    sections = re.findall(r'<section( hidden)? class="(section-[\w-]+)[^"]*">(.*?)</section>', text, re.S)
    if [name for _, name, _ in sections][-4:] != ["section-media", "section-me", "section-events", "section-map"]:
        yield "event blocks missing or not between the media and the map"
        return
    blocks = sections[-3:-1]
    if any(f'class="{wrapper} w-dyn-list"' not in body for wrapper, (*_, body) in zip(EVENT_WRAPPERS, blocks)):
        yield "event list wrapper missing"
    headings = [re.search(r'class="label[^"]*"><div>([^<]*)', body) for *_, body in blocks]
    if [heading and heading[1] for heading in headings] != EVENT_HEADINGS[lang](route):
        yield "event headings are wrong"
    expected = (" hidden", 0) if route in HIDDEN_EVENTS else ("", 1)
    if any((hidden, body.count("w-dyn-empty")) != expected for hidden, _, body in blocks):
        yield "empty event blocks must be hidden here" if route in HIDDEN_EVENTS else "event blocks lost their empty state"


def check_jackpots(route, text, page):
    """Amounts come only from the CRM: the block is there, hidden and without rows."""
    if any("TZS" in shown for shown in page.shown):
        yield "jackpot amount in the page"
    headings = re.findall(r'<section hidden class="section-jackpot">(?:<div class="[^"]*">)*<h3>([^<]+)<span [^<]*</span></h3></div>'
                          r'<div class="jackpot_block"></div></div></section>', text)
    if not len(headings) == len(page.with_class("jackpot_block")) == (route in CASINOS):
        yield "jackpot block missing, visible or not empty"
    if any(bool(re.search(r"\d", heading)) != (route != "/mbeya") for heading in headings):
        yield "jackpot heading has no number for the script"


def notice_digest(text):
    notice = Page()
    notice.feed("".join(re.findall(r'<main class="pc-notice.*?</main>', text, re.S)))
    return hashlib.sha256(" ".join(" ".join(notice.shown).split()).encode()).hexdigest()


def check_live_files(root, mode, site):
    """The page inventory, sitemap.xml and robots.txt."""
    expected = {"404.html"} | {page_file(route, prefix) for route in ROUTES for prefix in LANGUAGES.values()}
    found = {str(file.relative_to(root)) for file in root.rglob("*.html")}
    yield from (f"{name}: page missing" for name in expected - found)
    yield from (f"{name}: unexpected page" for name in found - expected)
    if len(list((root / "assets").glob("pc-live.*.js"))) != 1:
        yield "assets: expected exactly one live script"
    robots, sitemap = root / "robots.txt", root / "sitemap.xml"
    lines = ["User-agent: *", "Allow: /"] + ([f"Sitemap: {site}/sitemap.xml"] if mode == "production" else [])
    if not robots.is_file() or [line.strip() for line in robots.read_text().splitlines() if line.strip()] != lines:
        yield f"robots.txt: expected {lines}"
    if mode == "stand":
        if sitemap.exists():
            yield "sitemap.xml: the test stand must not have one"
        return
    try:
        entries = ElementTree.parse(sitemap).getroot().findall(SITEMAP + "url")
    except (OSError, ElementTree.ParseError) as error:
        yield f"sitemap.xml: {error}"
        return
    wanted = {site + address(route, prefix): alternates(route, site)
              for route in ROUTES if route not in UNLISTED for prefix in LANGUAGES.values()}
    if sorted(entry.findtext(SITEMAP + "loc", "") for entry in entries) != sorted(wanted):
        yield "sitemap.xml: the list of addresses is wrong"
    for entry in entries:
        loc = entry.findtext(SITEMAP + "loc", "")
        links = {(link.get("hreflang"), link.get("href")) for link in entry.findall(XHTML + "link")}
        if loc in wanted and links != wanted[loc]:
            yield f"sitemap.xml: wrong language links for {loc}"
        if loc.endswith("/privacy") and entry.findtext(SITEMAP + "lastmod") != NOTICE_DATE:
            yield f"sitemap.xml: {loc} without the date of the notice"
        try:
            date.fromisoformat(entry.findtext(SITEMAP + "lastmod", ""))
        except ValueError:
            yield f"sitemap.xml: bad date for {loc}"


def resolve_route(root, path):
    """Production file for a root-absolute, extensionless address (Vercel cleanUrls)."""
    local = (root / unquote(path).lstrip("/")).resolve()
    if local.is_file():
        return local
    if local.with_suffix(".html").is_file() and not path.endswith("/"):
        return local.with_suffix(".html")
    return local / "index.html"


def find_errors(root, mode="preview"):
    """All problems of a build. Modes: preview, production, stand."""
    errors = []
    production = mode != "preview"
    routes = {page_file(route, prefix): (route, lang) for route in ROUTES for lang, prefix in LANGUAGES.items()}
    site = PRODUCTION_URL
    if mode == "stand":  # the stand names its own address; every page must agree on it
        home = re.search(r'hreflang="x-default" href="(https://[^"/]+)/"', (root / "index.html").read_text())
        site = home[1] if home else "https://unknown"
        if site == PRODUCTION_URL:
            errors.append("index.html: the test stand uses the production address")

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
        name = str(file.relative_to(root))
        errors.extend(f"{name}: {error}" for error in check_founding_year(name, text, page))
        if production:
            if name in routes:
                errors.extend(f"{name}: {error}" for error in check_live_page(root, *routes[name], text, page, mode, site))
            elif not page.noindex:
                errors.append(f"{name}: noindex missing")
        else:
            if page.forms:
                errors.append(f"{name}: A live form appears in the preview")
            if not page.noindex:
                errors.append(f"{name}: noindex missing")
            if CRM_HOST.search(text) or any(h in text for h in ("challenges.cloudflare.com/turnstile", "casinosystem.app")):
                errors.append(f"{name}: live CRM, CAPTCHA or third-party service detected")
        if WEBFLOW_FILES.search(text):
            errors.append(f"{file.name}: file still loaded from the Webflow CDN")
        if not production and "pc-preview" in text:
            errors.append(f"{file.name}: preview banner present")
        for url, integrity in page.references:
            verify(file, url, integrity)
        for url in set(re.findall(r'[\'"](\.{0,2}/assets/[^\'"<>\s]+)[\'"]', text)):
            verify(file, url)

    errors.extend(check_social_image(root))
    for file in sorted((root / "assets").glob("*.css")) + sorted((root / "assets").glob("*.js")):
        if WEBFLOW_FILES.search(file.read_text(errors="replace")) and file.suffix == ".css":
            errors.append(f"{file.name}: file still loaded from the Webflow CDN")
    for file in sorted((root / "assets").glob("*.css")):
        for url in re.findall(r'url\(\s*[\'"]?(\./[^\'"\)\s]+)', file.read_text()):
            verify(file, url)

    if production:
        errors.extend(check_live_files(root, mode, site))
    elif not (root / ".nojekyll").is_file() or not (root / "index.html").is_file():
        errors.append("Missing GitHub Pages entry point")
    return sorted(set(errors))


if __name__ == "__main__":
    flags = {"--production": "production", "--test-stand": "stand"}
    arguments = [a for a in sys.argv[1:] if a not in flags]
    mode = next((flags[a] for a in sys.argv[1:] if a in flags), "preview")
    root = (Path(arguments[0]) if arguments else Path(__file__).parent / "docs").resolve()
    if problems := find_errors(root, mode):
        raise SystemExit("\n".join(problems))
    print(f"Checked {len(list(root.rglob('*.html')))} pages and {len(list((root / 'assets').iterdir()))} local assets.")
