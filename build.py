"""Build the public, read-only preview from a Premier Casino Webflow snapshot."""

import argparse
import base64
import hashlib
import html
import json
import re
import shutil
from pathlib import Path

import production
from i18n import CJK_FONTS, LANGUAGES, Translator, language_switch
from urllib.parse import urlsplit


PAGES = {
    "/": "index.html",
    "/arusha": "arusha.html",
    "/dodoma": "dodoma.html",
    "/mbeya": "mbeya.html",
    "/mwanza": "mwanza.html",
    "/careers": "careers.html",
    "/career-role": "career-role.html",
    "/lucky": "lucky.html",
}
SITE_HOSTS = {"premiercasino.tz", "www.premiercasino.tz", "premier-casino-b5c288c3794.webflow.io"}
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
FORMS = re.compile(r"<form\b([^>]*)>(.*?)</form\s*>", re.I | re.S)
LINK = re.compile(r'\bhref=(["\'])([^"\']*)\1', re.I)
LINK_TAG = re.compile(r"<link\b[^>]*>", re.I)
CRM_HOST = re.compile(r"premier-hr-crm[\w-]*\.vercel\.app")
# Premier Casino was founded in 2015; the Webflow header and footer say 2025. In the header's
# wordmark the "2" of "25" gives way to the "1" of the official logo ("Premier Casino - Logo
# Usage (2015).pdf", page 1), scaled so that the "5" of the logo lies exactly on the "5" here.
YEARS = (
    ('d="M156.134 47.5251C157.242 46.6037 159.075 44.9843 159.075 43.4114C159.075 42.5552 158.731 42.1178 157.958 42.1178C157.437 42.1178 156.944 42.397 156.516 42.8158L156.311 42.034C156.73 41.8293 157.474 41.6338 158.126 41.6338C159.205 41.6338 160.183 42.0712 160.192 43.3556C160.211 45.2263 158.321 46.3431 157.139 47.339H160.192L160.015 48.1952H156.134V47.5251ZM162.375 48.2417',
     'd="M158.732 48.196C158.834 46.427 158.89 44.779 158.825 43.039H157.773V42.723C158.629 42.621 159.262 42.146 159.625 41.587H159.896C159.802 43.774 159.802 46.046 159.877 48.196ZM162.375 48.2417'),
    ("©2025 Premier Casino. All rights reserved.", "©2015 Premier Casino. All rights reserved."),
)
OG_IMAGE = re.compile(r'(<meta content=")([^"]*)(" (?:property="og:image"|name="twitter:image")/?>)')
OVERRIDES = Path(__file__).parent / "overrides"
NOINDEX = '<meta name="robots" content="noindex, nofollow">\n'
# Fixes for both modes. Webflow stacks the five documents in a column below 480 px, so the
# strip could not be swiped; it stays one scrollable row, and touch gestures on it go to the
# browser (not to Lenis).
STYLE = """<style>
.cert-gallery[open]{max-width:none}
@media(max-width:767px){.section-sert .sert_block{flex-direction:row!important;touch-action:pan-x pan-y}}
</style>
"""

BOOTSTRAP = r"""
(() => {
  const { roles, unavailable, suffix } = JSON.parse(document.getElementById('preview-roles').textContent);
  const slug = new URLSearchParams(location.search).get('role') || 'dealer';
  const role = Object.hasOwn(roles, slug) ? roles[slug] : null;
  const content = document.querySelector('.role-preview-primary');
  if (!content || slug === 'dealer') return;
  if (!role) {
    const title = document.createElement('h1');
    title.className = 'role-preview-title';
    title.textContent = unavailable;
    content.replaceChildren(title);
    return;
  }
  for (const [field, value] of Object.entries(role)) {
    const element = content.querySelector('[data-role-' + field + ']');
    if (element) element.textContent = value;
  }
  content.querySelectorAll('.role-preview-h2, .role-preview-list').forEach(element => element.remove());
  document.title = role.title + suffix;
})();
"""

