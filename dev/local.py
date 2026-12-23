"""Local test bench for the production build: a static server with Vercel-style clean URLs and
a stand-in for the HR CRM public API. Nothing is sent to the real CRM except read-only GETs of
public data (vacancies list and the careers embed file) when --proxy-vacancies is given.

    python3 build.py SNAPSHOT --production --output /tmp/pc-site \\
        --crm-url http://127.0.0.1:8732 --careers-host 127.0.0.1
    python3 dev/local.py /tmp/pc-site            # site on :8733, CRM stand-in on :8732

Switch the CRM answers while the bench runs (no restart):
    curl 'http://127.0.0.1:8732/__scenario?contact=201&events=sample&capability=1'
    contact: 201 | 400 | 400url | 403 | 409 | 429 | 503 | 404 | drop (connection lost) |
             stall201 | stall500 (headers arrive, the body never does) |
             slow201 | slow400 | … (the answer takes two seconds)
    events: sample | long (longest texts the CRM accepts) | soon (no "event" items) |
            expiring (two items end a few seconds after the answer) |
            plain (one soon item, no image) | photo (one, with an image) | gone (one, its image is a 404) |
            mixed (all three) |
            short (of long, only the last items) | edited (sample, one item changed and without its link) |
            empty | error | down (no answer)
    jackpots: sample | one | ten | long (ten rows, longest texts and amounts the CRM accepts) |
            broken (one row without an amount) | partial (status 206) | empty | error | down
    vacancies: ok | error | stall        capability: 1 (contact form live) | 0 (not deployed yet)
    notice: ok | own (our /privacy) | none | script | relative (address of the privacy notice)
    retry: Retry-After seconds for 429   expose: 1 | 0 (Retry-After readable through CORS)
    live: 1 | 0 (pc-live.js fails to load)
The captcha uses Cloudflare's public test key, which always passes.
"""

import argparse
import functools
import json
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

TEST_SITE_KEY = "1x00000000000000000000AA"
REAL_CRM = "https://premier-hr-crm.vercel.app"
SCENARIO = {"contact": "201", "events": "sample", "jackpots": "sample", "capability": "1", "vacancies": "ok", "notice": "ok",
            "retry": "600", "expose": "1", "live": "1"}
STALL_SECONDS = 60
NOTICES = {"ok": "https://example.com/privacy-notice", "own": "https://www.premiercasino.tz/privacy", "script": "javascript:alert(1)", "relative": "/privacy"}
RECEIVED = []


