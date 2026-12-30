<p align="center">
  <img src="docs/logo.svg" alt="Rivulet Bin" width="420">
</p>

Rivulet Bin is a self-hosted pastebin, Markdown notebook, link shortener and team workspace in one FastAPI application. After the RIVU-04 revitalization it is more than a paste page: it is a private workspace for code, documents, short links, bookmarks and notes, built with server-rendered Jinja2 pages, a local CodeMirror editor and a SQLite or PostgreSQL database — with no CDN, telemetry or external service required.

What makes it different:

- **Share deliberately** — `unlisted` by default (link-only, never listed in public search), explicit `public` (searchable) or `private` (owner and collaborators only). One-time and view-limited pastes (`burn`, 10/100 views, 1h/1d/1w/1m expiry) show an “Open material” confirmation page, consume a view atomically and grant a short-lived signed reveal for raw/PDF.
- **Encrypt in the browser** — zero-knowledge AES-GCM-256 pastes whose `#key=` fragment never reaches the server; views, previews, exports, revisions and logs see ciphertext only.
- **Keep documents alive** — secret edit links, owner/collaborator roles, revision snapshots with side-by-side diffs, checklists that record revisions, `[[wiki links]]` with backlinks, stickers and a private account workspace with versioned JSON import/export.
- **Run it anywhere** — one FastAPI app with SQLite locally or PostgreSQL 16 in Docker Compose, Alembic migrations, a non-root container with healthchecks, a multi-arch (`linux/amd64`, `linux/arm64`) GHCR image, PWA shell, EN/RU UI, dark/light/auto themes and Classic (default) / Workbench palettes.

## Screenshots

Captured from `main` at `8292509` with synthetic demo data; routes, viewports, themes and per-frame descriptions are listed in [`docs/screenshots/manifest.json`](docs/screenshots/manifest.json).

| | |
| --- | --- |
| ![Home — Classic light](docs/screenshots/01-home-classic-light.png) **Home / publish editor** — Classic light with a demo Markdown draft | ![Paste view — Markdown](docs/screenshots/02-view-markdown-classic-light.png) **Paste view** — checklist, code block, wiki links and stickers |
| ![Editor with live preview](docs/screenshots/03-edit-live-preview-classic-light.png) **Editor** — source with live server-sanitized Markdown preview | ![Account workspace](docs/screenshots/04-account-workspace-classic-light.png) **Account workspace** — Saved, Shared, Bookmarks, Notes, Short links, Settings |
| ![Revision diff](docs/screenshots/05-revisions-diff-classic-light.png) **Revisions** — side-by-side split diff with change statistics | ![One-time link confirmation](docs/screenshots/06-confirm-burn-classic-light.png) **One-time link** — confirmation before a view is consumed |
| ![Public search](docs/screenshots/07-search-classic-light.png) **Search** — public pastes only | ![Mobile view](docs/screenshots/08-view-mobile-classic-light.png) **Mobile** — 390×844 paste view with bottom action bar |
| ![Home — Classic dark](docs/screenshots/09-home-classic-dark.png) **Classic dark** — home in the dark theme | ![Home — Workbench light](docs/screenshots/10-home-workbench-light.png) **Workbench light** — alternative warm-orange palette |
| ![Home — Russian UI](docs/screenshots/11-home-ru-classic-light.png) **Русский интерфейс** — home in Russian | ![One-time link in Russian](docs/screenshots/12-confirm-burn-ru-classic-light.png) **Русский интерфейс** — localized confirmation and tagline |

## Features