# The certificate strip on the home page scrolls sideways. Lenis (smooth page scrolling)
# swallows every wheel event with any vertical movement, so trackpad swipes over the strip
# stutter; sideways and Shift+wheel gestures go to the strip instead. Scroll snapping also
# pulls the strip back while the progress slider is dragged, so it is off during the drag.
CERT_SCROLL = r"""<script>
(() => {
  const list = document.querySelector('.section-sert .sert_block');
  if (!list) return;
  list.addEventListener('wheel', event => {
    if (event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) event.stopPropagation();
  }, { passive: true });
  const dragging = on => { list.style.scrollSnapType = on ? 'none' : ''; };
  document.addEventListener('input', event => {
    if (event.target.matches('.cert-scroll-controls__range')) dragging(true);
  }, true);
  document.addEventListener('change', event => {
    if (event.target.matches('.cert-scroll-controls__range')) dragging(false);
  }, true);
})();
</script>"""


def link_for_preview(match, clean=False):
    quote, raw = match.groups()
    value = urlsplit(html.unescape(raw))
    if value.netloc and value.hostname not in SITE_HOSTS:
        return match[0]
    if value.scheme and value.scheme not in {"http", "https"}:
        return match[0]
    if not value.path.startswith("/") or value.path not in PAGES:
        return match[0]
    if clean:
        target = value.path
    elif value.path == "/":
        target = "./"
    else:
        target = "./" + PAGES[value.path]
    if value.query:
        target += "?" + value.query
    if value.fragment:
        target += "#" + value.fragment
    return f"href={quote}{html.escape(target, quote=True)}{quote}"


def freeze_form(match):
    attributes, _ = match.groups()
    if 'role-application' in attributes:
        return (
            '<div id="role-application"><h2>Applications</h2>'
            '<p>This is a preview. Visit the official careers page for current vacancies and applications.</p>'
            '<p><a href="https://www.premiercasino.tz/careers">Official careers page ↗</a></p></div>'
        )
    return (
        '<div class="form-block"><p>This preview does not send messages.</p>'
        '<p><a href="https://www.premiercasino.tz/">Visit the official website ↗</a></p></div>'
    )


def remove_live_script(match):
    attributes, code = match.groups()
    if any(marker in code for marker in ("const CRM =", "[custom-submit]")):
        return ""
    if "attributes-cmsload" in attributes:
        return ""
    return match[0]


def archived_roles(careers):
    roles = {}
    card = r'<a href="/career-role\?role=([a-z-]+)"[^>]*>(.*?)</a>'
    for match in re.finditer(card, careers, re.S):
        slug, markup = match.groups()
        title = re.search(r'class="careers-role-title">([^<]+)', markup)[1]
        city = re.search(r'class="careers-role-city">([^<]+)', markup)[1]
        team = re.search(r'class="careers-role-type">([^<]+)', markup)[1]
        summary = re.search(r"<p>([^<]+)</p>", markup)[1]
        roles[slug] = {k: html.unescape(v) for k, v in {
            "title": title, "city": city, "team": team,
            "category": team, "summary": summary,
        }.items()}
    return roles


