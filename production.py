"""Production mode of the builder: the site for https://www.premiercasino.tz.

Unlike the preview, production pages are indexable, keep the live careers module from the
Webflow site (production HR CRM), send the contact form to the CRM, fill the events and
"Soon in …" lists and the jackpots from the CRM and use extensionless, root-absolute links (Vercel cleanUrls).
The test stand is the same build on the development CRM, kept out of search results.
"""

import hashlib
import html
import json
import re
from datetime import datetime
from pathlib import Path

PRODUCTION_URL = "https://www.premiercasino.tz/"
CRM_URL = "https://premier-hr-crm.vercel.app"
STAND_CRM_URL = "https://premier-hr-crm-dev.vercel.app"
# Hostnames where the careers module calls the CRM; the CRM must allow the same origins.
CAREERS_HOSTS = ("www.premiercasino.tz", "premiercasino.tz", "staging.premiercasino.tz")
CASINOS = {"/arusha": "arusha", "/dodoma": "dodoma", "/mbeya": "mbeya", "/mwanza": "mwanza"}
# Hidden or query-driven pages: no canonical link and no sitemap entry. Lucky is hidden.
UNLISTED = {"/career-role", "/lucky"}
NOINDEX = {"/lucky"}
PAGES = {"/privacy": "privacy.html"}  # pages that Webflow and the preview do not have
LIVE_SCRIPT = Path(__file__).parent / "overrides" / "pc-live.js"
CONTACT_DIALOG = Path(__file__).parent / "overrides" / "contact-dialog.html"
PRIVACY_NOTICE = Path(__file__).parent / "overrides" / "privacy.html"
ROUTES = re.compile(r'href="/((?:arusha|dodoma|mbeya|mwanza|careers|career-role|lucky|privacy)?)((?:[?#][^"]*)?)"')
LOCAL_ASSET = re.compile(r"""(?<=["'(\s,])\.{1,2}/assets/""")

