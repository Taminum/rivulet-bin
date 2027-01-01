# Changelog

All notable changes to Rivulet Bin are documented in this file.

## [1.0.1] — 2027-01-01

### Added

- **One-command installer** — `install.sh` (Bash, Linux) creates a working Rivulet Bin + PostgreSQL 16 installation from the published GHCR image without `git clone`, Python or manual `.env` editing. It checks Docker, the Docker daemon, Compose v2, required utilities, the port and the target directory; prompts for the install directory, HTTP port and PostgreSQL password (hidden input; empty generates a strong random password; custom passwords are confirmed); generates a 64-hex `SECRET_SALT`; writes `.env` with mode `0600` and a URL-encoded `DATABASE_URL`; quotes secrets safely for Compose dotenv; validates `docker compose config`; waits for both services to become healthy and `/healthz` to return HTTP 200; supports `--dir`, `--port`, `--bind`, `--public-url`, `--version`, `--non-interactive`, `--password-stdin`, `--dry-run`, `--help`; never prints secrets and never overwrites, prunes or deletes existing data. Released as the `install.sh` asset together with `install.sh.sha256` for SHA-256 verification.
- **Russian README** — `README.ru.md` with a complete Russian description, Quick Start, screenshots, features, documentation and license; `README.md` and `README.ru.md` link to each other at the top (`English | Русский`).
- **README restructure** — both READMEs now start with Quick Start (requirements, one published command from the v1.0.1 release, interactive prompts, application URL, separate SHA-256 verification), followed by screenshots, features, documentation and license. Local Run, Python/venv/pip, source builds, the dev overlay and the configuration table were moved out of the landing page.
- **Documentation** — `docs/guide.md` updated for v1.0.1: one-command installer, manual Docker Compose with `.env.example` as the alternative (including Windows/macOS with Docker, no PowerShell installer), HTTPS and reverse proxy, stack management (`ps`/`logs`/`stop`/`start`/`down` without `-v`), data persistence with the named volume, `pg_dump`/volume backups and version upgrades (`docker compose pull && docker compose up -d`, migrations in the entrypoint).
- **GitHub topics** — repository topics added for the project stack and use cases.

### Upgrade notes

- Existing manual Docker Compose installations keep working; update the image tag to `ghcr.io/taminum/rivulet-bin:1.0.1` (or `:latest`) and run `docker compose pull && docker compose up -d`. The container entrypoint runs `alembic upgrade head` automatically.
- The one-command installer is new in this release; no data migration is required for existing installations.

## [1.0.0] — 2026-12-31

First versioned release: the RIVU-04 Revitalization program (P0/P1/P2 + UX B.2) is complete, independently audited and closed.

### Highlights

- **Visibility and lifetime** — `unlisted` by default (link-only, never in public search), explicit `public` or `private` (owner and collaborators); burn-after-read and 10/100-view limits with an "Open material" confirmation, atomic view consumption (SQLite and PostgreSQL) and a 600-second signed reveal grant for raw/PDF; 1h/1d/1w/1m expiry. Legacy pastes become `unlisted`.
- **Zero-knowledge encrypted pastes** — AES-GCM-256 in the browser; the key stays in the URL `#key=` fragment and never reaches the server (views, previews, exports, revisions and logs see ciphertext only).
- **Editing and history** — secret edit links, owner/collaborator roles, revision snapshots with side-by-side diff, checklist toggles that record revisions, `[[wiki links]]` with backlinks, stickers, live server-sanitized Markdown preview (`POST /preview`), 60+ syntaxes with validation and auto-detection, PDF export with bundled DejaVu Sans.
- **Account workspace** — Saved, Shared, Bookmarks, Notes, Short links and Settings; SQL-backed filters and pagination; versioned JSON export/import v2 (transactional, limits, conflict report).
- **UI** — UX B.2 "Refined Workbench" redesign; Classic (default, original graphite/indigo palette) and Workbench (warm orange) themes; dark/light/auto; EN/RU with parity checks; command palette; mobile layouts; safe PWA shell (static-only cache, offline notice).
- **Security** — strict URL validation and SSRF-hardened title fetch, CSP without inline scripts, CSRF double-submit, session versioning and invalidation, PBKDF2-HMAC-SHA256, rate limits, Swagger/OpenAPI off in production, HTML error pages for browsers and JSON for the API.
- **Engineering** — Alembic migrations (`0001_baseline` → `0002_revitalization_schema`) with PostgreSQL 16 rehearsal and backup/restore, SQLite/PostgreSQL parity, UTC timestamps, locked dependencies with hashes (`nh3`, `tree-sitter-language-pack`), ruff, pip-audit, 7-job CI (lint, pytest, postgres, browser-e2e, dependency-audit, container-smoke, docker), multi-arch image.

### Upgrade notes

- Run `alembic upgrade head` before starting the new version (the Docker entrypoint does it automatically). Pre-Alembic databases are upgraded in place; see [docs/revitalization/existing-db-rehearsal.md](docs/revitalization/existing-db-rehearsal.md) for the rehearsal on a copy of a real legacy database (backup → upgrade → restore → repeat).
- Existing sessions are signed out once (`session_version`/`session_epoch`).
- Legacy pastes become `unlisted`; nothing is added to public search automatically.
- Docker: `ghcr.io/taminum/rivulet-bin:1.0.0` (also `:1.0`, `:v1.0.0`, `:latest`), multi-arch `linux/amd64` + `linux/arm64`.

### Known limitations and residual risk

- `pillow==13.0.0` carries `CVE-2026-137940`; no fixed release is published as of 2026-12-31. It is a required dependency of `fpdf2` and the vulnerable `ImageMath` path is unreachable in this app (text-only PDF, PIL is not imported by the application). The residual risk is accepted by the project owner (D-18/D-19); the lock will be updated when a fix ships.
- Rate limits are in-memory per process (run a single Uvicorn worker); the service worker caches static assets only; collaborative editing of encrypted pastes is last-write-wins; PDF export is text-only. See "Known Limitations and Residual Debt" in [docs/guide.md](docs/guide.md).

### License

- GNU Affero General Public License v3.0 (AGPL-3.0) — see [LICENSE](LICENSE).
