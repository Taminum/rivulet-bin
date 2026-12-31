# Changelog

All notable changes to Rivulet Bin are documented in this file.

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