class AssetLocalizer:
    def __init__(self, snapshot, output):
        self.snapshot = snapshot
        self.output = output
        manifest = json.loads((snapshot / "manifest.json").read_text())
        self.assets = {a["url"]: a["file"] for a in manifest["assets"] if a.get("file")}
        self.replacements = {
            form: file
            for url, file in self.assets.items()
            for form in (url, html.escape(url, quote=False))
        }
        self.pattern = re.compile("|".join(map(re.escape, sorted(self.replacements, key=len, reverse=True))))
        self.copied = set()

    def replace(self, content, *, relative_to_assets=False):
        def local(match):
            file = self.replacements[match[0]]
            self.copy(file)
            if relative_to_assets:
                return "./" + Path(file).name
            return "./" + file

        return self.pattern.sub(local, content)

    def copy(self, file):
        if file in self.copied:
            return
        self.copied.add(file)
        source = self.snapshot / file
        target = self.output / file
        if source.suffix == ".css":
            target.write_text(self.replace(source.read_text(), relative_to_assets=True))
        else:
            shutil.copyfile(source, target)

    def fix_stylesheet_integrity(self, match):
        tag = match[0]
        if "cdn.prod.website-files.com" in tag and re.search(r'rel="(?:preconnect|dns-prefetch)"', tag):
            return ""
        asset = re.search(r'href="\./(assets/[^"]+\.css)"', tag)
        integrity = re.search(r'integrity="(sha(?:256|384|512))-[^"]+"', tag)
        if not asset or not integrity:
            return tag
        algorithm = integrity[1]
        digest = hashlib.new(algorithm, (self.output / asset[1]).read_bytes()).digest()
        replacement = f'integrity="{algorithm}-{base64.b64encode(digest).decode()}"'
        return tag.replace(integrity[0], replacement)


def preview_page(route, text, localize, roles, site_url, live=None):
    """Prepare one English page. `live` holds the production settings; None builds the preview."""
    if live:
        text = SCRIPT.sub(lambda m: m[0] if production.keep_script(*m.groups()) else "", text)
        text = SCRIPT.sub(lambda m: production.careers_module(m[0], live["crm"], live["hosts"])
                          if "const CRM =" in m[2] else m[0], text)
        text = LINK.sub(lambda m: link_for_preview(m, clean=True), text)
        text = production.contact_dialog(text)
        text = production.privacy_link(text)
        text = production.neutral_careers(text)
        text = text.replace("</head>", STYLE + production.live_style(localize.assets.values()) + "</head>", 1)
    else:
        text = SCRIPT.sub(remove_live_script, text)
        text = LINK.sub(link_for_preview, text)
        text = FORMS.sub(freeze_form, text)
        text = text.replace("</head>", NOINDEX + STYLE + "</head>", 1)
    text = localize.replace(text)
    text = LINK_TAG.sub(localize.fix_stylesheet_integrity, text)
    # Lenis leaves touch gestures on the document strip to the browser.
    text = text.replace('tabindex="0" data-w-id="5ccc4a4b-213b-e353-5fab-e8de6497bc7a"',
                        'tabindex="0" data-lenis-prevent-touch="" data-w-id="5ccc4a4b-213b-e353-5fab-e8de6497bc7a"')

    def social_image(match):
        prefix, value, suffix = match.groups()
        if value.endswith("_baner.jpg"):
            value = "./assets/og-image-2015.jpg"
        return prefix + site_url + value.removeprefix("./") + suffix

    text = OG_IMAGE.sub(social_image, text)
    text = founding_year(route, text)
    # The Webflow map embeds were copied with Russian labels (pb "!1sru!2sua"); show English.
    # Translator.page switches them to the page language.
    text = text.replace("!1sru!2sua", "!1sen!2stz").replace("&iwloc=&output=embed", "&iwloc=&hl=en&output=embed")
    if route == "/":
        year = '<div class="home-heading-number">25<br/></div>'
        if text.count(year) != 1:
            raise ValueError("Hero logo year not found on the home page")
        text = text.replace(year, '<div class="home-heading-number">15<br/></div>')
        if "cert-scroll-controls" not in text:
            raise ValueError("Certificate scroller not found on the home page")
        text = text.replace("</body>", CERT_SCROLL + "</body>", 1)
    if route == "/careers" and not live:
        text = text.replace(
            'Explore opportunities across our four locations. Different backgrounds. Shared ambition.',
            'Example roles from the archived website. See the official careers page for current openings.',
        )
    if route == "/career-role" and not live:
        text = text.replace("</body>", (
            '<script type="application/json" id="preview-roles">ROLES_JSON</script>'
            f'<script>{BOOTSTRAP}</script></body>'
        ), 1)
    if route == "/lucky" and not live:
        text = re.sub(
            r'<iframe\b[^>]*\bsrc="https://casinosystem\.app/lucky"[^>]*>.*?</iframe>',
            '<main style="padding:5rem 1rem;text-align:center"><h1>Lucky Page</h1>'
            '<p>The interactive service is available on the official website.</p>'
            '<a href="https://www.premiercasino.tz/lucky">Visit the official page ↗</a></main>',
            text, flags=re.I | re.S,
        )
    if route == "/dodoma":
        text = text.replace(
            "Discover unmatched excitement at Mwanza Casino, located on the 2nd floor of Rock City Mall.",
            "Discover Premier Casino Dodoma, located at New Dodoma Hotel.",
        )
    if not live and (FORMS.search(text) or CRM_HOST.search(text)):
        raise ValueError(f"Live form or CRM integration in {PAGES[route]}")
    return text