LIVE_STYLE = """<style>
/* Contact dialog: a native <dialog> with the look of the Webflow popup (.pop). */
.pc-dialog{width:100%;height:100%;max-width:none;max-height:none;margin:0;padding-left:0;padding-right:0;border:0;background:transparent;color:inherit;overscroll-behavior:contain}
.pc-dialog[open],.pc-dialog:not(.is-ready):target{display:flex}
.pc-dialog::backdrop{background:transparent}
.pc-dialog [hidden]{display:none!important}
.pc-dialog h2{margin:0}
.pc-dialog .close-icon{padding:0;border:0;background:none;color:inherit}
.pc-dialog :is(button,a,.w-form-done):focus-visible{outline:2px solid var(--gold);outline-offset:4px}
html:has(.pc-dialog[open]){overflow:hidden}
@media(prefers-reduced-motion:no-preference){.pc-dialog[open]{animation:pc-fade .3s}@keyframes pc-fade{from{opacity:0}}}
.pc-contact .pc-fields{display:contents}
.pc-contact .pc-hp{position:absolute!important;left:-10000px!important;width:1px;height:1px;overflow:hidden}
.pc-contact button.form-button{background-color:transparent;font-family:inherit;cursor:pointer;text-align:left}
.pc-contact button.form-button:hover:not(:disabled){background-color:var(--gold)}
.pc-contact button.form-button:disabled{opacity:.5;cursor:default}
.pc-contact .pc-message{position:relative;display:flex;flex-direction:column}
.pc-contact .pc-privacy{width:fit-content;color:var(--gold);font-size:.9rem;line-height:1.4;text-decoration:underline}
/* The status stays rendered while empty, so that screen readers announce every change. */
.pc-contact .pc-status{margin:0;font-size:.9rem;line-height:1.4;color:#e8c688}
.pc-contact .pc-status[data-kind=error]{color:#ffd0c7}
.pc-contact [aria-invalid=true]{border-color:#ffd0c7!important}
/* The Chinese accent-font subset lacks some form words; Chinese placeholders use the body font. */
html[lang=zh-Hans] .pc-contact .input::placeholder{font-family:"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;font-style:normal}
:is(.pc-retry,.pc-again){display:inline-flex;width:fit-content;margin-top:1.25em;padding:.75em 1em;border:1px solid var(--gold);background:transparent;color:var(--gold);font:inherit;cursor:pointer}
.pc-contact .pc-retry{margin-top:0}
.role-preview-primary .pc-retry{display:flex;margin-top:0}
:is(.pc-retry,.pc-again):hover{background:var(--gold);color:var(--black)}
/* Chinese headings that arrive at runtime (events, vacancies) can hold any character. The brand
   font family carries only a subset of Chinese glyphs, so they take the Latin brand font and
   one system font for all Chinese characters instead of a mix. */
@font-face{font-family:"PC Faberge Latin";src:url("./FABERGE_FILE") format("opentype");font-display:swap}
html[lang=zh-Hans] :is(.me_heading,.events_card-text .heading-style-h4,.events_card-info>*,.role-preview-title,.role-preview-h2){font-family:"PC Faberge Latin","Songti SC","Noto Serif CJK SC","PingFang SC","Microsoft YaHei",serif}
/* Jackpots from the CRM: names in capitals as in the design, and room for long ones. */
.jackpot_card .is-jackpot{min-width:0;text-transform:uppercase;overflow-wrap:anywhere}
.jackpot_value{flex:none}
@media(max-width:479px){.jackpot_value{flex-wrap:wrap}}
/* Events: Webflow fixes the desktop card at 44rem; CRM titles and summaries can be longer. */
.me_block{height:auto;min-height:44rem}
.me_title{flex:1 0 auto;height:auto}
.me_heading,.me_subheading,.events_card-text{overflow-wrap:anywhere}
.me_block.is-long .me_heading{font-size:3.3rem;letter-spacing:-.04em;line-height:1.05}
@media(min-width:992px){.me_block.is-long .me_disc{position:static;margin-top:-8rem}}
@media(min-width:992px) and (max-width:1279px){.me_disc{position:static;margin-top:-8rem}}
@media(max-width:991px){.me_block{min-height:0}.events_list{grid-template-rows:auto;grid-auto-rows:auto}}
/* A date range breaks only at its dash; the branch name stays whole. */
:is(.me_head,.events_card-info)>*{word-break:keep-all}
:is(.me_head,.events_card-info)>:last-child{flex:none;text-align:right}
@media(max-width:991px){.me_head,.events_card-info{gap:1.5rem}}
/* "Soon in …": lines across the whole container between the items, none after the last one. Before
   the FAQ one line closes the block, midway between the last item and the big letters of the
   FAQ heading; on the city pages the edge of the map does. */
.events_card-content{border-bottom:0}
.events_list-item+.events_list-item{padding-top:2.5rem;border-top:1px solid #202020}
.section-events:has(+.section-faq){padding-bottom:0}
.section-events:has(+.section-faq) .events_list{padding-bottom:7.5rem;border-bottom:1px solid #202020}
.pc-no-image{display:flex;justify-content:center;align-items:center;background:var(--gray--900);border:1px solid #202020}
.pc-no-image img{width:5.4rem;height:auto;opacity:.4}
@media(max-width:991px){.events_list-item+.events_list-item{padding-top:1.25rem}.section-events:has(+.section-faq) .events_list{padding-bottom:5.5rem}.pc-no-image img{width:4rem}}
@media(max-width:479px){.pc-no-image{display:none}.events_list{gap:0}.events_list-item+.events_list-item{padding-top:2.25rem}.section-events:has(+.section-faq){padding-bottom:2rem}.section-events:has(+.section-faq) .events_list{padding-bottom:3.5rem}}
.pc-event-link{color:inherit;text-decoration:none}
.pc-event-link:hover,.pc-event-link:focus-visible{text-decoration:underline}
</style>
"""

# Footer link that opened the Webflow popup, and that popup. Webflow left the popup out of the
# careers pages, where the link did nothing.
CONTACT_LINK = re.compile(r'<a data-w-id="ea371e3b-d225-373b-0cdc-8aac12cd06a6" href="#" class="button-2 w-inline-block">')
CONTACT_POPUP = re.compile(r'<div data-lenis-prevent="" class="pop">.*?</div></div></div></div>(?=<script\b)', re.S)

