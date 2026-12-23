# Premier Casino website preview

Read-only copy built from the published Webflow pages. It includes navigation, location pages, Careers layout, animations, documents and their local images and fonts. Google Maps and optional Inter font loading still use Google. Preview pages request no indexing. The contact form, application form and Lucky integration have been replaced with links to the official site. Example jobs represent the archived layout.

The site is available in English and Simplified Chinese (`docs/zh/`). The header has a language menu, and pages link to each other with `hreflang`. Images, PDFs and the Lucky page stay in English.

## Run and rebuild

```sh
python3 -m http.server 8080 --bind 127.0.0.1 --directory docs
python3 check.py
```

To capture the published Webflow site again, write a new snapshot into an empty folder in the private workspace:

```sh
python3 snapshot.py /path/to/migration/YYYY-MM-DD/production-webflow --cms-media /path/to/cms/media-manifest.json
```

To recreate the published files, point the builder at the authorized `production-webflow` snapshot and use an empty output folder, then review the generated changes. The default output is `docs/`. The full Webflow migration archive and CMS exports belong in the private workspace.

```sh
python3 build.py /path/to/production-webflow --output /tmp/premier-build
python3 check.py /tmp/premier-build
```

The build stops when a page has English text without a Chinese translation. Add the string to `i18n/zh-Hans.json` under `text`, or under `keep` for names that stay in Latin script. Pass `--site-url` when the preview moves to another address; social preview images and `hreflang` links use it. Webflow shows 2025 as the founding year; the build corrects it to 2015 in the header logo, the home page, the footer and the social image (`overrides/og-image-2015.jpg`), and stops when the old header logo, hero year or footer line is not there.

The brand fonts have no Chinese characters. Chinese headings use Noto Serif SC Light and italic accents use Smiley Sans (renamed "PC Accent SC", as its OFL licence requires). Both are subsets in `overrides/fonts/` with their licences. When new translations add characters, the build stops and lists them; then run:

```bash
pip install fonttools brotli
python3 fonts.py NotoSerifSC[wght].ttf SmileySans-Oblique.ttf
```

The source fonts come from https://github.com/google/fonts/tree/main/ofl/notoserifsc and https://github.com/atelier-anchor/smiley-sans/releases.

The CRM only accepts requests from `https://www.premiercasino.tz` (other origins get 403). The Turnstile site key is probably limited to that domain too. Live vacancies and applications work again once the new hosting serves that domain, or after the CRM allows the staging address.

## Production build

`--production` builds the live site for `https://www.premiercasino.tz` into `site/`; `docs/` stays the GitHub Pages preview.

```sh
python3 build.py /path/to/production-webflow --production
python3 check.py site --production
python3 -m unittest test_check.py   # breaks a good build in every checked way; runs test_live.mjs (Node.js)
```

Compared with the preview, production pages:

