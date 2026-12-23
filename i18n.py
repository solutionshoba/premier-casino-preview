"""Language versions of the preview pages.

English is the source. Other languages are produced from the built English pages by
replacing visible text and accessibility/SEO attributes from i18n/<lang>.json. The
build fails when a page contains English text that has no translation and is not in
the language's "keep" list (brand names, numbers, provider names).
"""

import html
import json
import re
from pathlib import Path

LANGUAGES = {
    "en": {"dir": "", "html": "en", "label": "EN", "name": "English", "maps": "en"},
    "zh": {"dir": "zh", "html": "zh-Hans", "label": "中文", "name": "中文", "maps": "zh-CN"},
}
ROOT = Path(__file__).parent / "i18n"
SEGMENTS = re.compile(
    r"(<script\b.*?</script\s*>|<style\b.*?</style\s*>|<svg\b.*?</svg\s*>|<!--.*?-->|<[^>]+>)",
    re.I | re.S,
)
ATTRIBUTE = re.compile(r'\b(alt|title|placeholder|aria-label)="([^"]*)"')
META = re.compile(
    r'(<meta\b(?=[^>]*\b(?:name|property)="(?:description|og:title|og:description|twitter:title|twitter:description)")'
    r'[^>]*\bcontent=")([^"]*)(")'
)
NAV_ICON = re.compile(r'<div class="nav-drop_icon w-embed">.*?</div>', re.S)
SWITCH_STYLE = """<style>
.nav-container{position:relative}
.pc-lang{position:absolute;top:50%;right:3.4rem;transform:translateY(-50%)}
.pc-lang .nav-drop_list{left:auto;right:0}
@media screen and (max-width:991px){
.nav-block{justify-content:flex-start;min-width:0}
.nav-block>.nav-drop:last-of-type{margin-left:auto}
.pc-lang{position:relative;top:auto;right:auto;transform:none;margin-left:1.25rem}
.pc-lang .nav-drop_list{left:0;right:auto}
.pc-lang .nav-drop_list-content{background:rgba(10,10,10,.92);padding:.75rem 1.25rem;border-radius:.25rem}}
</style>
"""
# Brand fonts have no Chinese glyphs. Extra faces with the brand family names and a CJK
# unicode-range supply them: headings (Faberge) use Noto Serif SC Light, italic accents
# (Aquawax Fx italic) use Smiley Sans; other text uses the system font (PingFang SC,
# Microsoft YaHei). fonts.py makes the subsets. Browsers must not fake italics, and
# headings keep words together while still breaking when a line would overflow.
CJK_FONTS = ("noto-serif-sc-light.woff2", "pc-accent-sc.woff2")
CJK_RANGE = "U+2E80-FFFF"
# Chrome only combines faces whose weight and style match exactly, so the extra faces copy
# the brand faces' descriptors: Faberge 400 normal and italic, Aquawax Fx 100-900 italic.
CJK_FACES = "".join(
    f'@font-face{{font-family:{family};src:url("./assets/{font}") format("woff2");font-weight:{weight};'
    f'font-style:{style};font-display:swap;unicode-range:{CJK_RANGE}}}'
    for family, font, faces in (
        ("Faberge", CJK_FONTS[0], [(400, "normal"), (400, "italic")]),
        ('"Aquawax Fx"', CJK_FONTS[1], [(w, "italic") for w in range(100, 1000, 100)]),
    )
    for weight, style in faces
)
CJK_STYLE = f"""<style>
{CJK_FACES}
html{{font-synthesis-style:none}}
h1,h2,h3,h4,h5,h6,[class*=heading],[class*=title]{{word-break:keep-all;overflow-wrap:anywhere}}
.gallery_heading{{max-width:46rem}}
:is(h1,h2,h3,h4,h5,h6,[class*=heading-style]):not([class*=home-heading]){{line-height:1.12}}
</style>
"""
SWITCH_SCRIPT = (
    "<script>document.querySelectorAll('.pc-lang a').forEach(a=>{a.search=location.search;a.hash=location.hash})"
    "</script>"
)


def key(value):
    return " ".join(html.unescape(value).split())


