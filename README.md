<p align="center">
  <img src="docs/logo.svg" alt="Rivulet Bin" width="420">
</p>

Self-hosted pastebin and link shortener inspired by projects like dogbin and its forks.

## Features

- Create code pastes with syntax highlighting
- Render Markdown pages
- Turn a URL into a short link
- Edit published items with a private edit URL
- Installable PWA shell with a privacy-safe service worker for static assets
- English and Russian interface, per-account language preference
- Run locally on SQLite or in Docker with Postgres

## Quick Install

The project publishes a ready-to-run Docker image to GHCR:

- `ghcr.io/taminum/rivulet-bin:latest`

Docker Compose requires a `.env` file with a unique `SECRET_SALT`. Generate one and put it in `.env`:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Also change `POSTGRES_PASSWORD` in `.env`, then start the stack:

```bash
docker compose up -d
```

Compose starts the app with `ENVIRONMENT=production`. The app refuses to start if `SECRET_SALT` is empty or a known placeholder such as `change-me-in-production` or `change-me-before-production`.

Then open [http://localhost:15212](http://localhost:15212).

### Reverse proxy and production settings

- `FORWARDED_ALLOW_IPS` (Compose default `127.0.0.1`): comma-separated reverse proxy IPs/CIDRs trusted by Uvicorn for `X-Forwarded-Proto`/`X-Forwarded-For`. Set it to your proxy address when the proxy runs in another container; never use `*` on an untrusted network. Without it, every client behind a proxy shares one IP for rate limits and HTTPS detection.
- `PUBLIC_BASE_URL` (optional, e.g. `https://rivulet.example.com`): public origin for generated absolute links (success page, share links, history, search) and `Secure` cookie detection. Recommended in production behind a proxy; when unset the app validates the `Host` header syntax and rejects malformed values.
- `ENABLE_API_DOCS`: `/docs`, `/redoc` and `/openapi.json` are off when `ENVIRONMENT=production` by default; set `ENABLE_API_DOCS=1` to expose them deliberately.
- `ENABLE_TITLE_FETCH`: set to `0` to turn off automatic `<title>` fetching for short links; publishing a link still works and falls back to the host name.

Rate limits are in-memory per process, so run a single Uvicorn worker (the default in the Dockerfile and Compose). See [docs/security.md](docs/security.md) for the cookie/session policy, edit/delete/claim rights matrix, account deletion behavior and rate-limit table.

## Local run

Requires Python 3.11.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 15212
```

No `.env` file is required for local development: if `SECRET_SALT` is unset, the app generates an ephemeral random salt and logs a warning, so sessions reset on every restart. Set `SECRET_SALT` explicitly if you want sessions to survive restarts.

Then open [http://localhost:15212](http://localhost:15212).

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

CI runs the same suite on pushes and pull requests to `main` (`.github/workflows/tests.yml`).

## Profile backup and encrypted pastes

Account → Settings offers versioned JSON export and import for the profile.

- **Export v2** includes saved, shared and short-link pastes (content, title, tags, syntax, view mode, visibility, `is_url`, `is_encrypted`, stickers, wiki links, `expire_at`, `expire_after_views`, revisions), bookmarks, notes and interface settings (language, theme, code theme). Expired pastes are excluded; shared pastes are only included while you still have access to them.
- **What is not exported:** edit keys and decryption keys are never stored in the archive (edit keys are secrets; the AES-GCM key lives only in the URL `#key=` fragment and is unknown to the server), and view counts, last-viewed timestamps, ownership and collaborator memberships are not transferred. Restored items receive new edit keys; shared items become owner-less copies; encrypted pastes are restored as ciphertext and still require the original `#key=` fragment. The archive is therefore not a full recovery of secrets, and lost encryption keys cannot be recovered from it. The archive `manifest` lists these exclusions explicitly.
- **Import** accepts version 1 and version 2 archives (an archive without a version is treated as v1). The upload is read in bounded chunks with a 25 MB limit; at most 1000 items per section, 200 revisions per paste and 5000 revisions in total are accepted; content, note and revision lengths are checked against `MAX_CONTENT_SIZE`. Field types, modes, visibility, expiry, slugs and URLs are validated; invalid, expired or over-limit entries are skipped and counted. The import runs in a single transaction (in the worker threadpool) and either commits everything or changes nothing; corrupt archives return a controlled error page with HTTP 400.
- **Duplicates and conflicts:** re-importing skips items that already exist for you (same paste slug, bookmark URL, or note title and content). A slug owned by another user is imported under a fresh slug; an expired paste holding a slug is reclaimed. The account notice reports imported, skipped, duplicate and conflict counts.
- **Expiry and views:** `expire_at` and `expire_after_views` are restored, `view_count` starts at 0, and entries whose expiry is invalid or already in the past are skipped.
- **Encrypted pastes (zero-knowledge):** encryption/decryption happens in the browser with AES-GCM and a key carried only in the URL `#key=` fragment; the server receives ciphertext and never the key or plaintext in views, previews, exports, revisions or logs. On the edit page Save stays disabled until decryption succeeds; a missing or wrong key shows an error and never re-encrypts or overwrites the stored ciphertext. Keys kept in `sessionStorage` are scoped to one paste slug, verified against the ciphertext on the success page, and cleared when you leave the success page; the legacy global key is removed. Collaborative editing of an encrypted paste requires the full link containing `#key=`: each save replaces the stored ciphertext with the editor's re-encrypted version, there is no server-side merge, and concurrent edits overwrite each other. If the key is lost, the content cannot be recovered.

## PWA, service worker and offline behavior

The app ships a web manifest (`/static/manifest.json`), SVG plus PNG icons (192×192, 512×512 and a 512×512 maskable icon) and a service worker served from `/sw.js` with `Service-Worker-Allowed: /` and scope `/`.

- **What is cached:** only static assets under `/static/` (styles, scripts, vendor files, icons, manifest and the static offline notice) are precached into a versioned cache `rivulet-static-<asset-version>`. The version is derived from the SHA-256 of the static directory contents, so it is stable across workers and restarts and changes only when static files change; templates use the same value for `?v=` asset URLs.
- **Offline behavior:** static assets are served cache-first for the worker's own version; requests carrying a different `?v=` bypass the cache so a new deployment's HTML never receives the previous worker's scripts or styles. Page navigations are network-only and, when the network is unreachable, fall back to the static `/static/offline.html` notice. There is no full offline mode: creating, editing, searching, signing in and viewing pastes all require the network.
- **What is never cached or intercepted:** POST and other non-GET requests, cross-origin requests, and every non-navigation request outside `/static/` (including `/account`, export/import, `/edit/...`, `/revisions/...`, `/open/...`, `/raw/...`, `/preview`, `/sw.js` and API routes). Private, burn-after-read and other sensitive responses carry `Cache-Control: no-store` and are never stored by the service worker. Logout and account deletion leave no private pages in the cache because none are ever cached.
- **Upgrades and cleanup:** activation deletes old `rivulet-static-*` caches, and the page script unregisters the legacy `/static/sw.js` worker and clears legacy caches left by earlier versions. Static responses marked `no-store`, non-basic responses and range responses are not cached.

## Account profile, pagination and custom URLs

- The account page (`/account`) paginates saved, shared, short-link, bookmark and note lists at 24 items per page. Filtering by search query, tag, creation month, bookmark/note filters and page runs in SQL; tag counts, the calendar and content previews are computed only for the data actually shown. The "recent" block appears only on the first page without active filters. Switching pages or tags preserves the active filters, and invalid page numbers are clamped to the valid range.
- Custom slugs cannot use reserved top-level routes: `about`, `account`, `api`, `docs`, `edit`, `healthz`, `login`, `logout`, `open`, `openapi.json`, `preview`, `publish`, `raw`, `redoc`, `register`, `revisions`, `search`, `static`, `success`, `sw.js`, `toggle`. The error message explains the allowed characters (3–64 letters, digits, underscores, hyphens) and reserved routes.
- Legacy pastes created before these routes were reserved are never deleted or hidden: they remain readable at `/raw/{slug}` and the account page marks them with a warning linking to the raw view, editor and rename form. Renaming through the editor resolves the conflict.

## Localization

The interface is available in English (`en`) and Russian (`ru`), selected in Account → Settings and stored with the account preferences (or the language cookie for anonymous visitors). Both catalogs in `app/i18n.py` have the same keys, and server-rendered templates, flash/error messages, revision labels and client-side messages are translated; `tests/test_i18n.py` checks catalog parity, template key usage and client message coverage. `tests/test_pwa.py`, `tests/test_reserved_slugs.py` and `tests/test_account_profile.py` cover the PWA, slug and profile behavior.

## Manual QA

Automated tests cover the main regression scenarios; a few behaviors still worth checking by hand after touching expiry logic:

- **Burn-after-read / view-limited reveals** - create a paste with "Expires: after 1 view":
  - `GET /{slug}` shows the "Open material" confirmation page without the
    content and does not consume the view (HEAD, prefetch and link previews
    also never consume it or receive the content).
  - `POST /open/{slug}` from that page consumes the view atomically, sets a
    short-lived reveal grant cookie, and redirects to `/{slug}` which renders
    the content for that reading session.
  - During the grant window `/raw/{slug}` and `/raw/{slug}/pdf` work for the
    reader; before opening they return 403, and for another browser without
    the grant `/{slug}` returns 410 Gone and raw/PDF return 404.
  - Unlimited pastes skip the confirmation step and keep raw/PDF available as
    before. Sensitive responses carry `Cache-Control: no-store` and are not
    cached by the service worker.

## Docker Compose

Create `.env` from `.env.example` and fill in `SECRET_SALT` (see Quick Install), then:

```bash
docker compose up -d
```

This uses the published image from GHCR.

## Build From Source

If you want to build the image locally from the checked out source:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
```

Then open [http://localhost:15212](http://localhost:15212).

## Docker Image Publishing

The repository includes a GitHub Actions workflow that builds and publishes a multi-arch image to GHCR on every push to `main` and on tags like `v1.0.0`.

## Branding

You can rebrand the service with environment variables:

- `SITE_NAME`
- `SITE_TAGLINE`
- `SECRET_SALT` - required in production; must be a unique random value (generate with `python -c "import secrets; print(secrets.token_hex(32))"`). The app refuses to start with an empty or known placeholder value.
- `ENVIRONMENT` - set to `production` in Docker Compose; local runs default to `development`, where an unset `SECRET_SALT` falls back to an ephemeral random salt with a warning.
- `PUBLIC_BASE_URL` - optional absolute public http(s) URL used for generated links and Secure cookies.
- `ENABLE_API_DOCS` - `1` exposes `/docs`, `/redoc`, `/openapi.json` in production (disabled by default there).
- `ENABLE_TITLE_FETCH` - `0` disables outbound `<title>` fetching for new short links (enabled by default; bounded, SSRF-hardened and non-blocking for publication).
- `FORWARDED_ALLOW_IPS` - trusted reverse proxy addresses for Uvicorn's proxy-header handling (Compose default `127.0.0.1`).
- `DATABASE_URL`
- `MAX_CONTENT_SIZE`

Sessions are versioned server-side: logout, password change and account deletion revoke all previously issued session tokens. Upgrading from an older release signs existing browsers out once; see [docs/security.md](docs/security.md).