- can be indexed: canonical links, `hreflang` for English and Chinese, `sitemap.xml` and `robots.txt`. The hidden Lucky page has `noindex` and, like `/career-role`, no sitemap entry;
- use extensionless, root-absolute addresses as on Webflow (`/arusha`, `/zh/arusha`). `vercel.json` serves `site/` with `cleanUrls`, no trailing slash, redirects for the old Webflow collection paths (`/events/*`, `/vacancies/*`) and basic security headers;
- keep the Webflow careers module: the vacancy list and role pages load from the production HR CRM. The build changes three things in it: the time limit covers the whole answer, "Try again" is visible, and the static fallback text goes once the module runs. It runs only on the hostnames in `production.CAREERS_HOSTS` plus `--careers-host`; the CRM must allow the same origins. The archived vacancies of the snapshot are not published: without the module the pages say that there is nothing to show. Chinese pages show the module's texts in Chinese and keep role links under `/zh`; vacancies and the application form come from the CRM in English, as on Webflow;
- open the contact form from the footer of every page (Webflow left it out of the careers pages) in a native dialog, `overrides/contact-dialog.html`. The form posts to `POST /api/public/v1/contact` with Turnstile and a hidden `website` field. The site key comes from `GET /vacancies` (`captcha.siteKey`). Until that answer reports `capabilities.contactForm: true` and an http(s) address in `privacyNotice.url`, the form says that messages cannot be sent right now. The address becomes the "Privacy notice" link under the message. The fields appear only then. A later failure never loses the draft: "Try again" and reopening the dialog check once more and bring it back. Every message gets one `submissionId`, reused when the visitor sends it again, so the CRM stores it once. The fields are locked while a message is on its way; after a success the visitor can start another one. After a 429 the form waits for `Retry-After`, also when the captcha is renewed in the meantime;
- show the jackpots of the city pages only from `GET /api/public/v1/jackpots`; the build removes the amounts of the snapshot. The block is hidden until the CRM gives 1 to 10 complete rows, and again when it has none; an incomplete answer counts as no answer and changes nothing. The number in "TOP 5" follows the number of rows. They load at the same moments as the events below;
- fill the "Events <city>" and "Soon in …" lists from `GET /api/public/v1/events` when the page loads, without the items that are over: past their end time, or a day after their start when they have none, as in the CRM. A block without items is hidden, also when the CRM cannot be reached. A "Soon in …" item without an image, or whose image does not load, shows the brand mark in its place, on phones only its text. An open page does not change by itself. When a visitor returns to the tab after more than five minutes, the lists load once more, unless the keyboard focus is inside them; if that fails, what is there stays, without the items that are over. So a withdrawn event can stay on an open page until the visitor returns or reloads. Webflow has no such lists on the Mbeya page: the build adds both, copied from Arusha, hidden until they are filled.
- have a privacy notice at `/privacy` and `/zh/privacy`, linked in the footer. Its approved English text is in `overrides/privacy.html`; a changed text, also a proofread Chinese one, needs its new SHA-256 in `check.py` (the failing check prints it), and a new date there and in the text. The contact dialog links the address from the CRM; when that is our own `/privacy`, Chinese pages open `/zh/privacy`.

The browser code lives in `overrides/pc-live.js`. Texts that only production uses are in `i18n/zh-Hans.production.json` (not proofread yet).

To try the production build locally, `dev/local.py` serves it with clean URLs next to a stand-in for the CRM API. The stand-in answers with Cloudflare's Turnstile test key; its answers can be switched while it runs (see the file header):

```sh
python3 build.py /path/to/production-webflow --production --output /tmp/pc-site --crm-url http://127.0.0.1:8732 --careers-host 127.0.0.1
python3 dev/local.py /tmp/pc-site
```

### Test stand

`--test-stand` builds the same site for a test address: it uses the development CRM `https://premier-hr-crm-dev.vercel.app` for careers, contact and events, every page has `noindex`, and there is no sitemap. The careers module runs only on the hostnames given with `--careers-host`. The careers embed file and its hash are the same on both CRMs.

```sh
python3 build.py /path/to/production-webflow --test-stand --careers-host NAME.vercel.app
python3 check.py stand --test-stand
```

The output goes to `stand/`, which Git ignores. Vercel serves `site/`, so a stand deployed from Git needs its own branch with `--output site`. Never merge that branch: `check.py site --production` fails on a stand build. The development CRM must allow the stand's exact origin in `CRM_PUBLIC_ALLOWED_ORIGINS`, and its Turnstile widget must allow the hostname. Use the stable branch address of the Vercel project, not the address of a single deployment.

## Hosting

| Target | Configuration |
| --- | --- |
| GitHub Pages | Publish this repository's `main` branch from `/docs`. The preview uses a project path and includes `.nojekyll`. |
| Vercel | Import this repository as a separate project for the live site. `vercel.json` serves the production build in `site/` with extensionless routes. Use a Vercel preview deployment to check changes. |
| DigitalOcean | Serve the contents of `docs/` on the Droplet with Nginx. `deploy/nginx.conf` is an example for a service behind a TLS proxy. Set the production hostname at the proxy when the site is ready. |

Keep a staging URL for reviewing a specific revision. Promote the tested commit to production through a separate branch or release. Before switching the live domain, reconnect the CRM, implement the contact endpoint, connect the new CMS and analytics, verify the old URLs and sitemap, and test a synthetic application with an upload. Removing the preview notice by itself does not enable live services.