def home_rotation(text):
    """Replace only the first hero, after EN/ZH translation and URL rewriting."""
    photo = re.compile(r'(<section class="section-home"><div class="bg-block">)'
                       r'<img [^>]*class="loc_hero-bg is-bot"[^>]*>')
    script = (OVERRIDES / "home.js").read_text().strip()
    style = (OVERRIDES / "home.css").read_text().strip()
    frames = ('<div class="pc-frames" aria-hidden="true"></div>'
              f'<script>{script}</script>'
              '<noscript><img src="/assets/premier-home-black-v1-1600.webp" '
              'alt="" class="loc_hero-bg is-bot" style="position:relative"></noscript>')
    text, count = photo.subn(lambda m: m[1] + frames, text)
    if count != 1:
        raise ValueError("Expected one homepage hero")
    return text.replace("</head>", f"<style>{style}</style></head>", 1)


def careers_portrait(text):
    """Use the same team portrait on the Careers page and in link previews."""
    photo = re.compile(r'(<img src=")(\.{0,2}/assets/)[^"]+_careers-team-hero[^"]*\.webp"(?=[^>]*class="careers-hero-photo")')
    share = re.compile(r'(<meta content="[^"]*/assets/)[^"]+_careers-team-hero\.png(?=" property="og:image")')
    text, images = photo.subn(
        r'\g<1>\g<2>careers-team-v5-3840.webp" '
        r'srcset="\g<2>careers-team-v5-1920.webp 1920w, \g<2>careers-team-v5-3840.webp 3840w" '
        r'sizes="(max-width: 767px) 150vw, (orientation: portrait) 128vw, 100vw"', text)
    text, previews = share.subn(r'\g<1>careers-team-v5-share.jpg', text)
    if images != 1 or previews != 1:
        raise ValueError("Expected one Careers portrait and one social preview")
    # Keep both faces in frame on phones and increase contrast behind the heading.
    style = (OVERRIDES / "careers.css").read_text().strip()
    return text.replace("</head>", f"<style>{style}</style></head>", 1)


def founding_year(route, text):
    """The year in the header and the footer. The Lucky page has neither."""
    for wrong, right in YEARS:
        if text.count(wrong) != (route != "/lucky"):
            raise ValueError(f"Year 2025 not found once on {route}: {wrong[:40]}…")
        text = text.replace(wrong, right)
    return text


def roles_payload(roles, translate):
    payload = {
        "roles": {slug: {k: translate(v) for k, v in role.items()} for slug, role in roles.items()},
        "unavailable": translate("Role unavailable in this preview"),
        "suffix": translate(" | Premier Casino preview"),
    }
    return json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")


