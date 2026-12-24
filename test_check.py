"""Break a good production build in one way at a time; check.py must notice each of them.

    python3 -m unittest test_check.py

Uses the committed site/. The test-stand cases need the Webflow snapshot (SNAPSHOT variable or
the usual place next to this repository) and are skipped without it.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import build
from check import CONTACT_DIALOG, EVENT_WRAPPERS, LIVE_TEXTS, find_errors

HERE = Path(__file__).parent
SNAPSHOT = Path(os.environ.get("SNAPSHOT", HERE.parent / "2026-12-03" / "production-webflow"))
WWW = "https://www.premiercasino.tz"

# name: (file, pattern, replacement, part of the expected error). Every pattern must match.
BROKEN_PRODUCTION = {
    # search engines
    "sitemap without addresses": ("sitemap.xml", r"<url>.*</url>", "", "list of addresses is wrong"),
    "sitemap misses a page": ("sitemap.xml", r"<url><loc>[^<]*/zh/mbeya</loc>.*?</url>", "", "list of addresses is wrong"),
    "sitemap repeats a page": ("sitemap.xml", r"(<url><loc>[^<]*/mbeya</loc>.*?</url>)", r"\1\1", "list of addresses is wrong"),
    "sitemap lists Lucky": ("sitemap.xml", r"tz/arusha</loc>", "tz/lucky</loc>", "list of addresses is wrong"),
    "sitemap is not XML": ("sitemap.xml", r"</urlset>", "", "sitemap.xml: "),
    "sitemap language link": ("sitemap.xml", r'hreflang="zh-Hans" href="[^"]*/zh/dodoma"', f'hreflang="zh-Hans" href="{WWW}/dodoma"', "wrong language links"),
    "sitemap date": ("sitemap.xml", r"<lastmod>[^<]*", "<lastmod>soon", "bad date"),
    "robots blocks the site": ("robots.txt", r"Allow: /", "Disallow: /", "robots.txt"),
    "robots without sitemap": ("robots.txt", r"Sitemap:.*", "", "robots.txt"),
    "canonical of another page": ("arusha.html", r'(rel="canonical" href="[^"]*)/arusha"', r'\1/dodoma"', "arusha.html: canonical"),
    "canonical without www": ("zh/index.html", r'rel="canonical" href="https://www\.', 'rel="canonical" href="https://', "zh/index.html: canonical"),
    "canonical missing": ("careers.html", r'<link rel="canonical"[^>]*>', "", "careers.html: canonical"),
    "canonical on the role page": ("career-role.html", r"</head>", f'<link rel="canonical" href="{WWW}/career-role"></head>', "career-role.html: canonical"),
    "hreflang to the wrong page": ("mwanza.html", r'(hreflang="zh-Hans" href="[^"]*)/zh/mwanza"', r'\1/zh/mbeya"', "mwanza.html: hreflang"),
    "hreflang missing": ("zh/dodoma.html", r'<link rel="alternate" hreflang="x-default"[^>]*>', "", "zh/dodoma.html: hreflang"),
    "page language": ("zh/careers.html", r'lang="zh-Hans"', 'lang="en"', "page language"),
    "noindex on a live page": ("index.html", r"</head>", '<meta name="robots" content="noindex"></head>', "asks not to be indexed"),
    "Lucky can be indexed": ("lucky.html", r'<meta name="robots" content="noindex">', "", "lucky.html: noindex missing"),
    # contact form and scripts
    "contact form missing": ("arusha.html", r'<form class="form-block pc-contact".*?</form>', "", "arusha.html: unexpected or missing form"),
    "Webflow form is back": ("mbeya.html", r"</footer>", '</footer><form id="wf-form-Contact-Form" method="get"></form>', "unexpected or missing form"),
    "form sends with GET": ("arusha.html", r'method="post"', 'method="get"', "address bar"),
    "form without a method": ("arusha.html", r' method="post"', "", "address bar"),
    "fields usable without the script": ("dodoma.html", r'class="pc-fields" disabled', 'class="pc-fields"', "offered before the script"),
    "fields shown without the script": ("dodoma.html", r'class="pc-fields" disabled hidden', 'class="pc-fields" disabled', "offered before the script"),
    "dialog missing on careers": ("careers.html", r"<dialog id=.*?</dialog>", "", "0 dialogs"),
    "contact link does nothing": ("zh/career-role.html", r'href="#_contact"', 'href="#"', "0 contact links"),
    "live script not loaded": ("index.html", r'<script src="/assets/pc-live\.[^>]*></script>', "", "live script missing"),
    "live configuration missing": ("index.html", r'<script type="application/json" id="pc-live">.*?</script>', "", "live configuration missing"),
    "configuration of another casino": ("arusha.html", r'"casino": "arusha"', '"casino": "dodoma"', "live configuration is wrong"),
    "configuration in another language": ("zh/index.html", r'"lang": "zh-Hans"', '"lang": "en"', "live configuration is wrong"),
    "contact form on the development CRM": ("mwanza.html", r"premier-hr-crm\.vercel", "premier-hr-crm-dev.vercel", "wrong CRM"),
    "local test address": ("index.html", r"https://premier-hr-crm\.vercel\.app", "http://127.0.0.1:8732", "local address"),
    # what the live script looks up
    "close button not found": ("arusha.html", r'class="close-icon pc-close"', 'class="close-icon"', ".pc-close is []"),
    "close link not found": ("arusha.html", r"pc-close-link", "", ".pc-close-link is []"),
    "background not found": ("careers.html", r'class="pop_bg"', "", ".pop_bg is []"),
    "status not found": ("zh/index.html", r'class="pc-status"', "", ".pc-status is []"),
    "retry button not found": ("index.html", r'class="pc-retry" hidden', "hidden", ".pc-retry is []"),
    "new message button not found": ("index.html", r'class="pc-again"', "", ".pc-again is []"),
    "privacy link not found": ("arusha.html", r'<a class="pc-privacy".*?</a>', "", ".pc-privacy is []"),
    "privacy link shown without an address": ("arusha.html", r'(class="pc-privacy"[^>]*) hidden', r"\1", "privacy notice link is wrong"),
    "privacy link with a fixed address": ("zh/arusha.html", r'class="pc-privacy"', 'class="pc-privacy" href="/privacy"', "privacy notice link is wrong"),
    "privacy link in the same tab": ("arusha.html", r'(class="pc-privacy") target="_blank"', r"\1", "privacy notice link is wrong"),
    "captcha place not found": ("mwanza.html", r'class="pc-captcha"', "", ".pc-captcha is []"),
    "success text not found": ("mwanza.html", r'class="success w-form-done"', "", ".w-form-done is []"),
    "dialog class missing": ("arusha.html", r'class="pop pc-dialog"', 'class="pop"', ".pc-dialog is []"),
    "dialog is another element": ("arusha.html", r"<dialog (id=.*?)</dialog>", r"<div \1</div>", "0 dialogs"),
    "contact link is a button": ("arusha.html", r'<a (href="#_contact"[^>]*>.*?)</a>', r"<button \1</button>", "0 contact links"),
    "fieldset is a div": ("careers.html", r"<fieldset(.*?)</fieldset>", r"<div\1</div>", ".pc-fields is [('div'"),
    "privacy link is a span": ("zh/arusha.html", r'<a (class="pc-privacy".*?)</a>', r"<span \1</span>", ".pc-privacy is [('span'"),
    "status hidden with the fields": ("index.html", r'</fieldset>(.*?)(<p class="pc-status".*?</p>)', r"\2</fieldset>\1", ".pc-status is"),
    "privacy link outside the form": ("index.html", r'(<a class="pc-privacy".*?</a>)(.*?</form>)', r"\2\1", ".pc-privacy is"),
    "new message button inside the form": ("index.html", r'</form>(.*?)(<button type="button" class="pc-again".*?</button>)', r"\2</form>\1", ".pc-again is"),
    "message outside the fieldset": ("index.html", r'(<div class="pc-message">.*?</div></button>\s*</div>)(.*?</fieldset>)', r"\2\1", ".pc-message is"),
    "honeypot visible": ("index.html", r'<div class="pc-hp"[^>]*>(<input[^>]*>)</div>', r"\1", ".pc-hp is []"),
    "message field renamed": ("dodoma.html", r'name="message"', 'name="text"', "contact fields are"),
    "email field missing": ("dodoma.html", r'<input class="input w-input" name="email"[^>]*>', "", "contact fields are"),
    "honeypot missing": ("dodoma.html", r'<input name="website"[^>]*>', "", "contact fields are"),
    "message without a limit": ("dodoma.html", r' maxlength="5000"', "", "contact fields are"),
    "no submit button": ("arusha.html", r'<button type="submit"', '<button type="button"', "no single submit button"),
    "event wrapper renamed": ("arusha.html", r"me_list-wrapper", "", "event list wrapper missing"),
    "Mbeya soon wrapper renamed": ("zh/mbeya.html", r"events_list-wrapper", "", "event list wrapper missing"),
    "home event wrapper renamed": ("index.html", r"events_list-wrapper", "", "event list wrapper missing"),
    "live text missing": ("index.html", r'"rateLimited": "[^"]*", ', "", "live texts differ: ['rateLimited']"),
    "live text empty": ("careers.html", r'"uncertain": "[^"]*"', '"uncertain": " "', "live text uncertain is empty"),
    "live text without the time": ("index.html", r" after \{time\}", " later", "does not say when"),
    "live text not translated": ("zh/arusha.html", r'"sending": "[^"]*"', '"sending": "Sending…"', "live text sending is not translated"),
    "casino name missing": ("mbeya.html", r'"arusha": "Arusha", ', "", "casino names differ"),
    "event icon missing": ("arusha.html", r'"unionIcon": "[^"]*"', '"unionIcon": null', "event icon missing"),
    "event list missing": ("dodoma.html", r"events_list-wrapper w-dyn-list", "", "event lists"),
    "Mbeya event list missing": ("mbeya.html", r"me_list-wrapper w-dyn-list", "", "mbeya.html: 1 event lists"),
    "empty Mbeya block visible": ("zh/mbeya.html", r'<section hidden class="section-me"', '<section class="section-me"', "zh/mbeya.html: empty event blocks must be hidden"),
    "Mbeya says there are no items": ("mbeya.html", r'(events_list-wrapper w-dyn-list">)', r'\1<div class="w-dyn-empty"><div>No items found.</div></div>', "mbeya.html: empty event blocks must be hidden"),
    "Mbeya block with another city": ("mbeya.html", r"Soon in Mbeya", "Soon in Arusha", "event headings are wrong"),
    "Mbeya heading not translated": ("zh/mbeya.html", r"姆贝亚活动", "Events Mbeya", "event headings are wrong"),
    "Mbeya blocks in another place": ("mbeya.html", r'(<section class="section-media">.*?</section>)(<section hidden class="section-me">.*?</section>)', r"\2\1", "not between the media and the map"),
    "Arusha block hidden": ("arusha.html", r'<section class="section-events"', '<section hidden class="section-events"', "arusha.html: event blocks lost their empty state"),
    # jackpots
    "jackpot block missing": ("dodoma.html", r'class="jackpot_block"', "", "jackpot block missing"),
    "empty jackpot block visible": ("zh/mbeya.html", r'<section hidden class="section-jackpot"', '<section class="section-jackpot"', "jackpot block missing, visible"),
    "built-in jackpot row": ("arusha.html", r'<div class="jackpot_block">', '<div class="jackpot_block"><div class="jackpot_card"></div>', "or not empty"),
    "built-in jackpot amount": ("mwanza.html", r"</footer>", "<p>8,790,403 TZS</p></footer>", "jackpot amount in the page"),
    "jackpot heading invisible": ("arusha.html", r'class="jackpot_title"', 'style="opacity:0" class="jackpot_title"', "jackpot block missing"),
    "jackpot heading element missing": ("arusha.html", r"<h3>(TOP 5.*?)</h3>", r"<p>\1</p>", "jackpot block missing"),
    "jackpot heading without a number": ("zh/dodoma.html", r"前 5 名", "前五名", "no number for the script"),
    "jackpots on the home page": ("index.html", r"</footer>", '<div class="jackpot_block"></div></footer>', "jackpot block missing"),
    # privacy notice
    "privacy page not in the sitemap": ("sitemap.xml", r"<url><loc>[^<]*/zh/privacy</loc>.*?</url>", "", "list of addresses is wrong"),
    "privacy page without canonical": ("privacy.html", r'<link rel="canonical"[^>]*>', "", "privacy.html: canonical"),
    "footer without the notice": ("careers.html", r'<a href="/privacy" class="footer_link">.*?</a>', "", "privacy notice links in the footer: []"),
    "Chinese footer links the English notice": ("zh/index.html", r'href="/zh/privacy" class="footer_link"', 'href="/privacy" class="footer_link"', "privacy notice links in the footer"),
    "notice link is not a link": ("zh/arusha.html", r'<a (href="/zh/privacy" class="footer_link">.*?)</a>', r"<span \1</span>", "privacy notice links in the footer: []"),
    "notice misses a sentence": ("privacy.html", r" We do not sell your information\.", "", "not the approved text"),
    "notice misses a section": ("zh/privacy.html", r'<section class="role-crm-section">.*?</section>', "", "not the approved text"),
    "notice with another date": ("privacy.html", r"Last updated: 24", "Last updated: 25", "not the approved text"),
    "notice date in the sitemap": ("sitemap.xml", r"(/zh/privacy</loc><lastmod>)[^<]*", r"\g<1>2026-12-03", "without the date of the notice"),
    "careers module on the notice": ("privacy.html", r"</body>", "<script>const CRM = 1;</script></body>", "careers module on another page"),
    # careers
    "careers module missing": ("careers.html", r"const CRM = ", "const X = ", "careers module missing"),
    "careers on another host list": ("careers.html", r'\["www\.premiercasino\.tz", ', "[", "careers module runs on"),
    "archived vacancy card": ("careers.html", r'<a hidden class="careers-role-card', '<a href="/career-role?role=dealer" class="careers-role-card', "archived vacancy cards"),
    "archived vacancy text": ("career-role.html", r'<p class="role-preview-summary">', '<ul class="role-preview-list"></ul><p>', "archived vacancy description"),
    # preview leftovers
    "preview notice": ("index.html", r"<main", "<p>This preview does not send messages.</p><main", "preview or archive text"),
    "Chinese preview notice": ("zh/index.html", r"<main", "<p>此预览版不会发送消息。</p><main", "preview or archive text"),
    "preview title": ("arusha.html", r"<title>", "<title>Preview: ", "preview or archive text"),
    "preview description": ("arusha.html", r'<meta content="', '<meta content="Website preview. ', "preview or archive text"),
    "link with .html": ("index.html", r'href="/arusha"', 'href="/arusha.html"', "page link with .html"),
    "relative link": ("index.html", r'href="/arusha"', 'href="./arusha"', "relative link"),
}
OLD_TWO = "M156.134 47.5251C157.242 46.6037 159.075 44.9843 159.075 43.4114"  # start of the "2" of "25"
BROKEN_YEAR = {  # live site and preview
    "old header logo": ("arusha.html", r"M158\.732 48\.196", OLD_TWO, "arusha.html: the year 2025 is back"),
    "header logo changed": ("zh/careers.html", r"M158\.732 48\.196", "M158.7 48.196", "zh/careers.html: header logo"),
    "header logo missing": ("index.html", r'<div class="logo w-embed">.*?</div>', "", "index.html: header logo"),
    "old hero year": ("index.html", r'(home-heading-number"[^>]*>)15', r"\g<1>25", "index.html: year in the hero"),
    "old Chinese hero year": ("zh/index.html", r'(home-heading-number"[^>]*>)15', r"\g<1>25", "zh/index.html: year in the hero"),
    "hero year missing": ("index.html", r"home-heading-number", "", "index.html: year in the hero"),
    "old copyright year": ("index.html", r"©2015", "©2025", "index.html: the year 2025 is back"),
    "old Chinese copyright year": ("zh/dodoma.html", r"©2015", "©2025", "zh/dodoma.html: copyright line"),
    "old year written another way": ("mwanza.html", r"</footer>", "<p>&copy; 2025 Premier Casino</p></footer>", "mwanza.html: the year 2025 is back"),
    "copyright line missing": ("career-role.html", r'<div class="footer_legal">.*?</div>', "", "career-role.html: copyright line"),
    "old social image": ("mbeya.html", r"og-image-2015\.jpg", "6986115abfce0217ebebcfa3_baner.jpg", "mbeya.html: the year 2025 is back"),
}
BROKEN_STAND = {
    "stand can be indexed": ("arusha.html", r'<meta name="robots" content="noindex">', "", "arusha.html: noindex missing"),
    "stand on the production CRM": ("careers.html", r"premier-hr-crm-dev", "premier-hr-crm", "wrong CRM"),
    "stand careers on the live host": ("careers.html", r'new Set\(\["[^"]*"', 'new Set(["www.premiercasino.tz"', "test careers module runs on"),
    "stand names the live site": ("arusha.html", r'rel="alternate" hreflang="en" href="https://[^/]*', f'rel="alternate" hreflang="en" href="{WWW}', "hreflang"),
}


class Broken(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name).resolve()

    def assert_noticed(self, root, mode, cases):
        self.assertEqual(find_errors(root, mode), [], "the unbroken build must pass")
        for name, (file, pattern, replacement, expected) in cases.items():
            with self.subTest(name):
                good = (root / file).read_text()
                bad, count = re.subn(pattern, replacement, good, count=1, flags=re.S)
                self.assertTrue(count and bad != good, "the case does not change the page")
                (root / file).write_text(bad)
                try:
                    errors = find_errors(root, mode)
                finally:
                    (root / file).write_text(good)
                self.assertTrue(any(expected in error for error in errors), f"not noticed; errors: {errors[:5]}")

    def assert_social_image_checked(self, root, mode):
        image, old = root / "assets" / "og-image-2015.jpg", root / "assets" / "0-0_baner.jpg"
        good = image.read_bytes()
        for name, change, expected in (("changed", lambda: image.write_bytes(good + b"0"), "missing or changed"),
                                       ("missing", image.unlink, "missing or changed"),
                                       ("with 2025 published", old.touch, "old social image with 2025")):
            with self.subTest(f"social image {name}"):
                change()
                self.assertTrue(any(expected in error for error in find_errors(root, mode)))
                image.write_bytes(good)
                old.unlink(missing_ok=True)

    def test_script_needs_are_checked(self):
        """Every text and element pc-live.js uses is on the lists in check.py."""
        script = (HERE / "overrides" / "pc-live.js").read_text()
        self.assertEqual(set(re.findall(r"\bt\.(\w+)", script)), LIVE_TEXTS)
        looked_up = set(re.findall(r"\.([\w-]+)", " ".join(re.findall(r"querySelector(?:All)?\('([^']+)'", script))))
        elsewhere = {"section-me", "section-events", "w-dyn-empty", "pc-contact-link", "jackpot_block", "jackpot_title"}  # own checks
        self.assertLessEqual(looked_up, {*CONTACT_DIALOG, *EVENT_WRAPPERS, *elsewhere})

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_event_lists(self):
        run = subprocess.run(["node", "--test", HERE / "test_live.mjs"], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout)

    def test_production(self):
        root = self.folder / "site"
        shutil.copytree(HERE / "site", root)
        self.assert_noticed(root, "production", BROKEN_PRODUCTION | BROKEN_YEAR)
        self.assert_social_image_checked(root, "production")

        for name in ("zh/mbeya.html", "404.html"):
            with self.subTest(f"{name} missing"):
                (root / name).rename(root / "kept")
                self.assertIn(f"{name}: page missing", find_errors(root, "production"))
                (root / "kept").rename(root / name)
        with self.subTest("extra page"):
            shutil.copyfile(root / "lucky.html", root / "style-guide.html")
            self.assertIn("style-guide.html: unexpected page", find_errors(root, "production"))
            (root / "style-guide.html").unlink()
        with self.subTest("live script changed or left over"):
            [script] = (root / "assets").glob("pc-live.*.js")
            good = script.read_text()
            script.write_text(good + "\n")
            self.assertTrue(any("different from its name" in e for e in find_errors(root, "production")))
            script.write_text(good)
            (root / "assets" / "pc-live.0.js").touch()
            self.assertIn("assets: expected exactly one live script", find_errors(root, "production"))

    def test_preview(self):
        root = self.folder / "docs"
        shutil.copytree(HERE / "docs", root)
        self.assert_noticed(root, "preview", BROKEN_YEAR)
        self.assert_social_image_checked(root, "preview")

    def test_build_stops_without_the_old_year(self):
        for wrong, right in build.YEARS:
            page = "".join(old for old, _ in build.YEARS)
            self.assertNotIn(wrong, build.founding_year("/arusha", page))
            for changed in (page.replace(wrong, ""), page.replace(wrong, right), page + wrong):
                with self.assertRaises(ValueError):
                    build.founding_year("/arusha", changed)
        with self.assertRaises(ValueError):
            build.founding_year("/lucky", page)

    @unittest.skipUnless(SNAPSHOT.is_dir(), "needs the Webflow snapshot")
    def test_stand(self):
        root = self.folder / "stand"
        subprocess.run([sys.executable, HERE / "build.py", SNAPSHOT, "--test-stand", "--careers-host",
                        "stand.example.vercel.app", "--output", root], check=True, capture_output=True)
        self.assert_noticed(root, "stand", BROKEN_STAND)
        self.assertTrue(find_errors(root, "production"), "a stand build must never pass as the live site")
        with self.subTest("sitemap on the stand"):
            shutil.copyfile(HERE / "site" / "sitemap.xml", root / "sitemap.xml")
            self.assertTrue(any("must not have one" in e for e in find_errors(root, "stand")))


if __name__ == "__main__":
    unittest.main()