# Texts of the careers module (Webflow site code) that the Chinese pages show in Chinese.
# The application form itself comes from the CRM embed and stays in English, as on Webflow.
CAREERS_TEXT = (
    "Across Premier Casino locations in Tanzania",
    "View open roles",
    "Try again",
    "Loading opportunities…",
    "There are no open roles at the moment. Please check back soon.",
    "We could not load opportunities. Please try again.",
    "Loading opportunity…",
    "Role unavailable | Careers at Premier Casino",
    "Role unavailable",
    "This vacancy is not available. Please explore our current opportunities.",
    "Unable to load role",
    "Please try again in a moment.",
    " | Careers at Premier Casino",
    "Work locations",
    "Location",
    "Team",
    "Apply for this role ↗",
    "About the role",
    "Responsibilities",
    "Requirements",
    "What we offer",
    "We could not load the application form. Please refresh the page.",
    "Different backgrounds. Shared ambition.",
)
LIVE_TEXT = {
    "loading": "Loading the security check…",
    "unavailable": "Messages cannot be sent from the website right now. Please try again later.",
    "validation": "Please check the highlighted fields.",
    "captcha": "Please complete the security check.",
    "captchaRejected": "The security check did not go through, so your message was not sent. Please press Send again.",
    "sending": "Sending…",
    "failed": "Oops! Something went wrong while submitting the form.",
    "uncertain": "We could not confirm that your message arrived. Please press Send again. It will not be delivered twice.",
    "conflict": "An earlier version of your message has already arrived. Press Send again to send this version too.",
    "rateLimited": "Too many messages were sent. You can try again after {time}.",
    "allLocations": "All Branches",
    "disclaimer": "18+ | Please note: This is a gambling advertisement. Gambling should not be viewed as a way to "
                  "solve financial problems. We encourage you to read the terms and conditions carefully and "
                  "gamble responsibly.",
}


# Text outside the brand fonts (titles, body font) and the privacy notice: Chinese comes from
# system fonts, not from the subsets.
BODY_FONT_TEXT = re.compile(
    r'<title>.*?</title>|<(p|button|a|main)\b[^>]*class="(?:pc-notice|footer_link|pc-status|pc-retry|pc-again|pc-privacy|'
    r'careers-list-status|role-preview-summary)\b[^>]*>.*?</\1>', re.S)


def live_style(asset_files):
    faberge = [file for file in asset_files if file.endswith("_Faberge-Regular.otf")]
    if len(faberge) != 1:
        raise ValueError("Brand heading font not found in the snapshot")
    return LIVE_STYLE.replace("FABERGE_FILE", faberge[0])


def live_asset_name():
    digest = hashlib.sha256(LIVE_SCRIPT.read_bytes()).hexdigest()[:12]
    return f"pc-live.{digest}.js"


def keep_script(attributes, code):
    """Production keeps the careers module and drops Webflow-only helpers."""
    if "[custom-submit]" in code or "attributes-cmsload" in attributes:
        return False
    return True


def careers_module(code, crm_url, hosts):
    """The Webflow careers code for the chosen CRM and hostnames, with three fixes."""
    replacements = (
        ("const CRM = 'https://premier-hr-crm.vercel.app';", f"const CRM = {json.dumps(crm_url)};"),
        ("const allowedHosts = new Set(['premier-casino-b5c288c3794.webflow.io', 'www.premiercasino.tz', 'premiercasino.tz']);",
         f"const allowedHosts = new Set({json.dumps(list(hosts))});"),
        # The static text for visitors without the module goes once the module runs.
        ("if (!allowedHosts.has(location.hostname)) return;",
         "if (!allowedHosts.has(location.hostname)) return;\n"
         "  document.querySelectorAll('.pc-careers-fallback').forEach(el => el.remove());"),
        # The time limit covers the whole answer, not only its headers.
        ("""    let response;
    try { response = await fetch(API + '/vacancies', { credentials: 'omit', mode: 'cors', signal: controller.signal }); }
    finally { clearTimeout(timer); }
    if (!response.ok) throw new Error('Vacancies unavailable');
    const data = await response.json();
""", """    let data;
    try {
      const response = await fetch(API + '/vacancies', { credentials: 'omit', mode: 'cors', signal: controller.signal });
      if (!response.ok) throw new Error('Vacancies unavailable');
      data = await response.json();
    } finally { clearTimeout(timer); }
"""),
        # "Try again" shared the class of the Apply link, which is hidden while applications are off.
        ("'role-preview-apply-link integration-retry'", "'pc-retry integration-retry'"),
    )
    for old, new in replacements:
        if code.count(old) != 1:
            raise ValueError(f"Careers module changed: {old[:40]}…")
        code = code.replace(old, new)
    return code


def careers_for_language(text, prefix, translate):
    """Chinese pages: role links stay in /zh and the module's own texts are translated."""
    def module(match):
        code = match[0]
        if "const CRM =" not in code:
            return code
        code = code.replace("'/careers'", f"'{prefix}/careers'").replace("'/career-role'", f"'{prefix}/career-role'")
        code = code.replace("'/career-role?role='", f"'{prefix}/career-role?role='")
        for english in CAREERS_TEXT:
            quoted = "'" + english + "'"
            translated = translate(english)
            code = code.replace(quoted, json.dumps(translated, ensure_ascii=False))
        return code

    return re.sub(r"<script\b[^>]*>.*?</script\s*>", module, text, flags=re.S)


