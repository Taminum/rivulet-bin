<p align="center">
  <img src="docs/logo.svg" alt="Rivulet Bin" width="420">
</p>

Self-hosted pastebin and link shortener inspired by projects like dogbin and its forks.

## Features

- Create code pastes with syntax highlighting
- Render Markdown pages
- Turn a URL into a short link
- Edit published items with a private edit URL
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
