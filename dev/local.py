"""Local test bench for the production build: a static server with Vercel-style clean URLs and
a stand-in for the HR CRM public API. Nothing is sent to the real CRM except read-only GETs of
public data (vacancies list and the careers embed file) when --proxy-vacancies is given.

    python3 build.py SNAPSHOT --production --output /tmp/pc-site \\
        --crm-url http://127.0.0.1:8732 --careers-host 127.0.0.1
    python3 dev/local.py /tmp/pc-site            # site on :8733, CRM stand-in on :8732

Switch the CRM answers while the bench runs (no restart):
    curl 'http://127.0.0.1:8732/__scenario?contact=201&events=sample&capability=1'
    contact: 201 | 400 | 403 | 429 | 503 | 404     events: sample | empty | error
    capability: 1 (contact form live) | 0 (not deployed yet)
The captcha uses Cloudflare's public test key, which always passes.
"""

import argparse
import json
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

TEST_SITE_KEY = "1x00000000000000000000AA"
REAL_CRM = "https://premier-hr-crm.vercel.app"
SCENARIO = {"contact": "201", "events": "sample", "capability": "1"}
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
        {"id": "e4", "kind": "soon", "casino": "mwanza", "title": "Old event", "summary": "Must not show.",
         "startsAt": (now - timedelta(days=5)).isoformat()},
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
            data = {"contractVersion": "v1", "vacancies": [], "capabilities": {}}
            if self.proxy:
                request = urllib.request.Request(REAL_CRM + url.path, headers={"Origin": "https://www.premiercasino.tz"})
                data = json.load(urllib.request.urlopen(request, timeout=20))
            data["captcha"] = {"provider": "turnstile", "siteKey": TEST_SITE_KEY}
            data.setdefault("capabilities", {})
            if SCENARIO["capability"] == "1":
                data["capabilities"]["contactForm"] = True
            else:
                data["capabilities"].pop("contactForm", None)
            return self.reply(200, data)
        if url.path.startswith("/embed/") and self.proxy:
            body = urllib.request.urlopen(REAL_CRM + url.path, timeout=20).read()
            return self.reply(200, body, "text/javascript")
        if url.path == "/api/public/v1/events":
            if SCENARIO["events"] == "error":
                return self.reply(503, {"ok": False, "error": {"code": "unavailable"}})
            events = [] if SCENARIO["events"] == "empty" else sample_events(query.get("casino", "all"))
            return self.reply(200, {"events": events})
        if url.path.startswith("/api/public/v1/events/") and url.path.endswith("/image") and self.image:
            return self.reply(200, self.image.read_bytes(), "image/webp")
        return self.reply(404, {"ok": False, "error": {"code": "not_found"}})

    def do_POST(self):
        url = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if url.path != "/api/public/v1/contact" or SCENARIO["contact"] == "404":
            return self.reply(404, b"Not found", "text/plain")
        RECEIVED.append({k: (v if k != "captchaToken" else bool(v)) for k, v in body.items()})
        status = int(SCENARIO["contact"])
        payloads = {
            201: {"ok": True, "id": "c-test"},
            400: {"ok": False, "error": {"code": "validation", "fields": {"email": "invalid"}, "requestId": "r1"}},
            403: {"ok": False, "error": {"code": "captcha", "requestId": "r1"}},
            429: {"ok": False, "error": {"code": "rate_limited", "requestId": "r1"}},
            503: {"ok": False, "error": {"code": "unavailable", "requestId": "r1"}},
        }
        extra = (("Retry-After", "600"),) if status == 429 else ()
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
    Crm.image = next(iter(sorted((site / "assets").glob("*.webp"))), None)
    Crm.proxy = args.proxy_vacancies
    crm = ThreadingHTTPServer(("127.0.0.1", args.crm_port), Crm)
    threading.Thread(target=crm.serve_forever, daemon=True).start()
    handler = lambda *a, **k: Site(*a, directory=str(site), **k)  # noqa: E731
    print(f"Site http://127.0.0.1:{args.port}/  CRM stand-in http://127.0.0.1:{args.crm_port}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":
    main()