- **Code, text, Markdown and short links** — 60+ syntax choices with server-side validation (Python AST, JSON Schema, YAML, SQL, tree-sitter for JS/TS/Bash/HTML/CSS), Pygments highlighting, syntax auto-detection and a local CodeMirror editor with live server-sanitized Markdown preview.
- **Short links** — URL publishing with optional bounded `<title>` fetching (`ENABLE_TITLE_FETCH`), validated to `http`/`https` only, SSRF-hardened (public IP pinning, redirect revalidation, 3 s / 64 KiB limits) and non-blocking for publication.
- **Visibility and lifetime** — `unlisted` by default (direct link only, not in public search), explicit `public` (listed in `/search`), `private` (owner/collaborators only); never, burn-after-read, 10/100 views, and 1h/1d/1w/1m expiry. One-time and view-limited pastes show an “Open material” confirmation before a view is atomically consumed, followed by a short-lived signed reveal grant for raw/PDF.
- **Raw and PDF** — `/raw/{slug}` and `/raw/{slug}/pdf` with the same access/expiry policy; PDF uses the bundled DejaVu Sans Unicode font, wraps long lines, paginates and handles Cyrillic/Unicode without external fonts.
- **Editing, history and collaboration** — secret edit links, owner/collaborator roles, revisions with snapshots and two-column diff, checklist toggling that records a revision, wiki links `[[slug]]` / `[[slug|label]]` with backlinks (outside code blocks), and stickers.
- **Private account workspace** — Saved, Shared, Bookmarks, Notes, Short links and Settings; SQL-backed filters, search, tags, calendar and pagination (24 items per page).
- **Versioned profile export/import** — JSON archive v2 (and v1 import) with transactional import, limits, duplicate/conflict reporting and explicit exclusions for secrets; encrypted pastes round-trip as ciphertext only.
- **Zero-knowledge encrypted pastes** — AES-GCM-256 in the browser; the key stays in the URL `#key=` fragment and never reaches the server. Save is disabled until decryption succeeds and a missing/wrong key never overwrites ciphertext.
- **Bilingual UI and themes** — English/Russian catalogs with parity checks, dark/light/auto themes, two palettes — Classic (default, original graphite/indigo palette and owl logo) and Workbench (warm orange B.2 palette) — switchable from the command palette or account settings, and selectable Pygments code themes.
- **Safe PWA shell** — installable manifest with PNG icons, service worker scoped to `/` that caches only versioned static assets and never caches private pages or pastes; no full offline mode is claimed.
- **Self-hosting** — SQLite locally or PostgreSQL 16 in Docker Compose; Alembic migrations, non-root container, healthchecks, multi-arch (`linux/amd64`, `linux/arm64`) GHCR image (`ghcr.io/taminum/rivulet-bin:latest`).

## Requirements

- **Python 3.11** for local runs and for the container (`Dockerfile` pins `python:3.11.13-slim-bookworm` by digest).
- Docker with Compose for the containerized stack, or a local Python 3.11 virtual environment.
- SQLite is built into Python; PostgreSQL 16 is used by the bundled Compose file.

## Quick Install (Docker Compose)

The project publishes a ready-to-run multi-arch image to GHCR (`ghcr.io/taminum/rivulet-bin:latest`, an OCI index for `linux/amd64` and `linux/arm64`). Docker Compose requires a `.env` file:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Put the generated value in `SECRET_SALT`, set a unique `POSTGRES_PASSWORD` (and `POSTGRES_USER` if you want a different role), and update the matching user/password in `DATABASE_URL` (URL-encode special characters), then start the stack:

```bash
docker compose up -d
```

The stack has two services:

- **`app`** pulls `ghcr.io/taminum/rivulet-bin:latest`, publishes `15212:15212`, reads `.env` via `env_file` and sets `ENVIRONMENT=production`, `ENABLE_API_DOCS=0` (override with `ENABLE_API_DOCS=1`), `ENABLE_TITLE_FETCH=1` and `FORWARDED_ALLOW_IPS` (default `127.0.0.1`) for Uvicorn `--proxy-headers`. If `SECRET_SALT` is empty, Compose refuses to start (`${SECRET_SALT:?}`); if it is a known placeholder such as `change-me-in-production` or `change-me-before-production`, the app fails closed at startup. Its healthcheck probes `http://127.0.0.1:15212/healthz` via Python’s `urllib`.
- **`db`** runs `postgres:16-alpine` with `POSTGRES_DB=rivulet`, `POSTGRES_USER`/`POSTGRES_PASSWORD` from `.env`, a named `postgres_data` volume and a `pg_isready` healthcheck. `app` waits for it with `depends_on: condition: service_healthy`; both services use `restart: unless-stopped`.

The app image’s entrypoint (`docker-entrypoint.sh`) runs `python -m alembic upgrade head` before Uvicorn starts. Check readiness with:

```bash
docker compose ps
curl -fsS http://localhost:15212/healthz
```

