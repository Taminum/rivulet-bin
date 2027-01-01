# Rivulet Bin — guide

Full reference for Rivulet Bin v1.0.1: features, configuration, visibility and expiry rules, editing and revisions,
import/export, sessions and security, PWA, database migrations and backup, tests and self-hosting details.
For a quick overview and screenshots see the [README](../README.md) or [README.ru.md](../README.ru.md).

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [One-Command Installer (Linux)](#one-command-installer-linux)
- [Manual Install (Docker Compose)](#manual-install-docker-compose)
- [HTTPS and Reverse Proxy](#https-and-reverse-proxy)
- [Configuration](#configuration)
- [Local Run](#local-run)
- [Reproducible Dependencies and Tooling](#reproducible-dependencies-and-tooling)
- [Materials: Visibility, Expiry, Raw and PDF](#materials-visibility-expiry-raw-and-pdf)
- [Editing, Revisions, Wiki Links and Stickers](#editing-revisions-wiki-links-and-stickers)
- [Account Profile, Import/Export and Encrypted Pastes](#account-profile-importexport-and-encrypted-pastes)
- [Sessions, Authentication and Security](#sessions-authentication-and-security)
- [PWA, Service Worker and Offline Behavior](#pwa-service-worker-and-offline-behavior)
- [Account Profile, Pagination and Custom URLs](#account-profile-pagination-and-custom-urls)
- [Database Migrations, Upgrades, Backup and Restore](#database-migrations-upgrades-backup-and-restore)
- [Maintenance](#maintenance)
- [Tests and QA](#tests-and-qa)
- [Docker Compose and Building From Source](#docker-compose-and-building-from-source)
- [Branding](#branding)
- [Known Limitations and Residual Debt](#known-limitations-and-residual-debt)

---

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

- **Linux host (`amd64` or `arm64`) with Docker and Docker Compose v2** for the one-command installer; no Python, git or Node is required on the host.
- **Python 3.11** for local runs and for the container (`Dockerfile` pins `python:3.11.13-slim-bookworm` by digest).
- Docker with Compose v2 for the containerized stack, or a local Python 3.11 virtual environment. On Windows and macOS use Docker Desktop with Compose v2 and the manual Compose path below.
- SQLite is built into Python; PostgreSQL 16 is used by the bundled Compose file and by the installer.

## One-Command Installer (Linux)

`install.sh` is the versioned Bash installer for Linux hosts (`amd64`/`arm64`) with Docker and Docker Compose v2. It creates a working Rivulet Bin installation with PostgreSQL 16 from the published GHCR image without `git clone`, Python or manual `.env` editing. Download it from the v1.0.1 GitHub Release over HTTPS and run it only if the download succeeds:

```bash
curl -fsSL -o rivulet-install.sh https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh && bash rivulet-install.sh
```

The release also publishes `install.sh.sha256`; to download and verify the script separately:

```bash
curl -fsSLO https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh
curl -fsSLO https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh.sha256
sha256sum -c install.sh.sha256
bash install.sh
```

Before changing anything the installer checks that Docker is in `PATH`, the Docker daemon is reachable, `docker compose version` works (Compose v2), the required shell utilities are available (`bash`, `od`, `tr`, `awk`, `sed`, `grep`, `mktemp`, `chmod`, `stat`, `id`, plus standard coreutils; `curl` is not required), the chosen port is free and the target directory is safe to use. It never installs packages and never uses `sudo`.

Interactive prompts (skipped with `--non-interactive`):

1. **Install directory** — Enter uses `./rivulet-bin`.
2. **HTTP port** — Enter uses `15212`.
3. **PostgreSQL password** — hidden input; Enter generates a strong random password (24 random bytes, 48 hex characters). A custom password is asked twice and must match. The PostgreSQL password is a database credential, not a Rivulet Bin account: register the application account in the web UI after the start. `SECRET_SALT` (64 hex characters) is always generated automatically from `/dev/urandom`.

Options:

| Option | Description |
| --- | --- |
| `--dir DIR` | Installation directory (default `./rivulet-bin`). |
| `--port PORT` | HTTP port published by the app (default `15212`). |
| `--bind ADDRESS` | Address to bind the HTTP port (default `127.0.0.1`, local only). `0.0.0.0` or a specific address prints a warning: use it only behind an HTTPS reverse proxy (see [HTTPS and Reverse Proxy](#https-and-reverse-proxy)). |
| `--public-url URL` | Explicit `PUBLIC_BASE_URL` for generated links and Secure cookies, e.g. `https://rivulet.example.com`. |
| `--version X.Y.Z` | Image version to deploy (default `1.0.1`, image `ghcr.io/taminum/rivulet-bin:X.Y.Z`). `--version` without a value prints the installer version. |
| `--non-interactive` | Do not ask questions; use flags/defaults (a random PostgreSQL password is generated). |
| `--password-stdin` | Read the PostgreSQL password from the first line of stdin (empty input generates a random password; implies `--non-interactive`). |
| `--dry-run` | Generate `.env` and `docker-compose.yml` and validate them with `docker compose config` without pulling images or starting containers. |
| `-h`, `--help` | Show help and exit. |

Generated files:

- **`.env`** (mode `0600`, secrets never printed): `SECRET_SALT`, `POSTGRES_USER=rivulet`, `POSTGRES_PASSWORD`, `DATABASE_URL=postgresql+psycopg://rivulet:<URL-encoded password>@db:5432/rivulet`, `RIVULET_VERSION`, `RIVULET_BIND`, `RIVULET_PORT`, `PUBLIC_BASE_URL`, `FORWARDED_ALLOW_IPS=127.0.0.1`, `ENABLE_API_DOCS=0`, `ENABLE_TITLE_FETCH=1`. Passwords with `@ : # $ % ! & = ? / +`, spaces, quotes, backslashes or backticks are percent-encoded in `DATABASE_URL` and safely quoted for Compose dotenv parsing.
- **`docker-compose.yml`** (marker `# Generated by Rivulet Bin install.sh`): top-level `name: rivulet-bin`, no fixed `container_name` (so it does not collide with existing containers), `app` with `ghcr.io/taminum/rivulet-bin:${RIVULET_VERSION}`, Uvicorn with `--proxy-headers`, `env_file: .env`, production settings, `${RIVULET_BIND:-127.0.0.1}:${RIVULET_PORT:-15212}:15212`, the `/healthz` healthcheck, `depends_on` on healthy `db` and `restart: unless-stopped`; `db` with `postgres:16-alpine`, `POSTGRES_DB=rivulet`, `POSTGRES_USER`/`POSTGRES_PASSWORD` from `.env`, named volume `postgres_data`, `pg_isready` healthcheck and no published database port.

After `docker compose pull` and `docker compose up -d` the installer waits until both containers are `healthy` and `GET /healthz` returns HTTP 200 (default timeout 180 seconds; override with `RIVULET_INSTALL_TIMEOUT`). Only then does it print the URL (`http://localhost:<port>` or `http://<bind>:<port>`), the installation directory, the version, the account-registration hint and a pointer to this guide. On failure it exits non-zero and prints diagnostics (`docker compose ps`, recent logs) with secrets redacted; generated files and containers are kept for inspection.

Re-running the installer on an existing installation (`.env` plus a `docker-compose.yml` with the marker) changes nothing: it keeps the existing password, `SECRET_SALT`, volume and data, prints how to check status, logs and update the stack, shows the current status/health check and exits 0. A non-empty directory that was not created by the installer is refused with an error and left untouched. The installer never runs `docker compose down -v`, never prunes Docker resources and never touches containers or volumes it did not create.

## Manual Install (Docker Compose)

The project publishes a ready-to-run multi-arch image to GHCR (`ghcr.io/taminum/rivulet-bin:latest`, plus version tags such as `1.0.1`; an OCI index for `linux/amd64` and `linux/arm64`). Manual Docker Compose with `.env.example` is the alternative to the installer and the supported path on Windows and macOS with Docker Desktop (no PowerShell installer is provided). Docker Compose requires a `.env` file:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Put the generated value in `SECRET_SALT`, set a unique `POSTGRES_PASSWORD` (and `POSTGRES_USER` if you want a different role), and update the matching user/password in `DATABASE_URL` (URL-encode special characters), then start the stack:

```bash
docker compose up -d
```

The stack has two services:

- **`app`** pulls `ghcr.io/taminum/rivulet-bin:latest` (pin a version tag in `docker-compose.yml` for reproducible deployments), publishes `15212:15212` on all interfaces by default, reads `.env` via `env_file` and sets `ENVIRONMENT=production`, `ENABLE_API_DOCS=0` (override with `ENABLE_API_DOCS=1`), `ENABLE_TITLE_FETCH=1` and `FORWARDED_ALLOW_IPS` (default `127.0.0.1`) for Uvicorn `--proxy-headers`. If `SECRET_SALT` is empty, Compose refuses to start (`${SECRET_SALT:?}`); if it is a known placeholder such as `change-me-in-production` or `change-me-before-production`, the app fails closed at startup. Its healthcheck probes `http://127.0.0.1:15212/healthz` via Python’s `urllib`.
- **`db`** runs `postgres:16-alpine` with `POSTGRES_DB=rivulet`, `POSTGRES_USER`/`POSTGRES_PASSWORD` from `.env`, a named `postgres_data` volume and a `pg_isready` healthcheck. `app` waits for it with `depends_on: condition: service_healthy`; both services use `restart: unless-stopped`. The database port is not published.

The app image’s entrypoint (`docker-entrypoint.sh`) runs `python -m alembic upgrade head` before Uvicorn starts. Check readiness with:

```bash
docker compose ps
curl -fsS http://localhost:15212/healthz
```

Open [http://localhost:15212](http://localhost:15212). To build the image locally from the checked-out source instead of pulling GHCR, use the dev overlay described under [Docker Compose and Building From Source](#docker-compose-and-building-from-source).

### Windows/macOS with Docker

There is no PowerShell or native Windows installer; the one-command installer is Linux/Bash only. On Windows and macOS with Docker Desktop and Compose v2, use the manual path above from a checkout or copy of `docker-compose.yml` and `.env.example`:

1. Create `.env` from `.env.example`.
2. Generate `SECRET_SALT` (for example with Python as shown above, or any random 64-hex value), set a unique `POSTGRES_PASSWORD` and update `DATABASE_URL` to match (URL-encode special characters).
3. Run `docker compose up -d` and open [http://localhost:15212](http://localhost:15212).

Docker Desktop publishes the port on `localhost`; keep the database port unpublished and put HTTPS in front for network access.

## HTTPS and Reverse Proxy

The installer binds to `127.0.0.1` by default, which is safe for local use. For network or public access, keep the app on loopback (or a private interface) and publish it through an HTTPS reverse proxy:

1. Set `PUBLIC_BASE_URL` to the public origin, for example `https://rivulet.example.com` (installer: `--public-url https://rivulet.example.com`). It must contain only scheme and host (optional port), with no path, query, fragment or credentials. Generated absolute links and `Secure` cookies rely on it.
2. Set `FORWARDED_ALLOW_IPS` to the reverse proxy address or CIDR (default `127.0.0.1` for a proxy on the same host; use the proxy container/network address when the proxy runs in another container). Never use `*` on an untrusted network.
3. Keep `ENABLE_API_DOCS=0` in production unless you explicitly need `/docs`, `/redoc` and `/openapi.json`.
4. If you change `.env` for the installer stack, apply it with `docker compose up -d` from the installation directory.

Caddy (automatic HTTPS):

```caddy
rivulet.example.com {
    reverse_proxy 127.0.0.1:15212
}
```

nginx (TLS certificate paths omitted):

```nginx
server {
    listen 443 ssl;
    server_name rivulet.example.com;

    location / {
        proxy_pass http://127.0.0.1:15212;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

If the reverse proxy runs in another container, attach it to the Compose network and proxy to `app:15212`; set `FORWARDED_ALLOW_IPS` to that network/proxy address. Using `--bind 0.0.0.0` or a specific non-loopback address without TLS exposes credentials and sessions in plaintext: the installer prints a warning for such binds, and the warning points back to this section.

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

Rate limits are in-memory per process, so run a **single Uvicorn worker** (the Dockerfile and Compose do). The full cookie/session policy, rights matrix, rate-limit table and title-fetch rules are in [docs/security.md](security.md).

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
- **PDF export:** `GET /raw/{slug}/pdf` is rate-limited (10/min per IP), uses DejaVu Sans for Cyrillic/Unicode, wraps long lines and paginates; empty content produces a valid one-page PDF and encrypted pastes show “Encrypted content” without ciphertext. Extreme glyphs outside the font coverage may render as replacement glyphs; failures return a controlled 422/501, not a 500. See [docs/pdf-export.md](pdf-export.md).

## Editing, Revisions, Wiki Links and Stickers

- Publishing returns a secret edit link (`/edit/{slug}?key=...`). Logged-in owners and collaborators who open/edit with the edit key can use the editor and revision history; ownership is set only when a logged-in user publishes, and an edit key never transfers ownership. Delete rights are described in [docs/security.md](security.md).
- Every create, editor save and checklist toggle writes a full revision snapshot in the same transaction (concurrent saves/toggles retry safely and revision numbers stay unique). Revision snapshots and diffs use the same sanitized Markdown renderer as paste views; wiki links are expanded only in text outside `<code>`/`<pre>`.
- Revision history is **not** truncated automatically. `MAX_CONTENT_SIZE` bounds each snapshot; retention/quota cleanup is intentionally manual and must be backed up first. Volume metrics are available with `python scripts/revision_metrics.py`; see [docs/revisions.md](revisions.md).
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
- Rate limits (login per IP and per username, registration, publish, edit, preview, detect-syntax, title fetch, search, PDF, import, password change, account deletion) are in-memory per process; see [docs/security.md](security.md) for the table and the single-worker requirement. Stale keys are pruned; unknown usernames still run a dummy PBKDF2 verification.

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

### Upgrading a Docker Compose installation

Back up the database first (see below), then update the image version and recreate the containers:

1. Change the image version:
   - **Installer-generated stack:** edit `RIVULET_VERSION` in `.env` (for example `1.0.1` → `1.0.2`). Re-running `install.sh` intentionally does not modify an existing installation; update `.env` explicitly.
   - **Manual stack:** change the `image:` tag in `docker-compose.yml` (for example `ghcr.io/taminum/rivulet-bin:1.0.2`).
2. Pull the new image and recreate the services:

```bash
docker compose pull && docker compose up -d
```

The entrypoint runs `alembic upgrade head` before Uvicorn starts, so schema migrations are applied automatically. Verify both services are healthy and the app responds:

```bash
docker compose ps
curl -fsS http://localhost:15212/healthz
```

If anything fails, inspect `docker compose logs --tail=100 app db`, restore the pre-upgrade backup if needed and start the previous image version. Do not downgrade schema migrations without a verified backup.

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

### Data persistence and volume backup

PostgreSQL data lives in the named Docker volume `postgres_data`. With the installer-generated Compose file (top-level `name: rivulet-bin`) Docker creates the volume as `rivulet-bin_postgres_data`; a manual repository checkout uses `<project>_postgres_data` where `<project>` defaults to the checkout directory name. Confirm the exact name with `docker volume ls`.

The volume survives `docker compose stop`, `docker compose down`, container recreation and version upgrades. Never run `docker compose down -v` or `docker volume rm` unless you intentionally want to delete all pastes, accounts and settings. Never publish the database port; the installer does not publish it.

For a consistent backup while the stack is running, use the `pg_dump` command shown above (`docker compose exec -T db sh -c 'pg_dump ...' > rivulet-backup.dump`). For an offline volume snapshot, stop the stack first and copy the volume with a temporary container:

```bash
docker compose stop app db
mkdir -p backups
docker run --rm -v rivulet-bin_postgres_data:/data:ro -v "$PWD/backups:/backup" alpine \
  tar czf /backup/postgres_data.tgz -C /data .
docker compose start app db
```

Replace `rivulet-bin_postgres_data` with the volume name reported by `docker volume ls` if your project name differs. To restore a volume snapshot, stop the stack, extract the archive into a new volume mounted at `/var/lib/postgresql/data` (or restore the `pg_dump` archive into a fresh database) and start the matching application version. Verify the restored data before deleting any backup.

### Stack management

Run these commands from the installation directory (for the installer, `./rivulet-bin` by default):

```bash
docker compose ps                    # container status and health
docker compose logs -f app           # follow application logs
docker compose logs --tail=100 app db
docker compose stop                  # stop containers, keep containers and data
docker compose start                 # start stopped containers
docker compose restart app           # restart the application container
docker compose down                  # remove containers and network, keep the named volume and data
```

Never use `docker compose down -v` unless you want to delete the database volume. `docker compose config` resolves secrets from `.env`; do not paste its output into issues or chat. To validate a generated configuration without printing it, use `docker compose config --quiet` (or let `install.sh --dry-run` validate it).

### Rollback

The recommended rollback is to restore the pre-migration backup and deploy the previous image/version. Alembic downgrades are also available for test/staging use but are destructive:

- `alembic downgrade 0001_baseline` removes `visibility`, `session_version` and `session_epoch` and reverts the added boolean defaults — the visibility and session data in those columns is lost.
- `alembic downgrade base` drops all application tables.

Never rely on a downgrade as a substitute for a backup. Do not run migrations against production data without a verified backup and owner approval.

## Maintenance

- **Health check:** `GET /healthz` returns `{"status":"ok"}`. Docker and Compose probe it via Python’s `urllib` (no extra tools in the image).
- **Expired material:** purged at startup and lazily when an expired paste is opened or `/search` runs. Burned view-limited rows are retained only for the reveal-grant TTL (the code constant `REVEAL_GRANT_TTL_SECONDS` in `app/security.py`, 600 s; not an environment variable) and then removed on the next cleanup.
- **Revision volume:** run `python scripts/revision_metrics.py` against `DATABASE_URL`; history is never auto-truncated. Any manual cleanup must follow the backup-and-confirm procedure in [docs/revisions.md](revisions.md).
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

The repository’s `docker-compose.yml` is the manual/development stack: it uses `ghcr.io/taminum/rivulet-bin:latest`, fixed container names (`rivulet-app`, `rivulet-db`) and publishes `15212:15212`. The installer writes its own `docker-compose.yml` with top-level `name: rivulet-bin`, a versioned image and no fixed container names, so it can coexist with the manual stack. To use the repository compose file, create `.env` from `.env.example` and fill in `SECRET_SALT` and `POSTGRES_PASSWORD` (see [Manual Install](#manual-install-docker-compose)), then:

```bash
docker compose up -d
```

This uses the published multi-arch image from GHCR (`ghcr.io/taminum/rivulet-bin:latest`; version tags such as `1.0.1` are also published). The `docker` CI job builds `linux/amd64` and `linux/arm64` and pushes `latest` plus a `sha-<short>` tag on pushes to `main`, and the version tag on `v*` tags; pull requests build without pushing.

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

Sessions are versioned server-side: logout, password change and account deletion revoke all previously issued session tokens. Upgrading from an older release signs existing browsers out once; see [docs/security.md](security.md).

## Known Limitations and Residual Debt

- `pillow==13.0.0` carries `CVE-2026-137940` with no fixed release available at the time of writing; it is a required dependency of `fpdf2` and is not exercised by this app’s text-only PDF export. Track upstream and update the lock when a fix ships.
- Rate limits are in-memory per process; run one Uvicorn worker as documented. Multi-worker deployments would multiply limits unless an external shared limiter is added.
- The service worker provides only a static asset cache and an offline notice; it does not implement offline paste creation/viewing, and private pages are never cached.
- Collaborative editing of encrypted pastes is last-write-wins without server-side merge because the server never sees plaintext; the full `#key=` link is required.
- PDF export renders text only (no syntax highlighting/Markdown layout); rare glyphs outside the bundled DejaVu Sans coverage fall back to replacement glyphs or an ASCII fallback.
- The project is licensed under the GNU Affero General Public License v3.0 (AGPL-3.0); see [LICENSE](../LICENSE). Third-party vendor licenses are present under `app/static/vendor/`.
- The `dependency-audit` CI job is intentionally non-blocking while the Pillow advisory has no fix; its reports are uploaded as artifacts.
