# Security model and operational notes

This document records the trust boundaries, cookie/session policy, material
rights matrix and rate limits implemented by Rivulet Bin. It is written for
self-hosters who deploy the app behind a reverse proxy.

## Reverse proxy and trust boundaries

- The app trusts `X-Forwarded-Proto` and `X-Forwarded-For` only when Uvicorn is
  started with `--proxy-headers` **and** `--forwarded-allow-ips` is set to the
  reverse proxy address (or a narrow list/CIDR of proxy addresses). The bundled
  `docker-compose.yml` passes `${FORWARDED_ALLOW_IPS:-127.0.0.1}`. Never set it
  to `*` on an untrusted network.
- `request.client.host` (after Uvicorn's trusted-proxy handling) is the source
  for rate-limit keys and `request.url.scheme` (after the same handling) is the
  source for the `Secure` cookie flag. The application does not read
  `X-Forwarded-*` headers directly.
- `PUBLIC_BASE_URL` (optional, e.g. `https://rivulet.example.com`) fixes the
  public origin used for generated absolute links (success page, account share
  links, recent history, search results) and forces the public scheme for
  `Secure` cookies and absolute URLs. When set, the app ignores the incoming
  `Host` header for link generation. When unset, the app validates the `Host`
  header syntax and rejects malformed values with `400`; for production behind
  a proxy, set `PUBLIC_BASE_URL` so a spoofed but syntactically valid `Host`
  cannot influence generated links. Redirects issued by the app are
  root-relative paths, not absolute URLs.
- Swagger/ReDoc/OpenAPI (`/docs`, `/redoc`, `/openapi.json`) are disabled when
  `ENVIRONMENT=production` by default. Set `ENABLE_API_DOCS=1` to expose them
  explicitly. In development they are enabled unless `ENABLE_API_DOCS=0`.

## Sessions, CSRF and cookies

Session cookie `rivulet_session` is an HMAC-SHA256-signed token containing
`user_id`, `issued_at`, the user's `session_version`, the account's random
`session_epoch`, and a per-login random nonce. Tokens are unique per login.
The server rejects a token whose `session_version` or `session_epoch` no
longer matches the user row. The random `session_epoch` is created with each
account (and backfilled for existing rows by Alembic migration
`0002_revitalization_schema`), so a cookie from a deleted account cannot
authenticate a newly registered account even when SQLite reuses the deleted
numeric `user_id`.

- **Logout** is `POST /logout` with a CSRF token. It increments
  `session_version` atomically in the database (`UPDATE ... SET
  session_version = session_version + 1 RETURNING session_version`), which
  invalidates every token issued before the logout (all devices), and clears
  the auth and history cookies.
- **Password change** (`POST /account/settings/password`) verifies the current
  password, atomically increments `session_version` (invalidating every old
  token) and issues a fresh cookie with the returned version for the current
  browser. Concurrent logouts/password changes cannot roll the version
  backward.
- **Account deletion** (`POST /account/settings/delete`) requires the current
  password and an explicit confirmation checkbox, deletes the user and all
  owned pastes/bookmarks/notes, removes the user's collaborator memberships and
  clears `creator_id`/`last_editor_id`/revision `editor_id` references on
  remaining pastes, then clears the auth and history cookies.
- **Upgrade note:** session tokens issued by versions before this change used a
  different payload format and are intentionally invalid. Users are signed out
  once after upgrading and need to log in again.
- **CSRF:** double-submit cookie `csrf_token` (`SameSite=Strict`, `Secure` on
  HTTPS). Failed CSRF checks on browser forms render an explanatory HTML page
  with status 403; JSON/API requests receive a JSON error.
- **Secure flag:** all sensitive cookies (`rivulet_session`,
  `rivulet_history`, `rivulet_lang`, `rivulet_theme`, `csrf_token`) use
  `Secure` when the request scheme is `https` (via the trusted proxy
  configuration above or `PUBLIC_BASE_URL`). `SameSite=Lax` for session,
  history and preference cookies; `HttpOnly` for session and history cookies.
- **Edit keys:** edit keys appear in edit URLs and the `success` page by design
  (they are the edit capability). The application never writes them to its own
  logs, redacts `key=` query parameters in Uvicorn's access log, and sends
  `Referrer-Policy: no-referrer` so edit URLs do not leak through `Referer`
  headers. Reverse proxies should also avoid logging query strings or redact
  `key=` parameters. For anonymous authors the recent-history cookie stores
  `{slug, key}` entries so the browser can reopen its edit links; the cookie is
  `HttpOnly`, `Secure` on HTTPS, `SameSite=Lax`, bounded to 20 entries and
  cleared on logout and account deletion.

## Material rights matrix (`edit` / `delete` / `claim`)

| Actor | Edit & revisions | Delete | Ownership / claim |
| --- | --- | --- | --- |
| Owner (`owner_id == user`) | Yes (session) | Yes (account page) | Set only when a logged-in user publishes the paste |
| Collaborator (logged-in user who opened/edited with the edit key) | Yes (session) | Yes if the paste has no owner; no for someone else's owned paste | Never becomes owner; appears under Shared |
| Holder of the edit key (anonymous or any user) | Yes with `?key=` / `key` form field | Yes via `POST /edit/{slug}/delete` with CSRF + valid key | Does not claim ownership |
| Anyone else | No (403) | No (403) | — |

Editing an anonymous paste (`owner_id IS NULL`) while logged in attaches the
user as a collaborator and never writes `owner_id`. There is no implicit
"claim" action; ownership is only assigned at creation time. Edit keys are
compared with `hmac.compare_digest`.

The delete button for a key holder is on the edit page and posts to
`POST /edit/{slug}/delete` with the CSRF token and key; owner/collaborator
deletion from the account page is unchanged.

## Account deletion: fate of materials

- Owned pastes (with their revisions, stickers, links and collaborator rows),
  bookmarks and notes are deleted.
- Pastes owned by other people where the deleted user was a collaborator stay
  with their owners; the collaborator row is removed and the deleted user's
  name is removed from `last_editor_id` / revision `editor_id`.
- Anonymous pastes where the deleted user was only a collaborator stay
  ownerless and remain editable by their edit-key holders.
- Active sessions become invalid because the user row no longer exists; the
  current browser's auth and history cookies are cleared.

## One-time and view-limited reveals

- For pastes with `expire_after_views` (one-time and limited views) `GET /{slug}`
  renders a confirmation page ("Open material") without the title, content,
  URL or metadata. HEAD, prefetch and messenger link previews therefore never
  consume a view or receive the content; the response is `no-store` and
  `noindex, nofollow`.
- `POST /open/{slug}` (CSRF-protected) consumes one view with a single
  conditional `UPDATE pastes SET view_count = view_count + 1, last_viewed_at = ...
  WHERE id = ? AND (expire_at IS NULL OR expire_at > now) AND
  (expire_after_views IS NULL OR view_count < expire_after_views)` and checks
  the affected row count. On SQLite and PostgreSQL exactly one concurrent
  reader wins a one-time paste; the rest get 410 Gone.
- The winner receives a short-lived (600 s / 10 minutes) signed reveal cookie
  `rivulet_reveal_<paste_id>` (HMAC-SHA256 with `SECRET_SALT`, `HttpOnly`,
  `SameSite=Lax`, `Secure` on HTTPS). The token binds the paste ID and a
  per-paste generation derived from `edit_key`, so a replacement paste that
  reuses the same SQLite row ID after deletion is not authorized by an old
  grant. During that reading session `GET /{slug}`, `/raw/{slug}` and
  `/raw/{slug}/pdf` work without consuming another view. Before opening,
  `/raw` and `/raw/{slug}/pdf` for view-limited pastes return 403; after the
  grant expires another browser gets 410/404. Unlimited pastes keep the direct
  view and raw/PDF behavior without a confirmation step.
- Encrypted view links carry the decryption key only in the URL fragment
  (`#key=...`). On the confirmation page the browser keeps that fragment in
  `sessionStorage` scoped to the paste slug, then restores it after the
  `POST /open` redirect; the key is never sent to the server or placed in the
  form.
- The `/success/{slug}` page for a view-limited paste requires edit access
  (`?key=`, owner or collaborator) and does not reveal the title to link
  holders before they open the material.
- Burned view-limited rows are kept for the grant lifetime so the winner can
  still use raw/PDF, then removed by the next lazy cleanup or purge pass.
- Dynamic responses are sent with `Cache-Control: no-store`; the service worker
  only caches `/static/` assets and never HTML/raw/account/edit pages.
- Custom slug conflicts on publish/edit are reported as a 400 page preserving
  the form input instead of an unhandled `IntegrityError`; concurrent edits and
  checklist toggles retry on unique-revision conflicts so revision numbers stay
  distinct and every change (including toggles) is recorded.

## Rate limits and brute-force protection

Rate limiting is in-memory per process. Run **one Uvicorn worker** (the default
in the bundled Dockerfile/Compose). With multiple workers each process keeps
its own counters, so effective limits are multiplied by the worker count.

Limits use the client IP resolved through the trusted proxy configuration:

| Action | Key | Limit |
| --- | --- | --- |
| Login | `login:{ip}` | 10 / 60 s |
| Login | `login-user:{username}` | 5 / 60 s |
| Registration | `register:{ip}` | 5 / 60 s |
| Publish | `publish:{ip}` | 10 / 60 s |
| Edit save | `edit:{ip}` | 20 / 60 s |
| External title fetch | `title-fetch:{ip}` | 10 / 60 s (over limit skips fetch, publish still succeeds) |
| Markdown preview | `preview:{ip}` | 120 / 60 s (over limit falls back to plain text) |
| Syntax detection | `detect-syntax:{ip}` | 240 / 60 s |
| Search | `search:{ip}` | 30 / 60 s |
| PDF export | `pdf:{ip}` | 10 / 60 s |
| Profile import | `import:{user_id}` | 5 / 300 s |
| Password change | `password:{user_id}` | 5 / 60 s |
| Account deletion | `account-delete:{user_id}` | 5 / 300 s |

Stale keys are pruned periodically and when their window expires. Login
attempts for an unknown username still run one PBKDF2 verification against a
dummy hash so missing accounts do not have a different cost from wrong
passwords. Registration still reports that a username is already taken because
usernames are the only account identifier in this self-hosted app.

## URL validation, Markdown sanitization and CSP

- External links (short links, bookmarks, profile import and paste links) are
  validated by `app/urls.py`: only `http`/`https` URLs are accepted, schemes
  such as `javascript:`, `data:` or `file:` are rejected with an explicit
  error, and userinfo, backslashes, control characters and invalid hosts/ports
  are refused. Bookmarks and short links without a scheme get `https://`
  prepended. Legacy rows with unsafe schemes are never redirected or rendered
  as active links; the owner sees a warning and can fix them in the editor.
- Server-side Markdown is rendered with Python-Markdown and sanitized with
  nh3 (tag/attribute/URL-scheme allow-lists; script/style content removed). Wiki links are expanded only in
  HTML text nodes outside `<code>`/`<pre>` with escaped labels. The same safe
  renderer is used for paste views, note previews and revision snapshots/compares.
- The editor live preview (`POST /preview`, CSRF-protected) uses the same
  server sanitizer instead of inserting client-side `marked.parse` output into
  `innerHTML`; on failure the client falls back to `textContent`.
- CSP uses `script-src 'self'` without `'unsafe-inline'`; theme bootstrap and
  service-worker registration live in external files (`theme-init.js`, `app.js`).
  Inline styles remain allowed because Pygments theme blocks and CodeMirror
  need them; `object-src 'none'`, `base-uri 'self'` and `form-action 'self'`
  are also set.

## Short-link title fetch

- `ENABLE_TITLE_FETCH=0` disables outbound title requests entirely. Fetching is
  performed in a bounded thread pool (4 concurrent slots, per-IP limit above,
  total 3 s deadline, 64 KiB body cap, max 3 redirects, HTML content types
  only, ports 80/443 only). Each hop is resolved once, every resolved address
  must be public (private/loopback/link-local/CGNAT/Tailscale/multicast/reserved/
  IPv4-mapped/NAT64/6to4/Teredo blocked), and the connection is pinned to the
  validated IP with TLS SNI verification. Any failure or timeout falls back to
  the host name and never fails publication.
