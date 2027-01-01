English | [Русский](README.ru.md)

<p align="center">
  <img src="docs/logo.svg" alt="Rivulet Bin" width="420">
</p>

Self-hosted service for sharing code, Markdown and links — with encryption, edit history and collaborative editing.

## Quick Start

Requirements: a Linux host (`amd64` or `arm64`) with Docker and Docker Compose v2. No git clone, Python or manual `.env` editing is needed.

Download the versioned installer from the v1.0.1 release over HTTPS and run it only if the download succeeds:

```bash
curl -fsSL -o rivulet-install.sh https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh && bash rivulet-install.sh
```

The installer asks for:

- the installation directory (Enter = `./rivulet-bin`);
- the HTTP port (Enter = `15212`);
- the PostgreSQL password with hidden input (Enter = generate a strong random password). The PostgreSQL password is a database credential, not a Rivulet Bin account — create your account in the web UI after the start. `SECRET_SALT` is generated automatically.

When both containers are healthy and `/healthz` returns HTTP 200, open [http://localhost:15212](http://localhost:15212) (or the port you chose). The default bind is `127.0.0.1` (local only); to expose the service, use `--bind 0.0.0.0` or an address only behind an HTTPS reverse proxy and set `--public-url` — see [HTTPS and reverse proxy](docs/guide.md#https-and-reverse-proxy). Run `bash rivulet-install.sh --help` for all options (`--dir`, `--port`, `--bind`, `--public-url`, `--version`, `--non-interactive`, `--password-stdin`, `--dry-run`). Re-running the installer on an existing installation changes nothing and shows how to check status, logs and updates.

Verify the download separately with SHA-256:

```bash
curl -fsSLO https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh
curl -fsSLO https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh.sha256
sha256sum -c install.sh.sha256
bash install.sh
```

Manual Docker Compose installation (including Windows/macOS with Docker), HTTPS/reverse proxy, backup, upgrades and development instructions are in [docs/guide.md](docs/guide.md). The one-command installer is Linux/Bash only; no PowerShell installer is provided.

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

## Features

- **Share deliberately** — `unlisted` by default (link-only, never listed in public search), explicit `public` (searchable) or `private` (owner and collaborators only). One-time and view-limited pastes (`burn`, 10/100 views, 1h/1d/1w/1m expiry) show an “Open material” confirmation page, consume a view atomically and grant a short-lived signed reveal for raw/PDF.
- **Encrypt in the browser** — zero-knowledge AES-GCM-256 pastes whose `#key=` fragment never reaches the server; views, previews, exports, revisions and logs see ciphertext only.
- **Keep documents alive** — secret edit links, owner/collaborator roles, revision snapshots with side-by-side diffs, checklists that record revisions, `[[wiki links]]` with backlinks, stickers and a private account workspace with versioned JSON import/export.
- **Run it anywhere** — one FastAPI app with SQLite locally or PostgreSQL 16 in Docker Compose, Alembic migrations, a non-root container with healthchecks, a multi-arch (`linux/amd64`, `linux/arm64`) GHCR image, PWA shell, EN/RU UI, dark/light/auto themes and Classic (default) / Workbench palettes.

## Documentation

- [docs/guide.md](docs/guide.md) — full guide: one-command installer, manual Docker Compose and `.env.example`, configuration, HTTPS/reverse proxy, stack management, backup and upgrades, features, tests, self-hosting.
- [docs/security.md](docs/security.md) — sessions, CSRF, rights matrix, rate limits, title-fetch rules.
- [docs/revisions.md](docs/revisions.md) and [docs/pdf-export.md](docs/pdf-export.md) — revision retention and PDF export details.
- [docs/screenshots/manifest.json](docs/screenshots/manifest.json) — routes, viewports and descriptions for every screenshot.
- [CHANGELOG.md](CHANGELOG.md) — release notes; [docs/revitalization/](docs/revitalization/) — RIVU-04 program handoff, decisions and audit trail.

## License

GNU Affero General Public License v3.0 (AGPL-3.0) — see [LICENSE](LICENSE). Vendored third-party assets keep their own licenses ([app/static/vendor/README.md](app/static/vendor/README.md)).