def contact_dialog(text):
    """Give every page with the footer contact link the dialog that posts to the CRM."""
    links, popups = len(CONTACT_LINK.findall(text)), len(CONTACT_POPUP.findall(text))
    if (links, popups) not in {(1, 1), (1, 0), (0, 0)} or text.count("wf-form-Contact-Form") > 2 * popups:
        raise ValueError(f"Contact link or popup changed: {links} links, {popups} popups")
    if not links:
        return text
    dialog = re.sub(r"<!--.*?-->\n?", "", CONTACT_DIALOG.read_text(), count=1, flags=re.S)
    text = CONTACT_POPUP.sub("", text)
    text = CONTACT_LINK.sub(
        '<a href="#_contact" id="_contact-link" class="button-2 w-inline-block pc-contact-link" aria-haspopup="dialog">', text)
    return text.replace("</footer>", "</footer>" + dialog, 1)


def privacy_page(shell):
    """The privacy notice between the header and footer of the role page, without its careers module."""
    text = re.sub(r"<script\b[^>]*>.*?</script\s*>", lambda m: "" if "const CRM =" in m[0] else m[0], shell, flags=re.S)
    text, titles = re.subn(r"<title>[^<]*", "<title>Privacy Notice | Premier Casino", text)
    text, mains = re.subn(r"<main\b.*</main>", lambda _: PRIVACY_NOTICE.read_text().strip(), text, flags=re.S)
    if (titles, mains) != (1, 1):
        raise ValueError("Role page changed")
    return text


def privacy_link(text):
    """Link the privacy notice at the end of the footer's "Legal" list. Lucky has no footer."""
    last = 'class="footer_link">Responsible Gaming</a></div>'
    if text.count(last) != text.count("<footer"):
        raise ValueError("Footer changed")
    return text.replace(last, last + '<div class="footer_list-item"><a href="/privacy" class="footer_link">Privacy notice</a></div>')


def notice_date():
    """Date of the privacy notice, for the sitemap."""
    updated = re.search(r"Last updated: (\d+ \w+ \d{4})", PRIVACY_NOTICE.read_text())[1]
    return datetime.strptime(updated, "%d %B %Y").date().isoformat()


def empty_jackpots(text):
    """City pages: no built-in amounts. The block stays hidden until pc-live.js has rows from the CRM.

    Its heading loses Webflow's fade-in, which starts only on a scroll and would leave the
    heading invisible when the block appears in front of the visitor.
    """
    text, count = re.subn(
        r'<section (class="section-jackpot">(?:<div class="[^"]*">)*<div )data-w-id="[^"]*"(?: style="opacity:0")? '
        r'(class="jackpot_title">.*?<div class="jackpot_block">)<div class="jackpot_card">.*?(</div></div></section>)',
        r"<section hidden \1\2\3", text, flags=re.S)
    if count != 1:
        raise ValueError("Jackpot block changed")
    return text


def add_event_lists(text, donor, city, donor_city):
    """Give a city page the two event blocks of another city, in the same place.

    Webflow has none on the Mbeya page, so they stay hidden, without an empty state, until
    pc-live.js has something to put in them.
    """
    blocks = re.findall(r'<section class="section-(?:me|events)">.*?</section>', donor, re.S)
    if len(blocks) != 2 or "w-dyn-list" in text or text.count('<section class="section-map">') != 1:
        raise ValueError(f"Event blocks changed on the {city} or {donor_city} page")
    added = "".join(blocks).replace(donor_city, city).replace("<section ", "<section hidden ")
    added, count = re.subn(r'<div class="w-dyn-empty"><div>[^<]*</div></div>', "", added)
    if count != 2:
        raise ValueError(f"Empty state changed on the {donor_city} page")
    return text.replace('<section class="section-map">', added + '<section class="section-map">')