class Site(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        root = Path(self.directory)
        route = urlsplit(path).path
        local = root / route.lstrip("/")
        if route.endswith("/") or local.is_dir():
            return str(local / "index.html")
        if not local.exists() and local.with_suffix(".html").is_file():
            return str(local.with_suffix(".html"))
        return str(local)

    def do_GET(self):
        if SCENARIO["live"] == "0" and "/pc-live." in self.path:
            return self.send_error(404)
        return super().do_GET()

    def send_error(self, code, message=None, explain=None):
        page = Path(self.directory) / "404.html"
        if code != 404 or not page.is_file():
            return super().send_error(code, message, explain)
        body = page.read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@functools.lru_cache
def real_crm(path):
    """A public answer of the real CRM, asked for once per run."""
    request = urllib.request.Request(REAL_CRM + path, headers={"Origin": "https://www.premiercasino.tz"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return answer.read()


def jackpots(scenario, casino, locale):
    names = ["Premier Jackpot", "Royal Jackpot", "EGT Grand Jackpot", "Novomatic Gold Jackpot", "Daily Jackpot"]
    if casino == "mbeya":
        names = ["Grand", "Major", "Minor"]
    if locale == "zh-Hans":
        names[0] = "测试奖池"  # the others fall back to English
    if scenario in ("ten", "long"):
        names = (names * 4)[:10]
    if scenario == "long":
        names = ["Premier Casino New Year celebration progressive jackpot for all four branches", "W" * 80, *names[2:]]
    rows = [{"id": f"j{i}", "name": name, "amount": 99_999_999_999 if scenario == "long" else 9_120_500 - i * 1_234_567 % 9_000_000,
             "currency": "TZS", "updatedAt": "2026-12-23T10:00:00.123456+00:00"} for i, name in enumerate(names)]
    if scenario == "broken":
        rows[1]["amount"] = None
    return rows[:1] if scenario == "one" else [] if scenario == "empty" else rows


def expiring_events():
    """One item reaches its end time and one its first day soon after the answer; one stays."""
    now = datetime.now(timezone.utc)
    common = {"casino": "mbeya", "summary": "Synthetic.", "imageUrl": None}
    return [{**common, "id": "x1", "kind": "event", "title": "Ends in seconds", "startsAt": (now - timedelta(hours=1)).isoformat(),
             "endsAt": (now + timedelta(seconds=6)).isoformat()},
            {**common, "id": "x2", "kind": "soon", "title": "First day ends", "startsAt": (now - timedelta(hours=24, seconds=-6)).isoformat()},
            {**common, "id": "x3", "kind": "soon", "title": "Stays", "startsAt": (now + timedelta(days=3)).isoformat()}]


def long_events():
    """The longest texts the CRM accepts (title 200, summary 1,000 characters), then a short event."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    words = "Premier Casino celebrates the season with live music and tournaments in every branch "
    texts = [("Grand New Year celebration with live music, table tournaments and jackpot draws in all casinos"[:93],
              (words * 2)[:111]), ((words * 3)[:200], (words * 13)[:1000]), ("W" * 200, "w" * 1000), ("Short", "Short text.")]
    return [{"id": f"{kind}{i}", "kind": kind, "casino": "arusha", "title": title, "summary": summary,
             "startsAt": (now + timedelta(days=2 + i)).isoformat(), "endsAt": (now + timedelta(days=9 + i)).isoformat(),
             "imageUrl": f"/api/public/v1/events/{kind}{i}/image"}
            for kind in ("event", "soon") for i, (title, summary) in enumerate(texts)]


def soon_events(scenario):
    """Items of the "Soon in …" block with an image, without one and with one that does not load."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    items = [{"id": name, "kind": "soon", "casino": "all", "title": title, "summary": "Synthetic item for all casinos.",
              "startsAt": (now + timedelta(days=day)).isoformat(), "imageUrl": url and f"/api/public/v1/events/{url}/image"}
             for day, (name, title, url) in enumerate((("photo", "Live music night", "photo"), ("plain", "New Year draw", None),
                                                       ("gone", "Poker tournament", "gone")), 5)]
    return items if scenario == "mixed" else [item for item in items if item["id"] == scenario]


def sample_events(casino):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    events = [
        {"id": "e1", "kind": "event", "casino": "arusha", "title": "Live music night",
         "summary": "Live band on the main floor from 9 pm.", "startsAt": (now + timedelta(days=2)).isoformat(),
         "imageUrl": "/api/public/v1/events/e1/image"},
        {"id": "e2", "kind": "soon", "casino": "all", "title": "New Year jackpot draw",
         "summary": "Draws every hour on 31 December in all branches.",
         "startsAt": (now + timedelta(days=8)).isoformat(), "endsAt": (now + timedelta(days=9)).isoformat(),
         "imageUrl": "/api/public/v1/events/e2/image", "ctaUrl": "https://www.premiercasino.tz/careers"},
        {"id": "e3", "kind": "soon", "casino": "arusha", "title": "Poker tournament",
         "summary": "Texas Hold'em, registration at the cashier.", "startsAt": (now + timedelta(days=12)).isoformat(),
         "imageUrl": None},
        {"id": "m1", "kind": "event", "casino": "mbeya", "title": "Mbeya jazz evening",
         "summary": "Live jazz by the bar from 8 pm.", "startsAt": (now + timedelta(days=4)).isoformat(),
         "imageUrl": "/api/public/v1/events/m1/image"},
        {"id": "m2", "kind": "soon", "casino": "mbeya", "title": "Roulette weekend",
         "summary": "Special tables on Friday and Saturday.", "startsAt": (now + timedelta(days=10)).isoformat(),
         "imageUrl": "/api/public/v1/events/m2/image"},
        {"id": "e4", "kind": "soon", "casino": "mwanza", "title": "Old event", "summary": "Must not show.",
         "startsAt": (now - timedelta(days=5)).isoformat()},
        {"id": "e5", "kind": "soon", "casino": "arusha", "title": "Ended a minute ago", "summary": "Must not show.",
         "startsAt": (now - timedelta(hours=3)).isoformat(), "endsAt": (now - timedelta(minutes=1)).isoformat()},
        {"id": "e6", "kind": "soon", "casino": "arusha", "title": "Started today", "summary": "No end time: shown for a day.",
         "startsAt": (now - timedelta(hours=20)).isoformat()},
    ]
    if casino != "all":
        events = [e for e in events if e["casino"] in (casino, "all")]
    return events


class Crm(SimpleHTTPRequestHandler):
    image = None
    proxy = False

    def cors(self):
        origin = self.headers.get("Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            if SCENARIO["expose"] == "1":
                self.send_header("Access-Control-Expose-Headers", "Retry-After")

    def reply(self, status, payload=None, content_type="application/json", extra=()):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.cors()
        for key, value in extra:
            self.send_header(key, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def stall(self, status):
        """Send the headers of an answer whose body never arrives."""
        self.send_response(status)
        self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", "100")
        self.end_headers()
        self.wfile.flush()
        time.sleep(STALL_SECONDS)
        self.close_connection = True

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        url = urlsplit(self.path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if url.path == "/__scenario":
            SCENARIO.update({k: v for k, v in query.items() if k in SCENARIO})
            return self.reply(200, {"scenario": SCENARIO, "received": RECEIVED[-5:]})
        if url.path == "/api/public/v1/vacancies":
            if SCENARIO["vacancies"] == "stall":
                return self.stall(200)
            if SCENARIO["vacancies"] == "error":
                return self.reply(503, {"code": "unavailable"})
            data = {"contractVersion": "v1", "vacancies": [], "capabilities": {}}
            if self.proxy:
                data = json.loads(real_crm(url.path))
            data["captcha"] = {"provider": "turnstile", "siteKey": TEST_SITE_KEY}
            data["privacyNotice"] = {"version": "synthetic", "url": NOTICES.get(SCENARIO["notice"])}
            data.setdefault("capabilities", {})
            if SCENARIO["capability"] == "1":
                data["capabilities"]["contactForm"] = True
            else:
                data["capabilities"].pop("contactForm", None)
            return self.reply(200, data)
        if url.path.startswith("/embed/") and self.proxy:
            return self.reply(200, real_crm(url.path), "text/javascript")
        if url.path == "/api/public/v1/jackpots":
            if SCENARIO["jackpots"] == "error" or set(query) != {"casino", "locale"} or query["casino"] == "all":
                return self.reply(400, {"code": "invalid_request"})
            if SCENARIO["jackpots"] == "down":
                self.close_connection = True
                return None
            return self.reply(206 if SCENARIO["jackpots"] == "partial" else 200, {"jackpots": jackpots(SCENARIO["jackpots"], query["casino"], query["locale"])})
        if url.path == "/api/public/v1/events":
            if SCENARIO["events"] == "error":
                return self.reply(503, {"ok": False, "error": {"code": "unavailable"}})
            if SCENARIO["events"] == "down":
                self.close_connection = True
                return None
            casino = query.get("casino", "all")
            edited = lambda: [{**e, "title": "Changed title", "ctaUrl": None} if e["id"] == "e2" else e  # noqa: E731
                              for e in sample_events(casino)]
            soon = lambda: [e for e in sample_events(casino) if e["kind"] == "soon"]  # noqa: E731
            events = {"empty": list, "long": long_events, "soon": soon, "expiring": expiring_events,
                      "short": lambda: [e for e in long_events() if e["title"] == "Short"], "edited": edited}.get(
                SCENARIO["events"], lambda: sample_events(casino))()
            if SCENARIO["events"] in ("plain", "photo", "gone", "mixed"):
                events = soon_events(SCENARIO["events"]) + [e for e in sample_events(casino) if e["kind"] == "event"]
            return self.reply(200, {"events": events})
        if url.path.startswith("/api/public/v1/events/") and url.path.endswith("/image") and "/gone/" not in url.path:
            return self.reply(200, self.image.read_bytes(), "image/webp")
        return self.reply(404, {"ok": False, "error": {"code": "not_found"}})

    def do_POST(self):
        url = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if url.path != "/api/public/v1/contact" or SCENARIO["contact"] == "404":
            return self.reply(404, b"Not found", "text/plain")
        RECEIVED.append({k: (v if k != "captchaToken" else bool(v)) for k, v in body.items()})
        if SCENARIO["contact"] == "drop":
            self.close_connection = True
            return None
        if SCENARIO["contact"].startswith("stall"):
            return self.stall(int(SCENARIO["contact"][5:]))
        if SCENARIO["contact"] == "400url":
            return self.reply(400, {"ok": False, "error": {"code": "validation", "fields": {"pageUrl": ["too long"]}}})
        if SCENARIO["contact"].startswith("slow"):
            time.sleep(2)
        status = int(SCENARIO["contact"].removeprefix("slow"))
        payloads = {
            201: {"ok": True, "id": "c-test"},
            400: {"ok": False, "error": {"code": "validation", "fields": {"email": ["invalid"]}, "requestId": "r1"}},
            403: {"ok": False, "error": {"code": "captcha", "requestId": "r1"}},
            409: {"ok": False, "error": {"code": "conflict", "requestId": "r1"}},
            429: {"ok": False, "error": {"code": "rate_limited", "requestId": "r1"}},
            503: {"ok": False, "error": {"code": "unavailable", "requestId": "r1"}},
        }
        extra = (("Retry-After", SCENARIO["retry"]),) if status == 429 else ()
        return self.reply(status, payloads[status], extra=extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site", type=Path)
    parser.add_argument("--port", type=int, default=8733)
    parser.add_argument("--crm-port", type=int, default=8732)
    parser.add_argument("--proxy-vacancies", action="store_true",
                        help="Serve the real public vacancies list and careers embed (read-only)")
    args = parser.parse_args()
    site = args.site.resolve()
    [Crm.image] = (site / "assets").glob("3dfcc0cf1612-*.webp")  # a photo from the site's gallery
    Crm.proxy = args.proxy_vacancies
    crm = ThreadingHTTPServer(("127.0.0.1", args.crm_port), Crm)
    threading.Thread(target=crm.serve_forever, daemon=True).start()
    handler = lambda *a, **k: Site(*a, directory=str(site), **k)  # noqa: E731
    print(f"Site http://127.0.0.1:{args.port}/  CRM stand-in http://127.0.0.1:{args.crm_port}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":
    main()