Open [http://localhost:15212](http://localhost:15212). To build the image locally from the checked-out source instead of pulling GHCR, use the dev overlay described under [Docker Compose and Building From Source](#docker-compose-and-building-from-source).

## Configuration

All settings are environment variables; `.env.example` is a safe template with placeholders only.

| Variable | Default | Notes |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Compose sets `production`. In production `SECRET_SALT` is mandatory and API docs are off unless explicitly enabled. |
| `SECRET_SALT` | unset | Signs session and reveal tokens. Must be a unique random value; empty/known placeholders fail startup. In development, if the variable is completely unset, an ephemeral random salt is generated with a warning (sessions reset on restart). A `.env` copied from `.env.example` with `SECRET_SALT=` empty fails until filled. |
| `DATABASE_URL` | `sqlite:///./pastebin.db` | SQLAlchemy URL. Compose reads it from `.env` (`postgresql+psycopg://...@db:5432/rivulet`); keep its user/password in sync with `POSTGRES_USER`/`POSTGRES_PASSWORD`. |
| `PUBLIC_BASE_URL` | unset | Optional absolute public origin, e.g. `https://rivulet.example.com` (scheme + host only, no path/credentials). Used for generated absolute links and `Secure` cookie detection behind a proxy. When unset, the `Host` header is validated and malformed hosts are rejected with 400. |
| `FORWARDED_ALLOW_IPS` | Compose: `127.0.0.1` | Trusted reverse-proxy IPs/CIDRs for Uvicorn `--proxy-headers` (`X-Forwarded-Proto`/`X-Forwarded-For`). Set it to the proxy address when the proxy is in another container; never use `*` on an untrusted network. Without it all clients share one rate-limit IP and HTTPS detection may be wrong. |
| `ENABLE_API_DOCS` | off in production, on in development | `1`/`0`; controls `/docs`, `/redoc`, `/openapi.json`. |
| `ENABLE_TITLE_FETCH` | `1` | `0` disables outbound `<title>` requests for new short links; links still publish and fall back to the host name. |
| `MAX_CONTENT_SIZE` | `200000` | Maximum characters of paste/note content (also enforced for imported content and revisions). |
| `SITE_NAME` | `Rivulet Bin` | Branding shown in the UI. |
| `SITE_TAGLINE` | built-in localized default (EN/RU) | Branding/meta description; set to override the localized default. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | from `.env` | Required by the Compose database service; use a unique password. |

Rate limits are in-memory per process, so run a **single Uvicorn worker** (the Dockerfile and Compose do). The full cookie/session policy, rights matrix, rate-limit table and title-fetch rules are in [docs/security.md](docs/security.md).

## Local Run

Requires Python 3.11.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install --require-hashes -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 15212
```

The schema is managed by Alembic; run `alembic upgrade head` before the first start and after pulling a new version. No `.env` file is required for local development: if `SECRET_SALT` is unset, the app generates an ephemeral random salt and logs a warning, so sessions reset on each restart. Set `SECRET_SALT` explicitly in the environment (or start Uvicorn with `--env-file .env`; `python-dotenv` is part of the runtime lock) if sessions should survive restarts. Plain `uvicorn app.main:app` does not read `.env` by itself.

Then open [http://localhost:15212](http://localhost:15212).

## Reproducible Dependencies and Tooling

- Runtime and development dependencies are locked with exact versions and SHA-256 hashes in `requirements.txt` and `requirements-dev.txt`; direct inputs live in `requirements.in` and `requirements-dev.in`.
- Regenerate locks (Python 3.11, universal resolution) with [uv](https://docs.astral.sh/uv/):

```bash
uv pip compile requirements.in --generate-hashes --universal --python-version 3.11 --output-file requirements.txt
uv pip compile requirements-dev.in --generate-hashes --universal --python-version 3.11 --output-file requirements-dev.txt
```

- Install reproducibly with `pip install --require-hashes -r requirements.txt` (runtime) or `-r requirements-dev.txt` (tests, lint, browser smoke, audit). The Dockerfile uses `--require-hashes` and a digest-pinned Python 3.11 base image.
- Replaced unmaintained libraries: `bleach` → `nh3` for server-side HTML sanitization (same tag/attribute/URL allow-lists, plus removal of `<script>`/`<style>` content) and `tree_sitter_languages` → `tree-sitter-language-pack` + `tree-sitter` for JS/TS/Bash/HTML/CSS validation. Both replacements are covered by the existing Markdown/security and syntax-detection tests.
- **Dependency audit:** run `python -m pip_audit -r requirements.txt` (and `-r requirements-dev.txt`). At the time of the RIVU-04 P2 audit the only remaining advisory is `pillow==13.0.0` / `CVE-2026-137940` (no fixed release published yet; `fpdf2` requires Pillow). The application only generates text PDFs and never calls Pillow `ImageMath` or processes untrusted images, so the affected code path is not reachable here; the dependency is pinned and CI reports the advisory non-blockingly until an upstream fix is available. `bleach` and `tree_sitter_languages` no longer appear in the locks.
- **Linting:** `ruff` is configured in `pyproject.toml` (`E4/E7/E9/F/W/B`, `B008` ignored for FastAPI dependency defaults). Run `ruff check app tests scripts migrations`; the CI runs it before Docker builds.
- **Vendored frontend assets:** CodeMirror 5 (MIT), Inter (SIL OFL 1.1) and DejaVu Sans (Bitstream Vera/DejaVu) ship under `app/static/vendor/`; Markdown is rendered server-side, so no client-side Markdown bundle is shipped (only `marked`’s MIT license file is kept for attribution). See `app/static/vendor/README.md`. The project's own license is intentionally not assigned by the engineering team; the repository owner decides it.

## Materials: Visibility, Expiry, Raw and PDF

- **Visibility:** `unlisted` is the default; anyone with the link can read it, but it is not listed in public search. `public` pastes appear in `/search` (title/content matching, wildcard-escaped, max 200-char query, 50 results). `private` pastes are readable only by the owner and collaborators; encrypted pastes are never listed in public search. Expired or burned materials are hidden from every read path (view, search, raw, PDF, revisions, wiki/backlinks, success, history).
- **Expiry:** `never`, `burn` (1 view), `views10`, `views100`, `1h`, `1d`, `1w`, `1m`. Cleanup is lazy on access plus a purge at startup and on search; expired rows are removed with their links/revisions, while a burned view-limited paste is retained for the short reveal-grant window so the reader can still use raw/PDF.
- **One-time / view-limited reading:** `GET /{slug}` renders an “Open material” confirmation without content, title or Open Graph metadata and does not consume a view; HEAD, prefetch and link previews do not consume either. `POST /open/{slug}` consumes one view atomically (`UPDATE ... WHERE view_count < expire_after_views` with retry on write conflicts) and sets a short-lived HMAC-signed reveal cookie. During that grant `/raw/{slug}` and `/raw/{slug}/pdf` work for the same reader; before opening they return 403 for limited pastes, and after the grant another browser gets 410/404. Unlimited pastes keep direct view and raw/PDF access. Sensitive responses send `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow` where applicable, and are never cached by the service worker.
- **PDF export:** `GET /raw/{slug}/pdf` is rate-limited (10/min per IP), uses DejaVu Sans for Cyrillic/Unicode, wraps long lines and paginates; empty content produces a valid one-page PDF and encrypted pastes show “Encrypted content” without ciphertext. Extreme glyphs outside the font coverage may render as replacement glyphs; failures return a controlled 422/501, not a 500. See [docs/pdf-export.md](docs/pdf-export.md).

## Editing, Revisions, Wiki Links and Stickers

- Publishing returns a secret edit link (`/edit/{slug}?key=...`). Logged-in owners and collaborators who open/edit with the edit key can use the editor and revision history; ownership is set only when a logged-in user publishes, and an edit key never transfers ownership. Delete rights are described in [docs/security.md](docs/security.md).
- Every create, editor save and checklist toggle writes a full revision snapshot in the same transaction (concurrent saves/toggles retry safely and revision numbers stay unique). Revision snapshots and diffs use the same sanitized Markdown renderer as paste views; wiki links are expanded only in text outside `<code>`/`<pre>`.
- Revision history is **not** truncated automatically. `MAX_CONTENT_SIZE` bounds each snapshot; retention/quota cleanup is intentionally manual and must be backed up first. Volume metrics are available with `python scripts/revision_metrics.py`; see [docs/revisions.md](docs/revisions.md).
- Stickers are short text notes (up to 20 per paste, 280 chars each) attached to non-encrypted pastes.

## Account Profile, Import/Export and Encrypted Pastes

Account → Settings offers versioned JSON export and import for the profile.

- **Export v2** includes saved, shared and short-link pastes (content, title, tags, syntax, view mode, visibility, `is_url`, `is_encrypted`, stickers, wiki links, `expire_at`, `expire_after_views`, revisions), bookmarks, notes and interface settings (language, theme, code theme). Expired pastes are excluded; shared pastes are included only while you still have access to them.
- **What is not exported:** edit keys and decryption keys are never stored in the archive (edit keys are secrets; the AES-GCM key lives only in the URL `#key=` fragment and is unknown to the server), and view counts, last-viewed timestamps, ownership and collaborator memberships are not transferred. Restored items receive new edit keys; shared items become owner-less copies; encrypted pastes are restored as ciphertext and still require the original `#key=` fragment. The archive is therefore not a full recovery of secrets, and lost encryption keys cannot be recovered from it. The archive `manifest` lists these exclusions explicitly.
- **Import limits and safety:** accepts version 1 and version 2 archives (missing version = v1). The upload is read in bounded chunks with a 25 MB limit; at most 1000 items per section, 200 revisions per paste and 5000 revisions in total are accepted; content, note and revision lengths are checked against `MAX_CONTENT_SIZE`. Field types, modes, visibility, expiry, slugs and URLs are validated; invalid, expired or over-limit entries are skipped and counted. Import runs in one transaction in the worker threadpool and either commits everything or changes nothing; corrupt archives return a controlled 400 error page.
- **Duplicates and conflicts:** re-importing skips items that already exist for you (same paste slug, bookmark URL, or note title and content). A slug owned by another user is imported under a fresh slug; an expired paste holding a slug is reclaimed. The account notice reports imported, skipped, duplicate and conflict counts.
- **Encrypted pastes (zero-knowledge):** encryption/decryption happens in the browser with AES-GCM and a key carried only in the URL `#key=` fragment; the server receives ciphertext and never the key or plaintext in views, previews, exports, revisions or logs. On the edit page Save stays disabled until decryption succeeds; a missing or wrong key shows an error and never re-encrypts or overwrites the stored ciphertext. Keys kept in `sessionStorage` are scoped to one paste slug, verified against the ciphertext on the success page, and cleared when you leave the success page; the legacy global key is removed. Collaborative editing of an encrypted paste requires the full link containing `#key=`: each save replaces the stored ciphertext with the editor's re-encrypted version, there is no server-side merge, and concurrent edits overwrite each other. If the key is lost, the content cannot be recovered.

## Sessions, Authentication and Security

- Session cookie `rivulet_session` is HMAC-SHA256 signed, `HttpOnly`, `SameSite=Lax`, and `Secure` when the request is HTTPS (directly, via a trusted proxy, or via `PUBLIC_BASE_URL`). Tokens include a per-login nonce plus the user's `session_version` and random `session_epoch`; logout (POST + CSRF), password change and account deletion revoke previously issued tokens. Upgrading from an older release signs existing browsers out once.
- CSRF uses a double-submit cookie (`csrf_token`, `SameSite=Strict`) validated with constant-time comparison on every state-changing POST; forms return a friendly error page (or JSON for API/JSON clients). The first visit from a clean browser can publish, register and log in without a refresh.
- Passwords use PBKDF2-HMAC-SHA256 (200,000 iterations, per-user random salt). Edit keys are compared in constant time; history entries live in an `HttpOnly` cookie scoped with the same `Secure` rule. Edit keys and `key=` query values are redacted from access logs.
- Security headers include a strict CSP (`script-src 'self'`, no `unsafe-inline` scripts; inline styles are allowed for Pygments/CodeMirror), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `frame-ancestors 'none'`. Markdown is sanitized server-side with `nh3`; the live preview posts to `/preview` and falls back to plain text on failure.
- Rate limits (login per IP and per username, registration, publish, edit, preview, detect-syntax, title fetch, search, PDF, import, password change, account deletion) are in-memory per process; see [docs/security.md](docs/security.md) for the table and the single-worker requirement. Stale keys are pruned; unknown usernames still run a dummy PBKDF2 verification.

## PWA, Service Worker and Offline Behavior

The app ships a web manifest (`/static/manifest.json`), SVG plus PNG icons (192×192, 512×512 and a 512×512 maskable icon) and a service worker served from `/sw.js` with `Service-Worker-Allowed: /` and scope `/`.

- **What is cached:** only static assets under `/static/` (styles, scripts, vendor files, icons, manifest and the static offline notice) are precached into a versioned cache `rivulet-static-<asset-version>`. The version is derived from the SHA-256 of the static directory contents, so it is stable across workers and restarts and changes only when static files change; templates use the same value for `?v=` asset URLs.
- **Offline behavior:** static assets are served cache-first for the worker's own version; requests carrying a different `?v=` bypass the cache so a new deployment's HTML never receives the previous worker's scripts or styles. Page navigations are network-only and, when the network is unreachable, fall back to the static `/static/offline.html` notice. There is no full offline mode: creating, editing, searching, signing in and viewing pastes all require the network.
- **What is never cached or intercepted:** POST and other non-GET requests, cross-origin requests, and every non-navigation request outside `/static/` (including `/account`, export/import, `/edit/...`, `/revisions/...`, `/open/...`, `/raw/...`, `/preview`, `/sw.js` and API routes). Private, burn-after-read and other sensitive responses carry `Cache-Control: no-store` and are never stored by the service worker. Logout and account deletion leave no private pages in the cache because none are ever cached.
- **Upgrades and cleanup:** activation deletes old `rivulet-static-*` caches, and the page script unregisters the legacy `/static/sw.js` worker and clears legacy caches left by earlier versions. Static responses marked `no-store`, non-basic responses and range responses are not cached.

## Account Profile, Pagination and Custom URLs

- The account page (`/account`) paginates saved, shared, short-link, bookmark and note lists at 24 items per page. Filtering by search query, tag, creation month, bookmark/note filters and page runs in SQL; tag counts, the calendar and content previews are computed only for the data actually shown. The “recent” block appears only on the first page without active filters. Switching pages or tags preserves the active filters, and invalid page numbers are clamped to the valid range.
- Custom slugs cannot use reserved top-level routes: `about`, `account`, `api`, `docs`, `edit`, `healthz`, `login`, `logout`, `open`, `openapi.json`, `preview`, `publish`, `raw`, `redoc`, `register`, `revisions`, `search`, `static`, `success`, `sw.js`, `toggle`. The error message explains the allowed characters (3–64 letters, digits, underscores, hyphens) and reserved routes.
- Legacy pastes created before these routes were reserved are never deleted or hidden: they remain readable at `/raw/{slug}` and the account page marks them with a warning linking to the raw view, editor and rename form. Renaming through the editor resolves the conflict.

## Database Migrations, Upgrades, Backup and Restore

Rivulet Bin uses [Alembic](https://alembic.sqlalchemy.org/) for versioned schema migrations. The application does not run handwritten `ALTER TABLE`/`UPDATE` statements or `create_all` on every start.

- `0001_baseline` is the baseline matching the current application models (all tables, columns, indexes and unique constraints). On an empty database it creates the full schema; on a pre-Alembic database it creates only missing tables.
- `0002_revitalization_schema` upgrades legacy installations in place: it adds `pastes.visibility` (existing rows become `unlisted`), `users.session_version`/`users.session_epoch`, normalizes boolean defaults to `FALSE`/`0` portably, converts legacy naive `expire_at` timestamps to UTC `TIMESTAMPTZ` on PostgreSQL, backfills missing `creator_id`/`last_editor_id` from `owner_id`, and preserves IDs, slugs, edit keys, revisions, links, stickers, notes and bookmarks. The legacy upgrade path was previously blocked on PostgreSQL by `BOOLEAN DEFAULT 0`.
- All timestamps are stored in UTC. PostgreSQL uses `TIMESTAMP WITH TIME ZONE` and the application sets the session timezone to UTC; SQLite stores naive UTC timestamps (SQLAlchemy convention), which the access/expiry logic treats as UTC. This keeps `expire_at` comparisons portable between SQLite and PostgreSQL.

### Fresh install and upgrades

```bash
# Empty database (SQLite or PostgreSQL; DATABASE_URL selects the target)
alembic upgrade head
```

Docker and Docker Compose run `python -m alembic upgrade head` automatically in `docker-entrypoint.sh` before starting Uvicorn. For local or non-Docker deployments run the command manually before starting the app. If the schema is missing, startup fails with a clear message telling you to run `alembic upgrade head`.

### Existing (pre-Alembic) installations

Back up the database first (see below), then run:

```bash
alembic upgrade head
```

The baseline detects existing tables and `0002_revitalization_schema` upgrades the legacy schema in place without losing data. If you prefer to mark the baseline explicitly before upgrading, the equivalent documented path is:

```bash
alembic stamp 0001_baseline
alembic upgrade head
```

An installation whose schema was already created from the current models can be marked as current with `alembic stamp head`; running `alembic upgrade head` directly is also safe and reconciles defaults/types. Re-running `alembic upgrade head` after a successful upgrade is a no-op (idempotent).

### Backup and restore

Take a backup before every upgrade and verify that you can restore it.

PostgreSQL:

```bash
# DATABASE_URL uses the SQLAlchemy scheme postgresql+psycopg://;
# libpq tools (pg_dump, pg_restore, psql) need postgresql://
PG_URL="${DATABASE_URL/postgresql+psycopg:/postgresql:}"

# backup (custom format); move the temporary file only after a successful dump
pg_dump --format=custom --no-owner --no-privileges --file=rivulet-backup.dump.tmp "$PG_URL" && mv rivulet-backup.dump.tmp rivulet-backup.dump

# restore into an empty database (use your own host/port/credentials)
createdb -h localhost -p 5432 -U postgres rivulet_restore
pg_restore --no-owner --no-privileges --dbname=postgresql://postgres:postgres@localhost:5432/rivulet_restore rivulet-backup.dump
```

When running the stack with Docker Compose, run `pg_dump` inside the database container so the container's own `POSTGRES_USER`/`POSTGRES_DB` environment is used:

```bash
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges' > rivulet-backup.dump.tmp && mv rivulet-backup.dump.tmp rivulet-backup.dump
```

To overwrite an existing database instead, use `pg_restore --clean --if-exists --no-owner --no-privileges --dbname=... rivulet-backup.dump`.

SQLite:

```bash
# stop the app first, then copy the database file (and -wal/-shm files if present)
cp pastebin.db pastebin-backup.db
# or, with sqlite3 installed:
sqlite3 pastebin.db ".backup 'pastebin-backup.db'"
```

Restore by putting the backup file back in place (or restoring the PostgreSQL dump) and starting the matching application version.

### Rollback

The recommended rollback is to restore the pre-migration backup and deploy the previous image/version. Alembic downgrades are also available for test/staging use but are destructive:

- `alembic downgrade 0001_baseline` removes `visibility`, `session_version` and `session_epoch` and reverts the added boolean defaults — the visibility and session data in those columns is lost.
- `alembic downgrade base` drops all application tables.

Never rely on a downgrade as a substitute for a backup. Do not run migrations against production data without a verified backup and owner approval.

## Maintenance

- **Health check:** `GET /healthz` returns `{"status":"ok"}`. Docker and Compose probe it via Python’s `urllib` (no extra tools in the image).
- **Expired material:** purged at startup and lazily when an expired paste is opened or `/search` runs. Burned view-limited rows are retained only for the reveal-grant TTL (the code constant `REVEAL_GRANT_TTL_SECONDS` in `app/security.py`, 600 s; not an environment variable) and then removed on the next cleanup.
- **Revision volume:** run `python scripts/revision_metrics.py` against `DATABASE_URL`; history is never auto-truncated. Any manual cleanup must follow the backup-and-confirm procedure in [docs/revisions.md](docs/revisions.md).
- **Upgrades:** back up first, run `alembic upgrade head`, verify `/healthz` and a few existing slugs, then deploy the matching app version. The Docker entrypoint migrates before Uvicorn starts; if the schema is missing or outdated, startup fails with a clear message.
- **Logs and keys:** access logs redact `key=` query values; never log `SECRET_SALT`, edit keys or decryption keys.

## Tests and QA

```bash
pip install --require-hashes -r requirements-dev.txt
ruff check app tests scripts migrations
pytest -q
```

- **SQLite suite:** by default `pytest` uses a temporary SQLite database. Node.js harnesses for encrypted editor, live preview/checklist and service-worker behavior run as part of the suite when `node` is available (`node tests/e2e_js_harness.mjs`, `node tests/editor_js_harness.mjs`, `node tests/sw_harness.mjs`).
- **PostgreSQL suite:** point `TEST_DATABASE_URL` at a disposable PostgreSQL 16 database; the role needs `CREATEDB` for migration/rehearsal tests. The CI `postgres` job also runs the legacy `f2acec5` rehearsal with synthetic data, `pg_dump` backups before/after `alembic upgrade head`, and `pg_restore` verification:

```bash
TEST_DATABASE_URL=postgresql+psycopg://rivulet:rivulet_test_password@localhost:5432/rivulet_test pytest -q -rs
```

- **Browser smoke (Playwright):** install Chromium once (`python -m playwright install chromium`) and run the critical UI flow (publish, view, checklist toggle, editor live preview and save, register/logout/login, zero console/CSP errors) against a temporary SQLite instance:

```bash
RUN_BROWSER_E2E=1 pytest -q tests/test_browser_smoke.py
```

Screenshots and `report.json` are written to `test-results/browser/` (override with `BROWSER_E2E_ARTIFACTS`); CI uploads them as the `browser-e2e-artifacts` artifact.
- **Dependency audit:** `python -m pip_audit -r requirements.txt` and `-r requirements-dev.txt` (see the Pillow note above). CI runs a non-blocking `dependency-audit` job and uploads both reports.
- **CI (`.github/workflows/tests.yml`):** `lint` (ruff), `pytest` (SQLite + Node harnesses), `postgres`, `browser-e2e` (artifacts), non-blocking `dependency-audit` (artifacts), `container-smoke` (build single-arch image, run against temporary SQLite, probe `/healthz` and `/`) and `docker` (multi-arch build; publishes to GHCR only on pushes to `main`/tags, PRs build without push). `docker` and `container-smoke` depend on the SQLite and PostgreSQL test jobs.
- **Manual QA:** after changing expiry/burn logic, verify the “Open material” flow described under [Materials](#materials-visibility-expiry-raw-and-pdf): confirmation page hides content and does not consume, `POST /open/{slug}` consumes once and enables raw/PDF during the grant, another browser gets 410/404 afterwards, and unlimited pastes still open directly.

## Docker Compose and Building From Source

Create `.env` from `.env.example` and fill in `SECRET_SALT` and `POSTGRES_PASSWORD` (see Quick Install), then:

```bash
docker compose up -d
```

This uses the published multi-arch image from GHCR (`ghcr.io/taminum/rivulet-bin:latest`). The `docker` CI job builds `linux/amd64` and `linux/arm64` and pushes `latest` plus a `sha-<short>` tag on pushes to `main`, and the version tag on `v*` tags; pull requests build without pushing.

`docker-compose.dev.yml` is a small overlay for local builds: it adds `build: .` (the repository root as build context) and overrides the image to `rivulet-bin:local` while keeping the rest of the stack unchanged. Combine it with the base file:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
```

Then open [http://localhost:15212](http://localhost:15212).

## Branding

You can rebrand the service with environment variables:

- `SITE_NAME`
- `SITE_TAGLINE`
- `SECRET_SALT` — required in production; must be a unique random value (generate with `python -c "import secrets; print(secrets.token_hex(32))"`). The app refuses to start with an empty or known placeholder value.
- `ENVIRONMENT` — set to `production` in Docker Compose (and as the default in the Dockerfile); local runs default to `development`, where a completely unset `SECRET_SALT` falls back to an ephemeral random salt with a warning.
- `PUBLIC_BASE_URL` — optional absolute public http(s) URL used for generated links and Secure cookies.
- `ENABLE_API_DOCS` — `1` exposes `/docs`, `/redoc`, `/openapi.json` in production (disabled by default there).
- `ENABLE_TITLE_FETCH` — `0` disables outbound `<title>` fetching for new short links (enabled by default; bounded, SSRF-hardened and non-blocking for publication).
- `FORWARDED_ALLOW_IPS` — trusted reverse proxy addresses for Uvicorn's proxy-header handling (Compose default `127.0.0.1`).
- `DATABASE_URL`
- `MAX_CONTENT_SIZE`

Sessions are versioned server-side: logout, password change and account deletion revoke all previously issued session tokens. Upgrading from an older release signs existing browsers out once; see [docs/security.md](docs/security.md).

## Known Limitations and Residual Debt

- `pillow==13.0.0` carries `CVE-2026-137940` with no fixed release available at the time of writing; it is a required dependency of `fpdf2` and is not exercised by this app’s text-only PDF export. Track upstream and update the lock when a fix ships.
- Rate limits are in-memory per process; run one Uvicorn worker as documented. Multi-worker deployments would multiply limits unless an external shared limiter is added.
- The service worker provides only a static asset cache and an offline notice; it does not implement offline paste creation/viewing, and private pages are never cached.
- Collaborative editing of encrypted pastes is last-write-wins without server-side merge because the server never sees plaintext; the full `#key=` link is required.
- PDF export renders text only (no syntax highlighting/Markdown layout); rare glyphs outside the bundled DejaVu Sans coverage fall back to replacement glyphs or an ASCII fallback.
- The project's own license is not assigned here; third-party vendor licenses are present under `app/static/vendor/`.
- The `dependency-audit` CI job is intentionally non-blocking while the Pillow advisory has no fix; its reports are uploaded as artifacts.