def not_found_page(base_path, lang, translate):
    prefix = base_path if lang == "en" else base_path + LANGUAGES[lang]["dir"] + "/"
    return (
        f'<!doctype html><html lang="{LANGUAGES[lang]["html"]}"><meta charset="utf-8"><meta name="robots" content="noindex">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{translate("Page not found | Premier Casino preview")}</title><body style="background:#111;color:#e8c688;'
        f'font:18px system-ui;padding:4rem 1rem;text-align:center"><h1>{translate("Page not found")}</h1>'
        f'<p><a id="preview-home" style="color:inherit" href="/">{translate("Back to the preview")}</a></p>'
        f'<script>const root={json.dumps(prefix)};if(location.pathname.startsWith({json.dumps(base_path)}))'
        'document.getElementById("preview-home").href=root;</script></body></html>\n'
    )


def tighten_cjk_punctuation(text):
    """Drop whitespace before full-width punctuation, even across inline tags (Chinese never spaces it)."""
    parts = re.split(r"(<script\b.*?</script>|<style\b.*?</style>)", text, flags=re.S)
    return "".join(part if i % 2 else re.sub(r"\s+((?:<[^>]+>)*)(?=[，。、；：！？])", r"\1", part)
                   for i, part in enumerate(parts))


def build(snapshot, output, base_path, site_url, live=None):
    if not (snapshot / "manifest.json").is_file():
        raise ValueError("Point the builder at the production-webflow folder from the migration archive.")
    if not re.fullmatch(r"/(?:[a-zA-Z0-9_-]+/)*", base_path):
        raise ValueError("The base path must start and end with a slash.")
    if not site_url.endswith("/"):
        raise ValueError("The site URL must end with a slash.")
    output.mkdir(exist_ok=True, parents=True)
    (output / "assets").mkdir(exist_ok=True)
    shutil.copyfile(OVERRIDES / "og-image-2015.jpg", output / "assets" / "og-image-2015.jpg")
    if live:
        for asset in (OVERRIDES / "home").glob("premier-home-*.webp"):
            shutil.copyfile(asset, output / "assets" / asset.name)
    for asset in (OVERRIDES / "careers").glob("careers-team-v5-*"):
        shutil.copyfile(asset, output / "assets" / asset.name)
    for font in CJK_FONTS:
        shutil.copyfile(OVERRIDES / "fonts" / font, output / "assets" / font)
    covered = set((OVERRIDES / "fonts" / "characters.txt").read_text().strip())
    localize = AssetLocalizer(snapshot, output)
    roles = archived_roles((snapshot / "pages" / "careers.html").read_text())
    source = {route: (snapshot / "pages" / filename).read_text() for route, filename in PAGES.items()}
    pages = PAGES
    if live:
        pages = PAGES | production.PAGES
        source["/mbeya"] = production.add_event_lists(source["/mbeya"], source["/arusha"], "Mbeya", "Arusha")
        for city in production.CASINOS:
            source[city] = production.empty_jackpots(source[city])
        source["/privacy"] = production.privacy_page(source["/career-role"])
    english = {route: preview_page(route, text, localize, roles, site_url, live) for route, text in source.items()}
    if live:
        for old in (output / "assets").glob("pc-live.*.js"):
            old.unlink()
        shutil.copyfile(production.LIVE_SCRIPT, output / "assets" / production.live_asset_name())
        union = next(file for file in localize.copied if file.endswith("_Union.svg"))
    missing, uncovered = {}, set()
    for lang, settings in LANGUAGES.items():
        folder = output / settings["dir"] if settings["dir"] else output
        folder.mkdir(exist_ok=True)
        translator = Translator(lang)
        prefix = "/" + settings["dir"] if settings["dir"] else ""
        for route, filename in pages.items():
            text = english[route].replace("ROLES_JSON", roles_payload(roles, translator.text))
            if live:
                text = production.prefix_links(text, prefix)
                text = production.careers_for_language(text, prefix, translator.text) if prefix else text
                text = text.replace("</head>", production.head_links(route, site_url, prefix, live["stand"]) + "</head>", 1)
                text = text.replace("</body>", production.live_config(
                    route, settings["html"], live["crm"], "/" + union, translator.text) + "</body>", 1)
            text = language_switch(text, lang, filename, site_url, clean=bool(live))
            text = translator.page(text)
            if live:
                text = production.absolute_assets(text)
            if lang != "en":
                text = tighten_cjk_punctuation(text)
                shown = production.BODY_FONT_TEXT.sub("", text) if live else text
                visible = html.unescape(re.sub(r"<script\b.*?</script>|<style\b.*?</style>|<[^>]+>", "", shown, flags=re.S))
                uncovered.update(c for c in visible if ord(c) >= 0x2E80 and c not in covered)
            if route == "/careers":
                text = careers_portrait(text)
            if live and route == "/":
                text = home_rotation(text)
            (folder / filename).write_text(text)
        if not live:
            (folder / "404.html").write_text(not_found_page(base_path, lang, translator.text))
        elif lang != "en":
            (output / "404.html").write_text(production.not_found_page(translator.text))
        if translator.missing:
            missing[lang] = sorted(translator.missing)
    if live:
        lastmod = json.loads((snapshot / "manifest.json").read_text())["capturedAt"][:10]
        languages = {code: {**s, "prefix": "/" + s["dir"] if s["dir"] else ""} for code, s in LANGUAGES.items()}
        if live["stand"]:
            (output / "sitemap.xml").unlink(missing_ok=True)
        else:
            (output / "sitemap.xml").write_text(production.sitemap(pages, languages, site_url, lastmod))
        (output / "robots.txt").write_text(production.robots(site_url, live["stand"]))
    else:
        (output / ".nojekyll").touch()
    if uncovered:
        raise ValueError("Run fonts.py again; the Chinese fonts lack: " + "".join(sorted(uncovered)))
    if missing:
        raise ValueError("Untranslated strings:\n" + json.dumps(missing, ensure_ascii=False, indent=1))
    mode = "preview" if not live else "test stand" if live["stand"] else "production site"
    print(f"Built the {mode}: {len(pages)} pages in {len(LANGUAGES)} languages and {len(localize.copied)} local assets in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="production-webflow folder from the migration archive")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--production", action="store_true",
                      help="Build the live site for www.premiercasino.tz (default output: site/)")
    mode.add_argument("--test-stand", action="store_true",
                      help="Build the live site for a test address: development CRM, noindex, only the hostnames "
                           "given with --careers-host (default output: stand/)")
    parser.add_argument("--output", type=Path, help="Output folder (default: docs/, site/ or stand/ by mode)")
    parser.add_argument("--base-path", default="/premier-casino-preview/", help="Preview: mount point used by the 404 page")
    parser.add_argument("--site-url", help="Public address of the output folder, used for social preview images, "
                        "hreflang, canonical links and the sitemap")
    parser.add_argument("--crm-url", help=f"HR CRM address (default: {production.CRM_URL}, "
                        f"with --test-stand {production.STAND_CRM_URL})")
    parser.add_argument("--careers-host", action="append", default=[],
                        help="Extra hostname where the careers module may call the CRM (repeatable)")
    args = parser.parse_args()
    here = Path(__file__).parent
    if args.production or args.test_stand:
        stand = args.test_stand
        if stand and not args.careers_host:
            parser.error("--test-stand needs the hostname of the stand: --careers-host NAME")
        live = {
            "crm": (args.crm_url or (production.STAND_CRM_URL if stand else production.CRM_URL)).rstrip("/"),
            "hosts": (() if stand else production.CAREERS_HOSTS) + tuple(args.careers_host),
            "stand": stand,
        }
        site_url = args.site_url or (f"https://{args.careers_host[0]}/" if stand else production.PRODUCTION_URL)
        build(args.snapshot, args.output or here / ("stand" if stand else "site"), "/", site_url, live)
    else:
        build(args.snapshot, args.output or here / "docs", args.base_path,
              args.site_url or "https://solutionshoba.github.io/premier-casino-preview/")