def neutral_careers(text):
    """Drop the archived vacancies from the careers pages.

    The careers module fills both pages from the CRM. Before it has data, or where it does not
    run (no JavaScript, unknown hostname), the pages say that there is nothing to show.
    """
    def grid(match):
        card = match[2]
        for name in ("type", "title", "city"):
            card, count = re.subn(rf'(class="careers-role-{name}">)[^<]*', r"\1", card)
            if count != 1:
                raise ValueError("Careers card changed")
        card, count = re.subn(r"<p>[^<]*</p>", '<p></p>', card)
        card = re.sub(r'<a href="[^"]*" aria-label="[^"]*"', "<a hidden", card, count=1)
        if count != 1 or not card.startswith("<a hidden"):
            raise ValueError("Careers card changed")
        return ('<p class="careers-list-status pc-careers-fallback">We could not load opportunities. Please try again.</p>'
                + match[1] + card + "</div>")

    if 'class="careers-role-grid' in text:
        text, count = re.subn(
            r'(<div class="careers-role-grid[^"]*">)(<a href="/career-role\?role=.*?</a>)(?:<a href="/career-role\?role=.*?</a>)*</div>',
            grid, text, flags=re.S)
        if count != 1:
            raise ValueError("Careers list changed")
    if 'class="role-preview-primary"' in text:
        text, count = re.subn(
            r'(<div class="role-preview-primary">).*?(</div><aside class="role-preview-aside">).*?(</aside>)',
            r'\1<h1 class="role-preview-title">Role unavailable</h1><p class="role-preview-summary">'
            r"This vacancy is not available. Please explore our current opportunities.</p>"
            r'<a href="/careers#roles" class="role-preview-back">View open roles</a>\2\3', text, flags=re.S)
        if count != 1:
            raise ValueError("Role page changed")
    return text


def live_config(route, lang_code, crm_url, union_icon, translate):
    texts = {key: translate(value) for key, value in LIVE_TEXT.items()}
    texts["casinos"] = {slug: translate(slug.capitalize()) for slug in CASINOS.values()}
    payload = {
        "api": crm_url + "/api/public/v1",
        "lang": lang_code,
        "casino": CASINOS.get(route),
        "unionIcon": union_icon,
        "t": texts,
    }
    data = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/json" id="pc-live">{data}</script><script src="/assets/{live_asset_name()}" defer></script>'


def page_path(route, prefix=""):
    if route == "/":
        return prefix or "/"
    return prefix + route


def head_links(route, site_url, prefix, stand=False):
    tags = ""
    if stand or route in NOINDEX:
        tags += '<meta name="robots" content="noindex">'
    if not stand and route not in UNLISTED:
        tags += f'<link rel="canonical" href="{site_url.rstrip("/")}{page_path(route, prefix)}">'
    return tags


def prefix_links(text, prefix):
    """Root-absolute page links of the English build, moved under the language folder."""
    if not prefix:
        return text
    return ROUTES.sub(lambda m: f'href="{prefix}/{m[1]}{m[2]}"' if m[1] else f'href="{prefix}{m[2]}"', text)


def absolute_assets(text):
    return LOCAL_ASSET.sub("/assets/", text)


def sitemap(routes, languages, site_url, lastmod):
    root = site_url.rstrip("/")
    entries = []
    for route in routes:
        if route in UNLISTED:
            continue
        changed = notice_date() if route == "/privacy" else lastmod
        alternates = "".join(
            f'<xhtml:link rel="alternate" hreflang="{settings["html"]}" href="{root}{page_path(route, settings["prefix"])}"/>'
            for settings in languages.values()
        ) + f'<xhtml:link rel="alternate" hreflang="x-default" href="{root}{page_path(route)}"/>'
        for settings in languages.values():
            entries.append(
                f'<url><loc>{root}{page_path(route, settings["prefix"])}</loc><lastmod>{changed}</lastmod>{alternates}</url>'
            )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "\n".join(entries) + "\n</urlset>\n"
    )


def robots(site_url, stand=False):
    if stand:  # crawlers must be able to read the noindex tags
        return "User-agent: *\nAllow: /\n"
    return f"User-agent: *\nAllow: /\n\nSitemap: {site_url}sitemap.xml\n"


def not_found_page(translate_zh):
    """One page for every missing address (Vercel serves /404.html), in both languages."""
    zh_title, zh_home = translate_zh("Page not found"), translate_zh("Home")
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="robots" content="noindex">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>Page not found | Premier Casino</title><body style="background:#111;color:#e8c688;'
        'font:18px system-ui;padding:4rem 1rem;text-align:center"><h1>Page not found</h1>'
        '<p><a style="color:inherit" href="/">Home</a></p>'
        f'<h2 lang="zh-Hans" style="font-weight:400">{html.escape(zh_title)}</h2>'
        f'<p lang="zh-Hans"><a style="color:inherit" href="/zh">{html.escape(zh_home)}</a></p></body></html>\n'
    )
