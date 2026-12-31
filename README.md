<p align="center">
  <img src="docs/logo.svg" alt="Rivulet Bin" width="420">
</p>

Rivulet Bin is a self-hosted pastebin, Markdown notebook, link shortener and team workspace in one FastAPI application: server-rendered Jinja2 pages, a local CodeMirror editor and SQLite or PostgreSQL — with no CDN, telemetry or external service required.

What makes it different:

- **Share deliberately** — `unlisted` by default (link-only, never listed in public search), explicit `public` (searchable) or `private` (owner and collaborators only). One-time and view-limited pastes (`burn`, 10/100 views, 1h/1d/1w/1m expiry) show an “Open material” confirmation page, consume a view atomically and grant a short-lived signed reveal for raw/PDF.
- **Encrypt in the browser** — zero-knowledge AES-GCM-256 pastes whose `#key=` fragment never reaches the server; views, previews, exports, revisions and logs see ciphertext only.
- **Keep documents alive** — secret edit links, owner/collaborator roles, revision snapshots with side-by-side diffs, checklists that record revisions, `[[wiki links]]` with backlinks, stickers and a private account workspace with versioned JSON import/export.
- **Run it anywhere** — one FastAPI app with SQLite locally or PostgreSQL 16 in Docker Compose, Alembic migrations, a non-root container with healthchecks, a multi-arch (`linux/amd64`, `linux/arm64`) GHCR image, PWA shell, EN/RU UI, dark/light/auto themes and Classic (default) / Workbench palettes.

## Screenshots

Captured from `main` (v1.0.0) with synthetic demo data; routes, viewports, themes and per-frame descriptions are listed in [`docs/screenshots/manifest.json`](docs/screenshots/manifest.json).

| | |
| --- | --- |
| ![Home — Classic light](docs/screenshots/01-home-classic-light.png) **Home / publish editor** — Classic light with a demo Markdown draft | ![Paste view — Markdown](docs/screenshots/02-view-markdown-classic-light.png) **Paste view** — checklist, code block, wiki links and stickers |
| ![Editor with live preview](docs/screenshots/03-edit-live-preview-classic-light.png) **Editor** — source with live server-sanitized Markdown preview | ![Account workspace](docs/screenshots/04-account-workspace-classic-light.png) **Account workspace** — Saved, Shared, Bookmarks, Notes, Short links, Settings |
| ![Revision diff](docs/screenshots/05-revisions-diff-classic-light.png) **Revisions** — side-by-side split diff with change statistics | ![One-time link confirmation](docs/screenshots/06-confirm-burn-classic-light.png) **One-time link** — confirmation before a view is consumed |
| ![Public search](docs/screenshots/07-search-classic-light.png) **Search** — public pastes only | ![Mobile view](docs/screenshots/08-view-mobile-classic-light.png) **Mobile** — 390×844 paste view with bottom action bar |
| ![Home — Classic dark](docs/screenshots/09-home-classic-dark.png) **Classic dark** — home in the dark theme | ![Home — Workbench light](docs/screenshots/10-home-workbench-light.png) **Workbench light** — alternative warm-orange palette |
| ![Home — Russian UI](docs/screenshots/11-home-ru-classic-light.png) **Русский интерфейс** — home in Russian | ![One-time link in Russian](docs/screenshots/12-confirm-burn-ru-classic-light.png) **Русский интерфейс** — localized confirmation and tagline |

## Quick start (Docker Compose)

The project publishes a multi-arch image to GHCR: `ghcr.io/taminum/rivulet-bin:1.0.0` (also `:1.0`, `:latest`).

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # put the value into SECRET_SALT
# set a unique POSTGRES_PASSWORD and keep DATABASE_URL in sync with it
docker compose up -d
curl -fsS http://localhost:15212/healthz
```

Open [http://localhost:15212](http://localhost:15212). The `app` container waits for the PostgreSQL 16 healthcheck, runs `alembic upgrade head` in its entrypoint and starts Uvicorn. `SECRET_SALT` is mandatory in production and known placeholders fail closed. To build from source instead of pulling GHCR, add the dev overlay: `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d`.

## Local run

Requires Python 3.11.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   Linux/macOS: source .venv/bin/activate
pip install --require-hashes -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 15212
```

Open [http://localhost:15212](http://localhost:15212). The schema is managed by Alembic: run `alembic upgrade head` before the first start and after pulling a new version.

## Configuration

Everything is configured through environment variables; `.env.example` is a safe template with placeholders only. The key ones: `SECRET_SALT` (required in production), `DATABASE_URL`, `PUBLIC_BASE_URL`, `FORWARDED_ALLOW_IPS`, `ENABLE_API_DOCS`, `ENABLE_TITLE_FETCH`, `SITE_NAME`, `SITE_TAGLINE`. Full table: [Configuration](docs/guide.md#configuration); security policy: [docs/security.md](docs/security.md).

## Documentation

- [docs/guide.md](docs/guide.md) — full guide: features, configuration, visibility and expiry, revisions, import/export, PWA, migrations and backup, tests, self-hosting.
- [docs/security.md](docs/security.md) — sessions, CSRF, rights matrix, rate limits, title-fetch rules.
- [docs/revisions.md](docs/revisions.md) and [docs/pdf-export.md](docs/pdf-export.md) — revision retention and PDF export details.
- [docs/screenshots/manifest.json](docs/screenshots/manifest.json) — routes, viewports and descriptions for every screenshot.
- [CHANGELOG.md](CHANGELOG.md) — release notes; [docs/revitalization/](docs/revitalization/) — RIVU-04 program handoff, decisions and audit trail.

## License

GNU Affero General Public License v3.0 (AGPL-3.0) — see [LICENSE](LICENSE). Vendored third-party assets keep their own licenses ([app/static/vendor/README.md](app/static/vendor/README.md)).
