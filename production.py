"""Production mode of the builder: the site for https://www.premiercasino.tz.

Unlike the preview, production pages are indexable, keep the live careers module from the
Webflow site (production HR CRM), send the contact form to the CRM, fill the events and
"Soon in …" lists from the CRM and use extensionless, root-absolute links (Vercel cleanUrls).
"""

import hashlib
import html
import json
import re
from pathlib import Path

PRODUCTION_URL = "https://www.premiercasino.tz/"
CRM_URL = "https://premier-hr-crm.vercel.app"
# Hostnames where the careers module calls the CRM; the CRM must allow the same origins.
CAREERS_HOSTS = ("www.premiercasino.tz", "premiercasino.tz", "staging.premiercasino.tz")
CASINOS = {"/arusha": "arusha", "/dodoma": "dodoma", "/mbeya": "mbeya", "/mwanza": "mwanza"}
# Hidden or query-driven pages: no canonical link and no sitemap entry. Lucky is hidden.
UNLISTED = {"/career-role", "/lucky"}
NOINDEX = {"/lucky"}
LIVE_SCRIPT = Path(__file__).parent / "overrides" / "pc-live.js"
ROUTES = re.compile(r'href="/((?:arusha|dodoma|mbeya|mwanza|careers|career-role|lucky)?)((?:[?#][^"]*)?)"')
LOCAL_ASSET = re.compile(r"""(?<=["'(\s,])\.{1,2}/assets/""")

# Visible to people and screen readers only as the form; bots fill the hidden "website" field.
CONTACT_STYLE = """<style>
.pc-contact .pc-hp{position:absolute!important;left:-10000px!important;width:1px;height:1px;overflow:hidden}
.pc-contact button.form-button{background-color:transparent;font-family:inherit;cursor:pointer;text-align:left}
.pc-contact button.form-button:hover:not(:disabled){background-color:var(--gold)}
.pc-contact button.form-button:disabled{opacity:.5;cursor:default}
.pc-contact .pc-message{position:relative;display:flex;flex-direction:column}
.pc-contact .pc-captcha{margin:1rem 0 0}
.pc-contact .pc-captcha:empty{margin:0}
.pc-contact .pc-status{margin:1rem 0 0;font-size:.9rem;line-height:1.4;color:#e8c688}
.pc-contact .pc-status:empty{display:none}
.pc-contact .pc-status[data-kind=error],.pc-contact .pc-status[data-kind=captcha]{color:#ff9b8a}
.pc-contact [aria-invalid=true]{border-color:#ff9b8a!important}
/* The Chinese accent-font subset lacks some form words; Chinese placeholders use the body font. */
html[lang=zh-Hans] .pc-contact .input::placeholder{font-family:"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;font-style:normal}
.pc-event-link{color:inherit;text-decoration:none}
.pc-event-link:hover,.pc-event-link:focus-visible{text-decoration:underline}
</style>
"""

CONTACT_FORM = re.compile(
    r'<div class="form w-form"><form id="wf-form-Contact-Form"[^>]*>.*?</form>', re.S)
SUBMIT_ICON = re.compile(r'<div class="form-button-icon w-embed">.*?</svg></div>', re.S)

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
    "sending": "Sending…",
    "rateLimited": "Too many messages were sent. Please try again later.",
    "allLocations": "All Branches",
    "disclaimer": "18+ | Please note: This is a gambling advertisement. Gambling should not be viewed as a way to "
                  "solve financial problems. We encourage you to read the terms and conditions carefully and "
                  "gamble responsibly.",
}


def live_asset_name():
    digest = hashlib.sha256(LIVE_SCRIPT.read_bytes()).hexdigest()[:12]
    return f"pc-live.{digest}.js"


def keep_script(attributes, code):
    """Production keeps the careers module and drops Webflow-only helpers."""
    if "[custom-submit]" in code or "attributes-cmsload" in attributes:
        return False
    return True


def careers_module(code, crm_url, hosts):
    """Point the Webflow careers code at the chosen CRM and hostnames (normally unchanged)."""
    replacements = (
        ("const CRM = 'https://premier-hr-crm.vercel.app';", f"const CRM = {json.dumps(crm_url)};"),
        ("const allowedHosts = new Set(['premier-casino-b5c288c3794.webflow.io', 'www.premiercasino.tz', 'premiercasino.tz']);",
         f"const allowedHosts = new Set({json.dumps(list(hosts))});"),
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


def contact_form(text):
    """Replace the Webflow contact form with one that posts to the CRM (see pc-live.js)."""
    match = CONTACT_FORM.search(text)
    if not match:
        return text
    icon = SUBMIT_ICON.search(match[0])
    if not icon:
        raise ValueError("Contact form button changed")
    form = (
        # Without "w-form" webflow.js leaves the form alone; the done/fail blocks keep their styles.
        '<div class="form pc-form"><form class="form-block pc-contact" novalidate>'
        '<input class="input w-input" maxlength="120" name="name" placeholder="Name" aria-label="Name" '
        'type="text" autocomplete="name" required/>'
        '<input class="input w-input" maxlength="254" name="email" placeholder="Email" aria-label="Email" '
        'type="email" autocomplete="email" required/>'
        # As on Webflow, the Send button sits in the corner of the message box.
        '<div class="pc-message"><textarea name="message" maxlength="5000" placeholder="Type a message" '
        'aria-label="Type a message" class="input area w-input" required></textarea>'
        f'<button type="submit" class="form-button w-inline-block"><div>Send</div>{icon[0]}</button></div>'
        '<div class="pc-hp" aria-hidden="true"><input name="website" type="text" tabindex="-1" autocomplete="off" '
        'value=""/></div>'
        '<p class="pc-status" role="status" aria-live="polite"></p>'
        '<div class="pc-captcha"></div>'
        '</form>'
    )
    return text[:match.start()] + form + text[match.end():]


def without_static_application(text):
    """The careers module replaces the Webflow placeholder form with the CRM embed."""
    return re.sub(r'<form id="role-application"[^>]*>.*?</form>', "", text, count=1, flags=re.S)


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


def head_links(route, site_url, prefix):
    tags = ""
    if route in NOINDEX:
        tags += '<meta name="robots" content="noindex">'
    if route not in UNLISTED:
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
        alternates = "".join(
            f'<xhtml:link rel="alternate" hreflang="{settings["html"]}" href="{root}{page_path(route, settings["prefix"])}"/>'
            for settings in languages.values()
        ) + f'<xhtml:link rel="alternate" hreflang="x-default" href="{root}{page_path(route)}"/>'
        for settings in languages.values():
            entries.append(
                f'<url><loc>{root}{page_path(route, settings["prefix"])}</loc><lastmod>{lastmod}</lastmod>{alternates}</url>'
            )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "\n".join(entries) + "\n</urlset>\n"
    )


def robots(site_url):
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