class Translator:
    def __init__(self, lang):
        self.lang = lang
        self.missing = set()
        if lang == "en":
            self.table, self.keep = {}, set()
        else:
            data = json.loads((ROOT / f"{LANGUAGES[lang]['html']}.json").read_text())
            self.table, self.keep = data["text"], set(data["keep"])
            # Texts that only the production build uses (live forms and CRM content).
            extra = ROOT / f"{LANGUAGES[lang]['html']}.production.json"
            if extra.is_file():
                added = json.loads(extra.read_text())["text"]
                overlap = set(added) & set(self.table)
                if overlap:
                    raise ValueError(f"{extra.name} repeats existing texts: {sorted(overlap)}")
                self.table = {**self.table, **added}

    def text(self, value):
        """Translate a plain string (not HTML)."""
        if self.lang == "en":
            return value
        lookup = " ".join(value.split())
        if lookup in self.table:
            return value.replace(value.strip(), self.table[lookup]) if value.strip() else value
        if re.search("[A-Za-z]", lookup) and lookup not in self.keep:
            self.missing.add(lookup)
        return value

    def _html_text(self, raw):
        lookup = key(raw)
        if not re.search("[A-Za-z]", lookup):
            return raw
        if lookup in self.table:
            lead = raw[: len(raw) - len(raw.lstrip())]
            trail = raw[len(raw.rstrip()):]
            return lead + html.escape(self.table[lookup], quote=False) + trail
        if lookup not in self.keep:
            self.missing.add(lookup)
        return raw

    def _attribute(self, match):
        name, raw = match.groups()
        if not raw.strip():
            return match[0]
        return f'{name}="{html.escape(self._value(raw), quote=True)}"'

    def _value(self, raw):
        lookup = key(raw)
        if lookup in self.table:
            return self.table[lookup]
        if re.search("[A-Za-z]", lookup) and lookup not in self.keep:
            self.missing.add(lookup)
        return html.unescape(raw)

    def _tag(self, tag):
        if tag.startswith(("<script", "<style", "<svg", "<!--", "</")):
            return tag
        tag = META.sub(lambda m: m[1] + html.escape(self._value(m[2]), quote=True) + m[3], tag)
        if tag.startswith("<meta"):
            return tag
        return ATTRIBUTE.sub(self._attribute, tag)

    def page(self, text):
        if self.lang == "en":
            return text
        text = re.sub(r'(<html\b[^>]*\blang=")en(")', rf'\g<1>{LANGUAGES[self.lang]["html"]}\2', text, count=1)
        text = text.replace("</head>", CJK_STYLE + "</head>", 1)
        maps = LANGUAGES[self.lang]["maps"]
        text = text.replace("!1sen!2stz", f"!1s{maps}!2stz").replace("&hl=en&", f"&hl={maps}&")
        text = text.replace('"./assets/', '"../assets/').replace("'./assets/", "'../assets/")
        text = text.replace("(./assets/", "(../assets/").replace(" ./assets/", " ../assets/")
        parts = SEGMENTS.split(text)
        for i, part in enumerate(parts):
            parts[i] = self._tag(part) if i % 2 else self._html_text(part)
        return "".join(parts)


def page_url(lang, filename, clean=False):
    """Address of a page relative to the site root; clean addresses have no .html (production)."""
    folder = LANGUAGES[lang]["dir"]
    name = "" if filename == "index.html" else filename
    if clean:
        name = name.removesuffix(".html")
        return folder + ("/" + name if folder and name else name)
    return (folder + "/" if folder else "") + name


def language_switch(text, lang, filename, site_url, clean=False):
    """Add hreflang links and a header language dropdown styled like the other menu items.

    The preview links pages relatively (GitHub Pages project path); production uses
    root-absolute, extensionless addresses.
    """
    alternates = "".join(
        f'<link rel="alternate" hreflang="{settings["html"]}" href="{site_url}{page_url(code, filename, clean)}">'
        for code, settings in LANGUAGES.items()
    ) + f'<link rel="alternate" hreflang="x-default" href="{site_url}{page_url("en", filename, clean)}">'
    text = text.replace("</head>", alternates + SWITCH_STYLE + "</head>", 1)

    up = "/" if clean else "../" if LANGUAGES[lang]["dir"] else "./"
    links = []
    for code, settings in LANGUAGES.items():
        href = up + page_url(code, filename, clean) if page_url(code, filename, clean) else up
        current = ' aria-current="true"' if code == lang else ""
        state = " w--current" if code == lang else ""
        links.append(
            f'<a href="{href}" hreflang="{settings["html"]}" lang="{settings["html"]}"{current} '
            f'class="nav-drop_link w-dropdown-link{state}">{settings["name"]}</a>'
        )
    icon = NAV_ICON.search(text)
    if not icon:  # pages without the site header (Lucky) get a plain corner link
        other = next(code for code in LANGUAGES if code != lang)
        href = up + page_url(other, filename, clean)
        return text.replace("</body>", (
            f'<a href="{href}" hreflang="{LANGUAGES[other]["html"]}" lang="{LANGUAGES[other]["html"]}" '
            'style="position:fixed;top:1rem;right:1rem;color:#e8c688;font:14px system-ui">'
            f'{LANGUAGES[other]["name"]}</a>' + SWITCH_SCRIPT + "</body>"
        ), 1)
    icon = icon[0]
    switch = (
        '<div data-delay="300" data-hover="true" class="nav-drop w-dropdown pc-lang">'
        f'<div class="nav-drop_title w-dropdown-toggle" aria-label="Language"><div>{LANGUAGES[lang]["label"]}</div>{icon}</div>'
        f'<nav class="nav-drop_list w-dropdown-list"><div class="nav-drop_list-content">{"".join(links)}</div></nav></div>'
    )
    # Right after the Home menu: phones show it next to Home, wider screens pin it to the
    # right edge of the header (the menu row is not positioned there, so it anchors to
    # .nav-container).
    anchor = re.search(r'<a [^>]*class="nav-brand\b', text)
    if not anchor or text.count('class="nav-brand') != 1:
        raise ValueError(f"Header layout changed in {filename}")
    text = text[:anchor.start()] + switch + text[anchor.start():]
    return text.replace("</body>", SWITCH_SCRIPT + "</body>", 1)
