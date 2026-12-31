# RIVU-04 Revitalization — handoff владельцу и Джемме (ТЗ §7)

> **Статус на 2026-12-31: программа RIVU-04 закрыта.** RC смержен в `main` (squash PR #5 → `8292509`; после переписывания истории `main` = `7109d6b97925480542973f9603919917eac4585f`), выпущен релиз **`v1.0.0`** (тег, GitHub Release, versioned-образы GHCR `1.0.0`/`1.0`/`v1.0.0`/`latest`). Лицензия проекта — **AGPL-3.0** (`LICENSE`, D-19); остаточный риск Pillow `CVE-2026-137940` принят владельцем (D-19). История `main` переписана 2026-12-31 (удалены трейлеры `Co-Authored-By` Claude/capy-ai, содержимое не менялось); SHA ниже — исторические, актуальные: `main` = `7109d6b`, релиз — тег `v1.0.0`. README сокращён, детали — в [docs/guide.md](../guide.md).

Дата: 2026-12-30 (обновлено после мержа PR #22/#23 и закрытия замечаний независимого аудита Джеммы). Статус: **RC готов к приёмке владельцем; замечания аудита Джеммы (условный APPROVE) закрыты; не мержить без решения владельца.** Команда не ставит финальный штамп «принято».

Документы пакета:

- [Матрица закрытия обоих ревью](closure-matrix.md) — 59 строк: 55 `fixed-in-branch`, 2 `accepted` (CM-44, CM-58), 2 `deferred` (CM-41, CM-59), раздел находок ревью слайсов Round 1–3 и RIVU-19 (CM-45…CM-50), аудит Джеммы 2026-12-30 (CM-51…CM-59), покрытие всех ID Gemma и Capy RIVU-3.
- [Продуктовые решения и компромиссы](decisions.md) — D-01…D-19 и решения, остающиеся за владельцем.
- [Ответ на аудит Джеммы (2026-12-30)](audit-response.md) — по каждому пункту §4.1–§4.3, Pillow CVE, апгрейд копии существующей БД, browser E2E/PG rehearsal; открытые остатки.
- [Репетиция обновления существующей БД](existing-db-rehearsal.md) — backup/restore и `alembic upgrade head` на копии реальной SQLite-БД (RIVU-23, PR #22).
- [План программы](plan.md) — волны, потоки, границы владения.
- [Security model](../security.md), [PDF export](../pdf-export.md), [Revisions & retention](../revisions.md), [README](../../README.md).

---

## 1. Release candidate

- **Ветка / PR:** `revitalization` → `main`, draft PR **#5** — https://github.com/Taminum/rivulet-bin/pull/5 (base `main` = `f2acec5`, не изменялся; тело/статус PR #5 обновляет капитан после мержа docs-синхронизации).
- **Кодовый RC SHA:** `5a67ac76f0819341243c3abd79036b1b2aee1f40` — merge commit PR #23 (RIVU-22: закрытие замечаний аудита Джеммы §4.1/§4.2, косметика §4.3, повторная проверка Pillow CVE), поверх PR #22 (`e419aa656c36d37fdba411508ffb17dc1cfd4f04`, репетиция обновления существующей БД) и PR #21 (`9fce4644c2cac8a9fd44779992f554d286df1a9e`, Classic default / Workbench — база аудита Джеммы).
- **Финальный SHA:** голова `revitalization` после мержа docs-only синхронизации — PR #24 (docs-only синхронизация RIVU-24, ветка `capy/final-sync`); актуальная голова ветки = PR #5 `headRefOid`, проверять `gh pr view 5 --repo Taminum/rivulet-bin --json headRefOid`. Draft не снимать и не мержить без решения владельца.
- **CI на `d6b8182`** (head PR #23, run [`52716199007`](https://github.com/Taminum/rivulet-bin/actions/runs/52716199007)): 7/7 jobs зелёные — `lint` (All checks passed), `pytest` (SQLite **374 passed, 3 skipped**, 36.37 с), `postgres` (**375 passed, 2 skipped**, 59.23 с, включая legacy-rehearsal), `browser-e2e` (**2 passed**, 11.90 с), `dependency-audit` (non-blocking, 1 advisory `pillow 13.0.0` / `CVE-2026-137940`), `container-smoke`, `docker`. CI на merge head `5a67ac7` (PR #5, run [`52718166557`](https://github.com/Taminum/rivulet-bin/actions/runs/52718166557)) — тоже 7/7 jobs зелёные.
- **Открытый пункт:** автоматическое ревью Capy не завершилось из-за `insufficient_credits` на PR #19, #21, #22 и #23 (findings не записаны; пустые findings ≠ «нет замечаний») — перезапустить при доступных кредитах или проверить diff вручную. Для контрольной проверки Джемме передан пакет `handoffs/rivu-04/final/control-check-diff.patch` (9fce464…5a67ac7) и `control-check-summary.md`.

### Changelog по трекам

| Трек | Что сделано | PR / коммит |
| --- | --- | --- |
| **P0-01** | Модель видимости `unlisted` (default) / `public` / `private`; единый `app/access.py` (доступ, expiry, публичный поиск, keyed-доступ); legacy → `unlisted`; приватные/шифрованные/view-limited/истёкшие исключены из поиска и всех точек выдачи; каскадная очистка; keyed-ссылки и keyed-toggle. | PR #7 (`a499b43`) + фикс ревью (`38763c7`) |
| **P0-02** | Атомарный расход просмотров (`UPDATE ... WHERE view_count < expire_after_views`, SQLite WAL + retry, PG `FOR UPDATE`); страница «Открыть» `POST /open/{slug}`; 600-секундный HMAC reveal-грант (привязка к поколению пасты); raw/PDF только в рамках гранта; `no-store`/noindex/no OG; гонки custom slug и ревизий; ревизия при toggle; grace 600 с для сожжённых строк. | PR #8 (`7a63e81`) + фиксы (`67297bf`) |
| **P0-03** | Строгая URL-валидация `app/urls.py` (только `http`/`https`, без userinfo/опасных схем) для publish/edit/import/bookmarks; legacy-ссылки не активны и исправимы; live preview через серверный `POST /preview` (тот же sanitized pipeline, encrypted — локально); CSP `script-src 'self'` без `unsafe-inline`, `theme-init.js`; wiki только вне `<code>`/`<pre>`; безопасные ревизии/diff. | PR #10 (`92e456b`) + фикс (`ab484f2`) |
| **P0-04** | SSRF-защита title-fetch (пошаговая валидация редиректов, один DNS-резолв на хоп, пиннинг IP, запрет private/loopback/link-local/CGNAT/Tailscale/metadata/multicast/reserved/IPv4-mapped/NAT64/6to4/Teredo, порты 80/443, 3 с / 64 KiB / 3 редиректа); `ENABLE_TITLE_FETCH`; ThreadPoolExecutor 4 слота; rate limit 10/мин; отказ не ломает публикацию. | PR #3 (`89288f1`), PR #10 (`92e456b`) |
| **P0-05** | CSRF первого визита; `SECRET_SALT` fail-closed; POST-логаут с CSRF; `session_version` + `session_epoch` + nonce, инвалидация после logout/смены пароля/удаления аккаунта; Secure/HttpOnly/SameSite по доверенной схеме; POST `/edit/{slug}/delete` по ключу; смена пароля и удаление аккаунта; rate limits + очистка + dummy PBKDF2; `FORWARDED_ALLOW_IPS`; Swagger/ReDoc/OpenAPI off в production; `PUBLIC_BASE_URL`/Host validation; `hmac.compare_digest`. | PR #2 (`ab6f4d2`), PR #6 (`fc0ea5a`) + фиксы (`a7ae0aa`) |
| **P1-01** | Alembic `0001_baseline` + `0002_revitalization_schema` (legacy f2acec5 → head без потери данных; `visibility`, `session_version`/`session_epoch`, булевы default, `TIMESTAMPTZ` UTC на PG, sequences, SQLite rebuild); `docker-entrypoint.sh`; runtime-DDL удалён; UTC везде; CI `postgres` с rehearsal backup/restore. | PR #11 (`f13a3c8`) |
| **P1-02** | Экспорт/импорт профиля v2 (`manifest.excluded`/`notes`, `is_encrypted`, stickers, wiki links, revisions, expiry/views, настройки); транзакционный импорт с лимитами (25 MB, 1000/секция, 200 ревизий/паста, 5000 всего), отчёт imported/skipped/duplicates/conflicts; E2E: Save до расшифровки, slug-scoped ключи, очистка на pagehide, отсутствие plaintext на сервере. | PR #9 (`e1ac0da`) |
| **P1-03** | Live preview под CodeMirror; единый сканер чек-листов (`app/task_lists.py`) для render/toggle/preview/notes/history; wiki вне code; единый `app/syntaxes.py` + `POST /detect-syntax`; PDF (DejaVuSans, перенос, многостраничность, 404/403/422/501); retention-политика, `docs/revisions.md`, `scripts/revision_metrics.py`. | PR #13 (`aa8b300`) + follow-up PR #14 (`9d5d1ad`) |
| **P1-04** | PWA: `/sw.js` scope `/`, кэш только `/static/` версионированный, offline-заглушка, PNG-иконки; reserved slugs (21 маршрут) + legacy-доступ через `/raw`; пагинация профиля 24/стр и SQL-фильтры (3000 записей: ~3.5 с → ~60 мс); i18n-паритет; модалки/Escape/clipboard/URL закладок. | PR #12 (`c69a374`) |
| **P2** | `lifespan`, `app/paths.py` (пути от `__file__`), healthcheck Compose/Dockerfile, digest-пиннинг; lock-файлы с SHA-256; `bleach` → `nh3`; `tree_sitter_languages` → `tree-sitter-language-pack`; ruff, pip-audit, 7 CI jobs; декомпозиция `services.py` 4040 → 2193 строк; vendor-лицензии; перф-замеры; README/`.env.example`/docs. | PR #15 (`adf9208`) |
| **UX** | B.2 «Refined Workbench»: дизайн-система и основные экраны (home/view/edit/success/auth/search/about/confirm/expired/no-access/error), command palette, тихий режим, share-диалог; кабинет B.2 (карточки/компакт/инспектор/фильтры/настройки), экран сравнения ревизий (split/inline, base64 payload, `revision_diff.py`), удаление compatibility-CSS. | PR #16 (`237faa0`), PR #17 (`c109d1c`) |
| **UX (финал)** | RIVU-19: сквозная браузерная верификация B.2 на живом стенде; исправлено 6 дефектов — HTML error-страницы для браузерных 404/403/405/410/429 вместо JSON (JSON сохранён для API/raw), пустые поля форм → локализованная ошибка вместо 422 JSON (`Form(default="")`), контраст AA поднят до ≥4.73:1 (`--faint`/`--ok`/`--code-faint`/`--tok-c`), overflow 390px и обрезание topbar `/edit`, `aria-label` для чекбоксов задач, PWA manifest/offline палитра B.2. Новые тесты `tests/test_error_pages.py` (9) и `test_task_checkboxes_have_accessible_labels`; 198 скриншотов «после» + `manifest.json` и 30 сравнений «до → после»; живой стенд. | PR #19 (`f58a777`, merge `db5a6f5`) |
| **RIVU-23** | Репетиция обновления копии существующей SQLite-БД (`f2acec5`, 147 456 б): backup/restore, `alembic upgrade head` 0001→0002, идемпотентность, app smoke, повторяемость; оригинал не изменялся; `docs/revitalization/existing-db-rehearsal.md`. | PR #22 (`9a1d6ce`, merge `e419aa6`, docs-only) |
| **RIVU-22 (аудит)** | Закрытие аудита Джеммы 2026-12-30: §4.1-1 (`detect-syntax` в reserved + рекурсивный обход роутов в `test_reserved_slugs.py`); §4.2 — все 5 UI-пунктов (дубль `Open sheet`, мобильный кабинет 390, `propbar` Visibility, wiki-ссылки в `/preview`, локализация `SITE_TAGLINE`); косметика §4.3 (`marked.min.js`, комментарий в `app.js`); повторная проверка Pillow CVE (фикса нет — D-18/CM-58 deferred); `closure-matrix.md` CM-51…CM-59 (59 строк: 54 fixed / 5 deferred), `decisions.md` D-18. Новые тесты: preview wiki policy, tagline localization/override, marked bundle removed. Живой Chromium 57/57, 12 PNG + `manifest.json` в `renders/RIVU-22/`; CI 7/7 на `d6b8182`. | PR #23 (`d6b8182`, merge `5a67ac7`) |
| **Волна 4 / финальный синк** | Волна 4 (PR #18/#20): матрица, decisions, handoff, чистая установка. Финальный синк (этот PR): синхронизация шапок `handoff.md`/`closure-matrix.md`/`plan.md` с финальным SHA и цифрами проверок; ответ на аудит Джеммы (`audit-response.md`); обновление копий в `handoffs/rivu-04/final/`; контрольный diff-пакет для Джеммы (`control-check-diff.patch`, `control-check-summary.md`). | PR #20 (`3dff238`) + PR #24 (docs-only синхронизация RIVU-24, ветка `capy/final-sync`) |

### Матрица и компромиссы — кратко

Полная матрица — [closure-matrix.md](closure-matrix.md). Все находки Gemma (K1–K6, 5.2, 5.3, 5.4), Capy RIVU-3 (K1–K3, S1–S12, M1–M9) и аудита Джеммы 2026-12-30 (§4.1–4.3, §5) покрыты; совпадающие сведены в одну строку с двумя source refs. Итог: 54 `fixed-in-branch`, 5 `deferred` — CM-41 (неотслеживаемые SVG в основном клоне владельца, вне репо), CM-43 (лицензия проекта — решение владельца), CM-44 и CM-58 (остаточный Pillow advisory — принятие риска владельцем), CM-59 (несрочный техдолг §4.3 — следующая итерация); всего 59 строк, включая CM-45…CM-50 по 6 дефектам RIVU-19 и CM-51…CM-59 по аудиту Джеммы/повторной проверке Pillow. Находки автоматического ревью слайсов Round 1–3 (включая 2 high в PR #8/#10) исправлены или обоснованы в отдельном разделе матрицы; там же зафиксирован открытый пункт по авто-ревью Capy на PR #19/#21/#22/#23 (`insufficient_credits`; пустые findings ≠ «нет замечаний»).

Ключевые компромиссы (детали — [decisions.md](decisions.md)):

- **Видимость:** `unlisted` по умолчанию; `public` только явно; `private` — владелец/коллабораторы/держатель `edit_key`; legacy → `unlisted`; публичный поиск только по `public`, не шифрованным, не view-limited и не истёкшим.
- **Burn/raw:** страница «Открыть» → `POST /open` → атомарный расход → HMAC-грант 600 с; raw/PDF для ограниченных только в рамках гранта; бессрочные — без лишнего шага; сожжённые строки живут grace 600 с, затем чистятся.
- **Права анонимного автора:** edit-ключ = редактирование/удаление, но не владение; первый вошедший редактор анонимной пасты — коллаборатор, не owner; ownership только при публикации вошедшим.
- **PWA/offline:** scope `/`, кэш только статики `/static/`, навигации network-only с offline-заглушкой; приватные страницы не кэшируются; полный offline не обещается.
- **Ревизии/retention:** история не обрезается автоматически; каждое создание/сохранение/toggle пишет ревизию; метрики объёма; очистка только явная после backup/подтверждения.
- **Swagger off:** `/docs`, `/redoc`, `/openapi.json` выключены в production, включаются `ENABLE_API_DOCS=1`.
- **Миграции/UTC:** Alembic baseline + 0002, все метки UTC (`TIMESTAMPTZ` на PG, naive UTC на SQLite), startup без DDL; `alembic upgrade head` обязателен до старта (Docker entrypoint делает сам).
- **Зависимости/лицензии:** `nh3` вместо `bleach`, `tree-sitter-language-pack` вместо `tree_sitter_languages`, `alembic`, lock-файлы с хешами, DejaVuSans + лицензии vendor; DOMPurify не добавлялся (серверный `/preview`); лицензия проекта и принятие Pillow CVE — за владельцем.

---

## 2. Стенд для приёмки и аудита

Требования: Python 3.11 (локально проверено на 3.11.9; CI — 3.11.18), опционально Node 22 для JS-харнессов, Docker + Compose для контейнерного стенда, PostgreSQL 16 (Compose или отдельный). Для всех работ — только синтетические данные и локальные dev-credentials; боевые `.env`, БД, paste/edit/decryption keys и production-ключи не использовать.

### 2.1. Локальный SQLite (чистая установка — проверена в волне 4)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

pip install --require-hashes -r requirements-dev.txt   # или requirements.txt для runtime без тестов

# Секрет стенда (не production): сгенерируйте случайный и держите только в окружении
python -c "import secrets; print(secrets.token_hex(32))"
export SECRET_SALT="<сгенерированное значение>"        # PowerShell: $env:SECRET_SALT="..."
export ENVIRONMENT=development
export ENABLE_TITLE_FETCH=0                            # стенд без внешних запросов
export DATABASE_URL="sqlite:///./stand.db"             # или оставьте дефолт sqlite:///./pastebin.db

alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 15212
# в другом терминале:
curl -fsS http://127.0.0.1:15212/healthz               # {"status":"ok"}
```

Важно: обычный `uvicorn app.main:app` **не читает `.env`** сам; используйте переменные окружения или `uvicorn app.main:app --env-file .env` (`python-dotenv` входит в runtime-lock). Без `SECRET_SALT` в development приложение стартует с эфемерной случайной солью (сессии сбрасываются при рестарте); в production отсутствие/плейсхолдер соли — отказ старта.

Проверенный результат чистой установки (свежий venv, Windows, Python 3.11.9): `pip install --require-hashes -r requirements-dev.txt` — успешно; `alembic upgrade head` — `0001_baseline` → `0002_revitalization_schema`; `uvicorn` → `/healthz` 200 `{"status":"ok"}`; публикация unlisted markdown с кириллицей/чек-листом/вики → 303; success/view/raw/PDF 200 (`%PDF`, 13 766 байт); unlisted не попал в публичный `/search`; `/sw.js` с `Service-Worker-Allowed: /` и `Cache-Control: no-cache`; `/docs` 200 в development; несуществующий slug 404; **SMOKE OK**.

### 2.2. Docker Compose + PostgreSQL

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

В `.env` задайте:

- `SECRET_SALT` — сгенерированное случайное значение (пустой → Compose не стартует; известный плейсхолдер → приложение падает на старте);
- `POSTGRES_PASSWORD` — уникальный dev-пароль (не `change-me-before-production`), `POSTGRES_USER` — при желании другой;
- `DATABASE_URL=postgresql+psycopg://<user>:<url-encoded-password>@db:5432/rivulet` — согласован с `POSTGRES_*`;
- при необходимости `PUBLIC_BASE_URL=https://<ваш-стенд>` (рекомендуется за reverse proxy), `FORWARDED_ALLOW_IPS=<IP/CIDR прокси>` (в Compose по умолчанию `127.0.0.1`), `ENABLE_TITLE_FETCH=0`, `ENABLE_API_DOCS=0`.

Для приёмки **этого RC** собирайте образ из текущего checkout (в `docker-compose.yml` указан опубликованный `ghcr.io/taminum/rivulet-bin:latest`, который до мержа PR #5 содержит предыдущую версию, а не RC):

```bash
docker compose config          # проверка конфигурации (выполнено локально с dev-.env: rc=0; с пустым SECRET_SALT — ошибка интерполяции)
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
docker compose ps
curl -fsS http://localhost:15212/healthz
```

После мержа PR #5 и публикации образа в GHCR можно запускать опубликованный образ: `docker compose up -d` (без `-f docker-compose.dev.yml`). `docker-entrypoint.sh` выполняет `python -m alembic upgrade head`, затем `exec` Uvicorn; `app` ждёт healthcheck `db` (`postgres:16-alpine`) и имеет собственный healthcheck на `/healthz`. Порт по умолчанию — `15212`.

**Backup / restore / rollback (PostgreSQL):**

```bash
# Backup до миграции/экспериментов — внутри контейнера БД, чтобы использовать его POSTGRES_USER/POSTGRES_DB.
# Пишем во временный файл и подменяем предыдущий backup только после успешного pg_dump.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges' > rivulet-backup.dump.tmp && mv rivulet-backup.dump.tmp rivulet-backup.dump

# Restore в чистую БД (проверка восстановления)
docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" rivulet_restore'
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d rivulet_restore --no-owner --no-privileges' < rivulet-backup.dump

# Восстановление поверх исходной БД (осторожно: перезапишет объекты)
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-privileges' < rivulet-backup.dump
```

Для хостового `pg_dump`/`pg_restore` используйте схему `postgresql://` (не `postgresql+psycopg://`) и клиент **той же мажорной версии**, что и сервер (для PostgreSQL 16 — `postgresql-client-16`, как в CI): более старый `pg_dump` отказывается работать с более новым сервером, а более новый может добавить в dump неподдерживаемый сервером параметр (`SET transaction_timeout = 0`). **SQLite:** остановите приложение и скопируйте файл БД (и `-wal`/`-shm`, если есть) либо `sqlite3 pastebin.db ".backup 'pastebin-backup.db'"`. **Основной rollback:** остановить приложение, восстановить backup и запустить предыдущий образ/версию; `alembic downgrade 0001_baseline` удаляет новые колонки/данные и допустим только на тестовом/стейджинге (никогда не вместо backup). Production-миграцию без разрешения владельца не выполнять.

PG migration/rollback rehearsal (CI `postgres` на `d6b8182`/`5a67ac7`, 375 passed; ранее на `f58a777` — 361 passed): legacy-схема `f2acec5` с синтетикой → `pg_dump -Fc` до → restore в чистую БД → `alembic upgrade head` → проверка всех сущностей (ID, slug, владельцы, коллабораторы, edit keys, ревизии, ссылки, шифротекст, заметки, закладки, стикеры, visibility, session-поля, expiry/типы) → повторный `upgrade head` (идемпотентно) → `pg_dump` после → restore в чистую БД → проверка и вставка новой строки с дефолтами. `downgrade 0001_baseline` + повторный upgrade покрыты `tests/test_migrations.py`.

**Ограничение среды:** на устройстве Home Docker daemon не запущен, поэтому локально проверены `docker compose config` (с dev-`.env`, и отказ при пустом `SECRET_SALT`) и `alembic`/uvicorn на SQLite; сборка образа, `container-smoke` (запуск контейнера с SQLite, `alembic 0001→0002`, `/healthz` 200, `/` 200) и multi-arch `docker` подтверждены в CI на `f58a777`.

### 2.3. Синтетические фикстуры

После запуска стенда (SQLite или Compose) выполните скрипт ниже — он создаёт синтетический аккаунт `demo / rivulet-demo-2026` (только для стенда!), markdown-runbook с чек-листом/вики/стикером и двумя ревизиями, python-пасту, публичную markdown-пасту, короткую ссылку, burn-пасту, приватную пасту с ключом, закладку и заметку. Скрипт использует только stdlib и проверен на чистом SQLite-стенде (`SEED OK`). Сохраните как `seed_stand.py` вне репозитория и запустите `python seed_stand.py http://127.0.0.1:15212`.

```python
from __future__ import annotations

import http.cookiejar
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:15212"
DEMO_USER = "demo"
DEMO_PASSWORD = "rivulet-demo-2026"

jar = http.cookiejar.CookieJar()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
raw_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect())


def get(path: str) -> tuple[int, str, dict]:
    with opener.open(BASE + path, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8", "replace"), {k.lower(): v for k, v in resp.headers.items()}


def post(path: str, data: dict) -> tuple[int, dict, str]:
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(BASE + path, data=body, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        resp = opener.open(req, timeout=15)
        return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read().decode("utf-8", "replace")


def token_from(html: str) -> str:
    return re.search(r'name="csrf_token"\s+value="([^"]+)"', html).group(1)


def publish(*, content: str, mode: str = "markdown", visibility: str = "unlisted", expires: str = "never",
            title: str = "", tags: str = "", custom_slug: str = "", syntax: str = "auto") -> tuple[str, str]:
    status, html, _ = get("/")
    assert status == 200
    body = urllib.parse.urlencode({
        "title": title, "tags": tags, "content": content, "custom_slug": custom_slug,
        "syntax": syntax, "mode": mode, "expires": expires, "visibility": visibility,
        "csrf_token": token_from(html),
    }).encode()
    req = urllib.request.Request(BASE + "/publish", data=body, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        raw_opener.open(req, timeout=15)
        raise AssertionError("expected redirect after publish")
    except urllib.error.HTTPError as exc:
        assert exc.code == 303, (exc.code, exc.read()[:300])
        location = exc.headers["Location"]
    slug = location.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    key = urllib.parse.parse_qs(urllib.parse.urlparse(location).query).get("key", [""])[0]
    return slug, key


status, html, _ = get("/register")
assert status == 200
post("/register", {
    "username": DEMO_USER, "password": DEMO_PASSWORD, "confirm_password": DEMO_PASSWORD,
    "next_path": "/account", "csrf_token": token_from(html),
})
print(f"user: {DEMO_USER} / {DEMO_PASSWORD}")

markdown = (
    "# Deploy runbook\n\nПроверка релиза и отката.\n\n"
    "- [ ] Проверить `/healthz`\n- [x] Снять backup\n  - [ ] Проверить restore\n\n"
    "Связанные материалы: [[stand-python-probe]] и [[stand-public-notes]].\n"
)
runbook_slug, runbook_key = publish(content=markdown, title="Deploy runbook", tags="infra,runbook",
                                    custom_slug="deploy-runbook", syntax="markdown")
status, html, _ = get(f"/edit/{runbook_slug}?key={urllib.parse.quote(runbook_key)}")
post(f"/edit/{runbook_slug}", {
    "key": runbook_key, "title": "Deploy runbook", "tags": "infra,runbook",
    "content": markdown + "\n## Rollback\n\n1. Остановить приложение.\n2. Восстановить backup.\n",
    "custom_slug": "deploy-runbook", "syntax": "markdown", "mode": "markdown",
    "visibility": "unlisted", "stickers": "Проверено на стенде", "csrf_token": token_from(html),
})
print(f"paste: /{runbook_slug}  edit: /edit/{runbook_slug}?key={runbook_key}")

python_slug, _ = publish(
    content="from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get('/healthz')\ndef healthz():\n    return {'status': 'ok'}\n",
    mode="code", title="FastAPI health probe", tags="python,probe", custom_slug="stand-python-probe", syntax="python",
)
print(f"paste: /{python_slug}")
public_slug, _ = publish(content="# Public notes\n\nПример публичного материала для проверки `/search`.\n",
                         mode="markdown", visibility="public", title="Public stand notes", tags="public,demo",
                         custom_slug="stand-public-notes", syntax="markdown")
print(f"paste: /{public_slug}")
link_slug, _ = publish(content="https://example.com/", mode="link", title="Example link", tags="link,demo",
                       custom_slug="stand-short-link", syntax="text")
print(f"short link: /{link_slug}")
burn_slug, _ = publish(content="One-time stand secret: open once and it is consumed.", mode="markdown",
                       expires="burn", title="Burn demo", tags="burn,demo", custom_slug="stand-burn-demo", syntax="text")
print(f"burn: /{burn_slug}")
private_slug, private_key = publish(content="Private stand material; accessible with the key in the URL.",
                                    mode="markdown", visibility="private", title="Private demo", tags="private,demo",
                                    custom_slug="stand-private-demo", syntax="text")
print(f"private: /{private_slug}?key={private_key}")

status, html, _ = get("/account?tab=bookmarks")
post("/account/bookmarks", {"title": "FastAPI docs", "url": "https://fastapi.tiangolo.com/",
                            "description": "Reference bookmark for the stand.", "tags": "docs,demo",
                            "csrf_token": token_from(html)})
status, html, _ = get("/account?tab=notes")
post("/account/notes", {"title": "Stand checklist",
                        "content": "Проверить:\n\n- [ ] `/healthz`\n- [ ] публичный поиск\n- [ ] burn-паста\n",
                        "tags": "qa,demo", "csrf_token": token_from(html)})
print("account fixtures: bookmark 'FastAPI docs', note 'Stand checklist'")
print("SEED OK")
```

Для миграционного стенда с legacy-данными используйте `tests/legacy_schema.py` (синтетическая схема `f2acec5` + данные) и `tests/test_pg_migration_rehearsal.py` — они же прогоняются в CI `postgres`.

### 2.4. Живой стенд RIVU-19 для приёмки

Поток RIVU-19 оставил запущенный локальный стенд B.2 (loopback-only) с синтетическим seed (16 материалов, пользователи `mike` и `sre-bot`):

- **URL:** `http://127.0.0.1:8090` (PID уточнять через `netstat -ano | findstr 127.0.0.1:8090`; на момент RIVU-19 был `65356`; после мержа docs-синхронизации стенд перезапускается капитаном на финальной голове `revitalization`; БД `~/.capy/work/ux-rivu19/stand.db`).
- **Логины:** `mike / rivulet-demo-2026` (владелец демо-данных), `sre-bot / rivulet-demo-2026`. Это dev-креды стенда, не production.
- **Демо-маршруты:** `/` (главная), `/deploy-runbook` (public markdown, 3 ревизии, стикеры, обратные ссылки), `/revisions/deploy-runbook` и `/revisions/deploy-runbook/1/compare` / `/revisions/deploy-runbook/1` (воркбенч сравнения и снапшот), `/encrypted-secret#key=GC4d5Qvnbaz6WlUDeDcmvi8UOxBcJcN2BqS2nODw64o` (синтетический зашифрованный пример), `/burn-once` (подтверждение сжигания — расходуется при подтверждении, не открывать до просмотра владельцем), `/private-ops` (403 для гостя), `/expired-note` (истёкший материал; удаляется при первом открытии, сбрасывается скриптом), `/long-code-lines`, `/long-title-demo`, `/search?q=runbook`, `/account` (кабинет `mike`).
- **Остановить:** `MSYS_NO_PATHCONV=1 taskkill /F /PID 65356` (или `netstat -ano | findstr 127.0.0.1:8090` → `taskkill /F /PID 65356`).
- **Перезапустить** (из worktree `rivulet-bin`; финальный содержательный код `5a67ac7` = `d6b8182`, после мержа docs-синхронизации — с финальной головы `revitalization`):
  `DATABASE_URL="sqlite:///C:/Users/user/.capy/work/ux-rivu19/stand.db" ENVIRONMENT=development SECRET_SALT=rivulet-rivu19-stand-salt-0123456789abcdef0123456789 ENABLE_TITLE_FETCH=0 ENABLE_API_DOCS=0 "<venv>/Scripts/python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8090`.
- **Сбросить `expired-note`:** `DATABASE_URL="sqlite:///C:/Users/user/.capy/work/ux-rivu19/stand.db" ENVIRONMENT=development "<venv>/Scripts/python.exe" C:/Users/user/.capy/work/ux-rivu19/reset_expired.py`.
- **Заметки:** `burn-once` расходуется после подтверждения; внешний `view-link` зависит от сети и контента `fastapi.tiangolo.com`; при массовых автопрогонах учитывайте штатные rate limits (publish 10/мин/IP, login 10/мин/IP и 5/мин/пользователь). Полный отчёт — `reports/RIVU-19.md`.

---

## 3. Результаты проверок (реальные цифры)

Все итоговые цифры получены на финальной содержательной голове `5a67ac7` / `d6b8182` (CI run `52716199007` на `d6b8182`, run `52718166557` на `5a67ac7`) и подтверждены локальным прогоном (Windows, Python 3.11.9, venv `~/.capy/work/rivu-20/venv`, зависимости из `requirements-dev.txt`). История: на `9fce464` (база аудита) — 371 passed / 3 skipped; на `f58a777` (PR #19) — 360/2 SQLite, 361/1 PG, browser 1 passed; на `c109d1c` — 350/2.

| Проверка | Результат | Где / примечание |
| --- | --- | --- |
| **Чистая установка из документации** | Успешно в волне 4 на `f58a777` (свежий venv → `--require-hashes` install → `alembic upgrade head` `0001_baseline` → `0002_revitalization_schema` → `uvicorn` → `/healthz` 200 `{"status":"ok"}` → публикация/просмотр/raw/PDF 200, unlisted не в публичном поиске, `/sw.js` scope-заголовок, `/docs` 200 (dev), 404); новых зависимостей и изменений установки в PR #22/#23 нет | Локально, волна 4; скрипт стенда в `~/.capy/work/rivu-20/stand_smoke.py` (вне репо) |
| **pytest SQLite** | **374 passed, 3 skipped, 1 warning** (CI 36.37 с на `d6b8182`; локально 84.41 с; было 371/3 на `9fce464`, 360/2 на `f58a777`) | Skip: `test_pg_migration_rehearsal.py` (нужен `TEST_DATABASE_URL`) и 2 теста `test_browser_smoke.py` (нужен `RUN_BROWSER_E2E=1`). Warning: `StarletteDeprecationWarning` про `httpx`/`httpx2` (не ошибка). +3 теста RIVU-22: preview wiki policy, tagline localization/override, marked bundle removed |
| **pytest PostgreSQL 16** | **375 passed, 2 skipped, 1 warning** (CI 59.23 с на `d6b8182`) | CI job `postgres` на `postgres:16` + `postgresql-client-16`; skip — 2 browser smoke. Включает legacy-rehearsal `f2acec5` с `pg_dump`/`pg_restore` до/после, повторным upgrade и проверкой sequence; локально Docker daemon недоступен |
| **Browser E2E (Playwright)** | **2 passed** (CI 11.90 с; локально RIVU-22 11.64 с) | `tests/test_browser_smoke.py`: home → публикация markdown с чек-листом через CodeMirror → view/XSS-санитизация → toggle + reload → editor preview/save → register/logout/login + сценарий палитры Classic/Workbench; 0 console/page/CSP ошибок; артефакты CI `browser-e2e-artifacts` |
| **Живой Chromium RIVU-22** | **57/57 проверок**, 0 console/page/request errors, 0 CSP violations, 0 горизонтального overflow на 1440 и 390 | Стенд `127.0.0.1:8022` (синтетическая БД `~/.capy/work/ux-rivu22/stand.db`), 12 PNG + `manifest.json` в `renders/RIVU-22/`; закрыты §4.2 UI-пункты и проверены preview wiki-ссылок/tagline |
| **Финальная браузерная верификация RIVU-19** | `verify_guest` **51/51**, `verify_view` **62/62**, `verify_account` **61/61**, `verify_pwa` **16/16**, `verify_ui` **45/45**, `verify_extra` **17/17**; 0 ошибок/overflow на 198 кадрах | Живой Chromium на стенде `127.0.0.1:8090` (см. §2.4); 198 PNG «после» + `manifest.json` и 30 сравнений «до → после» в `renders/RIVU-19/`; 6 дефектов исправлены (CM-45…CM-50) |
| **Node-харнессы** | `e2e_js_harness.mjs` **10/10**; `editor_js_harness.mjs` **10/10**; `sw_harness.mjs` **6/6**; `theme_init_harness.mjs` **4/4** | Запускаются локально и входят в pytest через `test_e2e_js.py`/`test_editor_js.py`/`test_pwa.py`/`test_theme_palette.py` |
| **ruff** | **All checks passed** | `ruff check app tests scripts migrations`; CI job `lint` |
| **pip-audit** | Runtime и dev: **1 advisory в каждом локе — `pillow 13.0.0`, `CVE-2026-137940`, fix versions пусты**; exit 1 | Локально и CI job `dependency-audit` (намеренно non-blocking, отчёты `pip-audit-runtime.txt`/`pip-audit-dev.txt` в артефактах). Повторная проверка RIVU-22 2026-12-30: фикса нет (latest 13.0.0; OSV affected ≤13.0.0), путь `ImageMath` недостижим; принятие риска — владелец (CM-44/CM-58, D-18) |
| **PG migration / rollback rehearsal (#11)** | Успешно в CI `postgres` на `d6b8182`/`5a67ac7`: legacy-схема → backup → upgrade head → проверка данных → повторный upgrade → backup → restore в чистую БД → проверка + новая строка; **downgrade/re-upgrade** покрыт `tests/test_migrations.py` (SQLite) | Production-миграция не выполнялась; backup/restore/rollback описаны в README и выше |
| **Репетиция существующей БД (RIVU-23, PR #22)** | Копия реальной SQLite-БД `f2acec5` (147 456 б): backup → `alembic upgrade head` 0001→0002 (rc=0, идемпотентно) → app smoke → restore из backup → повторный upgrade; counts/хэши legacy-колонок сохранены, `visibility=unlisted` 36, `session_version`/`session_epoch` заполнены; первый lifespan-cleanup удалил 3 просроченные пасты и 3 ревизии (36→33, 42→39); 2 pre-existing FK-сироты (`paste_revisions` id 33, 34) | Подробно — [existing-db-rehearsal.md](existing-db-rehearsal.md); оригинал не изменялся (SHA-256 `f5342aeb…ffcc`), боевой `.env` не читался |
| **container-smoke** | CI: single-arch build → run с SQLite → `alembic 0001→0002` → `/healthz` 200 → `/` 200 | Локально Docker daemon недоступен; `docker compose config` проверен локально (валидный dev-`.env` → rc=0; пустой `SECRET_SALT` → ошибка интерполяции) |
| **docker multi-arch build** | CI job `docker` success (PR — сборка без push) | Push в GHCR только `main`/теги; до приёмки не публикуем |
| **CI overall** | 7/7 jobs зелёные на `d6b8182` (PR #23, run `52716199007`) и на `5a67ac7` (PR #5, run `52718166557`); ранее на `f58a777` (PR #19, run `52671355085`) и `8895441` (PR #18, run `52665565080`) | `lint`, `pytest`, `postgres`, `browser-e2e`, `dependency-audit`, `container-smoke`, `docker` |

### Явные пропуски, ограничения и риски

- **RIVU-19 (UX B.2 фаза C) завершён и смержен (PR #19, `db5a6f5`):** 6 дефектов исправлены в `f58a777`, 10 новых тестов, 198 скриншотов «после» + `manifest.json`, 30 сравнений «до → после», живой стенд §2.4. **Открытый пункт:** автоматическое ревью Capy не завершилось из-за `insufficient_credits` на PR #19, #21, #22 и #23 (findings не записаны; пустые findings ≠ «нет замечаний») — перезапустить при доступных кредитах или проверить diff вручную; для Джеммы подготовлен контрольный пакет `handoffs/rivu-04/final/control-check-diff.patch` и `control-check-summary.md`.
- **Pillow `CVE-2026-137940`** — единственный advisory; повторная проверка RIVU-22 (2026-12-30): fix versions нет (`latest 13.0.0`; OSV affected `introduced: 0` / `last_affected: 13.0.0`; `pip-audit` fix_versions пусты), код-путь (`ImageMath`/недоверенные изображения) в приложении недостижим (нет импорта PIL/ImageMath, только текстовый PDF через `fpdf2`). Требуется явное принятие риска владельцем (CM-44/CM-58, D-18) и обновление lock при выходе фикса.
- **Docker daemon локально недоступен** — образ/container-smoke проверены только в CI; локально проверены `docker compose config` и SQLite-стенд.
- **Rate limits in-memory** — один Uvicorn worker (Dockerfile/Compose так и запускают); при multi-worker лимиты умножаются, нужен внешний shared limiter (задокументировано в README/`docs/security.md`).
- **Бюджет Myers/SequenceMatcher** в `app/revision_diff.py`: на максимальных синтетических входах (99k повторяющихся строк, 5k строк с 500 правками, near-500k-pair) 0.11–0.66 с; при росте `MAX_CONTENT_SIZE`/нагрузки добавить общий бюджет шагов (RIVU-18 Round 3, остаточный риск).
- **Шифрованные пасты:** совместное редактирование last-write-wins без серверного merge (сервер не видит plaintext); нужен полный `#key=`-фрагмент; потеря ключа = потеря содержимого (честное ограничение, не имитируется).
- **PDF:** только текст, без подсветки/Markdown-вёрстки; редкие глифы вне DejaVuSans — replacement/ASCII-fallback.
- **PWA:** только кэш статики + offline-заглушка; полного offline нет.
- **Лицензия проекта** — AGPL-3.0 (CM-43 закрыт, D-19); неотслеживаемые SVG в основном клоне владельца (CM-41); `marked.min.js` удалён из vendor в RIVU-22 (лицензия сохранена), комментарий «bleach pipeline» в `app.js` исправлен (CM-57); техдолг §4.3 (DNS-таймаут `getaddrinfo`, размеры `paste_routes.py`/`services.py`, `httpx2`) — CM-59, следующая итерация.

---

## 4. Скриншоты «до / после» и дизайн B.2

Все кадры — живые скриншоты рабочего приложения (не mockup), сняты на синтетическом стенде. Пути — относительно `~/.capy/artifacts/captain-rivuet-bin/`.

### «До» (текущий интерфейс на `f2acec5` / `89288f1`)

- `renders/RIVU-7/current/` — 31 PNG (1440×900 и 390×844, dark/light): `home-dark.png`, `home-light.png`, `home-filled-dark.png`, `publish-success-dark.png`, `success-dark.png`, `login-dark.png`; `view-code-dark.png`, `view-code-light.png`, `view-markdown-dark.png`, `view-markdown-light.png`, `view-link-dark.png`; `editor-edit-dark.png`, `editor-edit-light.png`; `account-saved-dark.png`, `account-saved-light.png`, `account-shared-dark.png`, `account-notes-dark.png`, `account-bookmarks-dark.png`, `account-links-dark.png`, `account-settings-dark.png`, `share-dialog-dark.png`; `revisions-dark.png`, `revision-compare-dark.png`, `search-dark.png`, `search-light.png`; мобильные `mobile-home-light.png`, `mobile-view-code-dark.png`, `mobile-view-markdown-dark.png`, `mobile-account-saved-dark.png`, `mobile-editor-dark.png`.
- Концепции и прототипы: `renders/RIVU-7/prototypes/` — `index.html`, `b2-workbench.html`, `concept-a-katalog.html`, `concept-b-pult.html`, `concept-c-tihiy-list.html`, 76 PNG (24 кадра A/B/C + 52 `b2-*.png`, включая 8 композитов «B → B.2»).

### «После» — фаза A (основные экраны)

- `renders/RIVU-16/` — 40 PNG: `home-ru-dark-1440.png`, `home-ru-light-1440.png`, `home-ru-dark-390.png`, `home-expanded-ru-dark-1440.png`, `home-preview-ru-dark-1440.png`, `home-encrypted-expanded-ru-dark-1440.png`, `home-sheet-ru-dark-390.png`, `home-sheet-fields-ru-dark-390.png`, `command-palette-ru-dark-1440.png`, `view-code-ru-dark-1440.png`, `view-code-ru-light-1440.png`, `view-code-ru-dark-390.png`, `view-code-wrap-ru-dark-1440.png`, `view-markdown-ru-dark-1440.png`, `view-markdown-ru-light-1440.png`, `view-markdown-ru-dark-390.png`, `view-markdown-en-dark-1440.png`, `view-quiet-ru-dark-1440.png`, `view-encrypted-ru-dark-1440.png`, `share-dialog-ru-dark-1440.png`, `edit-ru-dark-1440.png`, `edit-ru-light-1440.png`, `edit-ru-dark-390.png`, `edit-fullscreen-ru-dark-1440.png`, `edit-encrypted-ru-dark-1440.png`, `edit-mobile-preview-ru-dark-390.png`, `confirm-burn-ru-dark-1440.png`, `success-ru-dark-1440.png`, `success-encrypted-ru-dark-1440.png`, `login-ru-dark-1440.png`, `register-ru-dark-1440.png`, `search-ru-dark-1440.png`, `search-en-dark-1440.png`, `about-ru-dark-1440.png`, `about-en-dark-1440.png`, `expired`/`no-access`/`error` состояния (`no-access-ru-dark-1440.png` и др.), `account-ru-dark-1440.png`, `revisions-ru-dark-1440.png`.

### «После» — фаза B (кабинет и ревизии)

- `renders/RIVU-18/` — 44 PNG: `account-saved-cards-{ru,en}-dark-1440.png`, `account-saved-cards-ru-light-1440.png`, `account-saved-cards-en-light-1440.png`, `account-saved-cards-ru-dark-390.png`, `account-saved-compact-ru-dark-1440.png`, `account-saved-compact-ru-dark-390.png`, `account-saved-inspector-{ru,en}-dark-1440.png`, `account-saved-inspector-ru-light-1440.png`, `account-saved-filter-ru-dark-1440.png`, `account-saved-empty-ru-dark-1440.png`, `account-filters-ru-dark-390.png`, `account-bookmarks-{ru,en}-dark-1440.png`, `account-bookmarks-ru-light-1440.png`, `account-bookmark-dialog-ru-dark-1440.png`, `account-notes-{ru,en}-dark-1440.png`, `account-notes-ru-dark-390.png`, `account-note-preview-ru-dark-1440.png`, `account-links-{ru,en}-dark-1440.png`, `account-settings-{ru,en}-dark-1440.png`, `account-settings-ru-light-1440.png`, `account-settings-ru-dark-390.png`, `account-share-dialog-ru-dark-1440.png`; ревизии — `revisions-split-{ru,en}-dark-1440.png`, `revisions-split-en-light-1440.png`, `revisions-split-ru-light-1440.png`, `revisions-split-ru-dark-390.png`, `revisions-inline-{ru,en}-dark-1440.png`, `revisions-inline-ru-light-1440.png`, `revisions-expanded-ru-dark-1440.png`, `revisions-compare-v1-{ru,en}-dark-1440.png`, `revisions-preview-ru-dark-1440.png`, `revisions-snapshot-{ru,en}-dark-1440.png`, `revisions-snapshot-ru-light-1440.png`, `revisions-snapshot-ru-dark-390.png`.

### Финальный набор RIVU-19 (после исправлений)

- `renders/RIVU-19/after/` — **198 PNG + `manifest.json`** (199 файлов): живые кадры стенда `127.0.0.1:8090` на `f58a777` в 4 ширинах (1440/1280/820/390), dark/light, RU/EN, guest/`mike`; покрыты все экраны B.2 — home, view (code/markdown/link/encrypted/quiet), edit (split/mobile/fullscreen/encrypted), confirm burn, success, auth, search, about, account (saved/compact/inspector/filter/empty/bookmarks/notes/links/settings/share), revisions (split/inline/compare/snapshot), PWA offline, а также исправленные состояния: HTML error-страницы 403/404/405/410/429, пустые формы, длинные строки/заголовки, 390px без overflow.
- `renders/RIVU-19/compare/` — **30 PNG «до → после»** (нормализованы по высоте; ключевые состояния: 404/403/410/429, пустая публикация/редактор/вход/регистрация, контраст `--faint`/`--ok`/токенов кода, 390px overflow, topbar `/edit`, чекбоксы задач, PWA offline).
- «До» — `renders/RIVU-7/current/` (31 PNG); сравнение `view-link-dark` не делается (внешний редирект). Живой стенд для приёмки — §2.4; полный отчёт — `reports/RIVU-19.md`. Набор RIVU-19 — финальный; кадры RIVU-16/18 сохранены как история фаз A/B.

### Финальная полировка RIVU-22 (после закрытия аудита)

- `renders/RIVU-22/` — **12 PNG + `manifest.json`** (живой Chromium, стенд `127.0.0.1:8022`, 57/57 проверок, 0 console/CSP/overflow): `revisions-{en,ru}-dark-{1440,390}.png` (одна кнопка `Open sheet`), `account-{en,ru}-dark-390.png` (метаданные и 6 вкладок без обреза), `edit-propbar-{en,ru}-dark-1440.png` (Visibility целиком), `confirm-burn-ru-dark-1440.png` (русский tagline), `preview-wiki-links-ru-dark-1440.png` (wiki-ссылки в live preview), `edit-ru-dark-390.png`, `account-ru-dark-1440.png`. Полный отчёт — `reports/RIVU-22.md`.

### Дизайн B.2 «Refined Workbench» — чем отличается от старого шаблонного подхода

Старый интерфейс (`f2acec5`) был узнаваемым «AI SaaS-шаблоном»: стеклянная шапка с `backdrop-filter`, полупрозрачные карточки `.surface` с одинаковой тенью и радиусом 10px, две дрейфующие фиолетово-голубые кляксы на фоне, градиентные CTA `#5e6ad2 → #0891b2`, одна универсальная карточка для редактора/просмотра/ревизий/настроек, 4-колоночная сетка кабинета с 6 равнозначными кнопками на карточке, шумная строка метаданных и дублирующий h1, форма из 6 полей в шапке, выталкивающая редактор на мобильном за первый экран, сырые i18n-ключи поверх русского UI, тёмный градиентный квадрат совы, плохо читаемый в 24–32px.

B.2 «Refined Workbench» (выбран владельцем из трёх концепций RIVU-7, доработан по 7 заметкам) строит собственный визуальный язык:

- **Композиция как инструмент:** верхний топбар + нижний статус-бар; главная — рабочий стол с полноценным редактором, панель публикации по умолчанию свёрнута в рейл 46px, быстрый путь «вставил → `Ctrl/⌘+Enter` → ссылка скопирована», быстрая полоса с чипами дефолтов и кнопкой «Настроить…»; на мобильном панель — прокручиваемый нижний лист, все поля достижимы. Просмотр — содержание на первом месте: код-панель с гуттером/переносом строк/тихим режимом `F`, markdown-документ без дублирующего h1, share-диалог с главной ссылкой и вторичными Raw/PDF/edit (с предупреждением о правах). Редактор — сплит source/preview на десктопе, source-first на мобильном, полноэкранный режим, индикатор ревизий. Кабинет — «Каталог @username» с сегментированными вкладками, сайдбаром фильтров (поиск/календарь/теги/сводка), сортировкой, карточками и компактными строками, опциональным инспектором (только saved/compact/≥1121px, по умолчанию выкл.). Ревизии — отдельный экран: выбор базы, split/inline diff, свёрнутые неизменённые строки, read-only снапшоты, мобильный inline-режим.
- **Визуальный язык:** слоистый графит в тёмной теме (`#10171b`/`#192327`/`#202b31`) и прохладная бумага в светлой (`#edf1f0`/`#f9fbfa`/`#fff`); приглушённый терракотово-оранжевый акцент (`#e8855a` dark / `#b4531f` light, контраст AA 4.83–15.46:1); Inter для всего интерфейса, моно (Cascadia Mono/Consolas) только для кода, слага, line/col, счётчиков и `kbd`; рамки 1px, радиусы 4–8px, мягкие тени и тональные слои вместо стекла/градиентов/неона; светлая и тёмная темы спроектированы раздельно; геометрический чип-сова с янтарными глазами вместо тёмного градиентного квадрата; ОС-адаптивные подсказки (`⌘`/`Ctrl`), `aria`/focus/reduced motion, адаптив 1120/760/420, EN/RU с паритетом 584/584. Цвета и знак этого языка образуют палитру **Workbench**; с RIVU-21 по умолчанию включена **Classic** (см. следующий пункт).
- **Техническая дисциплина:** Jinja2 SSR + vanilla JS без сборщиков/CDN; CSP `script-src 'self'` без inline-скриптов/`on*`/`style=` в новой разметке; zero-knowledge encrypted-потоки и тестовые хуки сохранены; diff-строки ревизий не рендерятся сервером в HTML (base64 payload + DOM через `createElement`/`textContent`); серверные фильтры/пагинация 24/стр сохранены.
- **Три небольших оригинальных улучшения:** command palette (`Ctrl/⌘K`), тихий режим чтения/редактора (`F`), расширенный share-диалог «один главный + вторичные» с явным предупреждением о правах edit-ссылки.
- **Палитры (RIVU-21, D-17):** по умолчанию включена **Classic** — оригинальная палитра f2acec5 (нейтральный графит, индиго `#5e6ad2`, cyan `#0891b2`, оригинальная сова); **Workbench** — прежняя оранжевая палитра B.2 (`#e8855a`/`#b4531f`, геометрический чип-сова) — доступна переключателем «Палитра: Classic / Workbench» в command palette и настройках кабинета (`localStorage.colorPalette`, применяется до отрисовки через `theme-init.js`, `data-palette` на `<html>`). Компоновка, компоненты, радиусы и поведение B.2 не менялись; контраст AA обеих палитр проверен автотестом. Скриншоты — `renders/RIVU-21/`.

---

## 5. Зависимости, изменения контрактов, долг, риски и следующие шаги

### 5.1. Новые зависимости и изменения контрактов

| Изменение | Решение / причина | Где |
| --- | --- | --- |
| `nh3` вместо `bleach` | `bleach` deprecated (6.4.0 — финальный релиз); allow-list сохранён, `<script>`/`<style>` удаляются с содержимым | `requirements.in`, `app/rendering.py`, D-14 |
| `tree-sitter` + `tree-sitter-language-pack` вместо `tree_sitter_languages` | старый пакет заброшен (1.10.2, колёса до Python 3.12); апстрим рекомендует language-pack | `requirements.in`, `app/validation.py`, D-14 |
| `alembic` | формальные миграции, baseline + 0002, entrypoint | `requirements.in`, `migrations/`, D-13 |
| Lock-файлы с SHA-256 | `requirements.in`/`requirements-dev.in` → universal-локи; `--require-hashes` в Docker/CI | `requirements*.txt`, D-14 |
| `playwright` (dev-only) | браузерный smoke в CI; не входит в runtime-лок/образ | `requirements-dev.in`, CI `browser-e2e` |
| `DejaVuSans.ttf` (vendor) | Unicode PDF (кириллица/CJK/эмодзи), лицензия Bitstream Vera/DejaVu | `app/static/vendor/dejavu/` |
| DOMPurify | не добавлялся: выбран серверный `POST /preview` (один pipeline с view) | `app/routers/paste_routes.py`, D-14 |
| Vendor-лицензии | Inter OFL 1.1, CodeMirror MIT, marked MIT, DejaVu; `vendor/README.md` | `app/static/vendor/` |
| Видимость | `pastes.visibility` (`unlisted`/`public`/`private`), legacy → `unlisted`; публичный поиск только `public` без шифрованных/limited/expired | миграция `0002`, `app/access.py`, D-01 |
| Burn/raw | confirm-страница `GET /{slug}`, `POST /open/{slug}`, reveal-cookie 600 с, raw/PDF только в гранте, `no-store`/no OG | `app/security.py`, `app/routers/paste_routes.py`, D-02 |
| Права | edit-ключ = edit/delete, не ownership; первый вошедший редактор — коллаборатор; `POST /edit/{slug}/delete` | `docs/security.md`, D-03 |
| Сессии | новый формат токена (`user_id:issued_at:session_version:session_epoch:nonce` + HMAC); старые cookie недействительны — один повторный вход; logout только POST+CSRF; Secure по схеме | `app/auth.py`, `app/security.py`, D-08 |
| `SECRET_SALT` | fail-closed: пустая/плейсхолдеры отклоняются; production без соли — отказ старта; dev без переменной — эфемерная соль + warning | `app/config.py`, README, D-08 |
| URL/CSP | только `http`/`https` в link/import/bookmarks; legacy-небезопасные ссылки не активны и исправимы; CSP `script-src 'self'` без `unsafe-inline`; `theme-init.js`; wiki вне code | `app/urls.py`, `app/main.py`, D-08 |
| Title-fetch | `ENABLE_TITLE_FETCH` (default on), ThreadPoolExecutor 4 слота, rate limit 10/мин, SSRF-пиннинг, таймаут 3 с | `app/metadata_fetch.py`, D-07 |
| API docs / proxy | `/docs`,`/redoc`,`/openapi.json` off в production (`ENABLE_API_DOCS=1` включает); `PUBLIC_BASE_URL`; Host validation; `FORWARDED_ALLOW_IPS` (Compose default `127.0.0.1`) | `app/config.py`, `app/main.py`, `docker-compose.yml`, D-06 |
| Импорт/экспорт | формат v2 (`version: 2`, `manifest.excluded`/`notes`), v1 импортируется; транзакционность, лимиты, отчёт конфликтов | `app/transfer.py`, D-08/README |
| Ревизии | `event` created/saved/toggled; toggle пишет ревизию; история не обрезается; метрики `scripts/revision_metrics.py` | `docs/revisions.md`, D-05 |
| Reserved slugs | 22 записи (включая `detect-syntax` с RIVU-22, CM-51); legacy-конфликты через `/raw` + переименование | `app/config.py`, D-14/D-18/README |
| PWA | `/sw.js` scope `/`, кэш только `/static/` с версией из `?v=`, offline-заглушка, PNG-иконки; manifest/offline — Classic по умолчанию (`#08090a`/`#f4f4f5`) в RIVU-21, Workbench-знак в precache; B.2-палитра (`#10171b`) была в RIVU-19 | `app/static/sw.js`, `manifest.json`, `offline.html`, D-04 |
| UX-фиксы RIVU-19 | (1) пустые поля publish/edit/login/register/bookmark/note → локализованная ошибка формы (`Form(default="")`) вместо 422 JSON; (2) браузерные 404/403/405/410/429 → HTML `error.html` через `StarletteHTTPException`-обработчик, JSON сохранён для `Accept: application/json`/`/api/`/`/raw/`; (3) контраст AA ≥4.73:1 (`--faint`, `--ok`, `--kind-link-ink`, `--code-faint`, `--tok-c`); (4) overflow 390px и обрезание topbar `/edit` (`screen-edit`); (5) `aria-label` чекбоксов задач; (6) PWA-палитра B.2 | `app/main.py`, `app/i18n.py`, `app/routers/{paste,account,auth}_routes.py`, `app/task_lists.py`, `app/templates/edit.html`, `app/static/{styles.css,manifest.json,offline.html}`, `tests/test_error_pages.py`, `tests/test_tasks.py` |
| Аудит Джеммы §4.1/§4.2 (RIVU-22) | (1) `detect-syntax` добавлен в `SYSTEM_RESERVED_SLUGS` (22 записи), тест рекурсивно разворачивает `_IncludedRouter`; (2) `Open sheet` в `view-head` только на мобильных (`.mob-only`); (3) мобильный кабинет 390 — перенос метаданных и вкладок; (4) `propbar select` до 220px; (5) `/preview` резолвит wiki-ссылки по той же access-политике, что view; (6) `SITE_TAGLINE` по умолчанию локализуется через `site.tagline` EN/RU | `app/config.py`, `app/routers/paste_routes.py`, `app/services.py`, `app/i18n.py`, `app/static/{styles.css,app.js}`, `app/templates/revision_workbench.html`, `tests/test_reserved_slugs.py`, `tests/test_wiki_links.py`, `tests/test_i18n.py`, D-18 |
| Схема/UTC | `visibility`, `session_version`, `session_epoch`, булевы default, `TIMESTAMPTZ` на PG; Alembic обязателен до старта; runtime-DDL удалён | `migrations/`, `app/database.py`, D-13 |

### 5.2. Известные ограничения и остаточный долг

- **Pillow `CVE-2026-137940`** (повторная проверка RIVU-22, 2026-12-30): фикса нет — PyPI latest `13.0.0` (других 13+/14+ версий нет), OSV `GHSA-rr9w-vmjp-9cg9` (affected `introduced: 0` / `last_affected: 13.0.0` — уязвимы все версии ≤13.0.0, понижение не помогает), `pip-audit 2.10.1` по обоим локам: 1 advisory, `pillow 13.0.0`, fix_versions пусты. Уязвимость — SIGFPE в `ImageMath` div/mod (`INT32_MIN / -1`) на mode-`I` изображении из недоверенного TIFF (CWE-190, DoS); приложение не импортирует `PIL`/`ImageMath` (`rg` по `app` — 0 совпадений), не принимает изображения, PDF только текстовый через `fpdf2 2.9.0` (требует Pillow). Путь недостижим; lock не менялся; `dependency-audit` non-blocking; принятие остаточного риска — владелец (CM-44/CM-58, D-18); обновить lock при выходе фикса.
- **Лицензия проекта** — AGPL-3.0 (CM-43 закрыт, D-19).
- **Single-worker rate limits:** in-memory лимитер; multi-worker не поддерживается без внешнего shared-хранилища (задокументировано).
- **Myers/SequenceMatcher:** ограничены edit distance и числом совпадающих пар; на текущих максимумах 0.11–0.66 с; добавить общий бюджет шагов при росте `MAX_CONTENT_SIZE`/нагрузки.
- **Шифрованные пасты:** last-write-wins при совместном редактировании, нужен полный `#key=`-фрагмент; потеря ключа необратима; сервер не видит plaintext/ключ.
- **PDF:** только текст, без подсветки/Markdown; редкие глифы — replacement/ASCII-fallback.
- **PWA:** нет полного offline; кэшируется только статика.
- **Legacy-хвосты и техдолг §4.3:** `marked.min.js` удалён из vendor в RIVU-22 (лицензия `marked/LICENSE.md` сохранена), комментарий «bleach pipeline» в `app.js` исправлен (CM-57); остаются: DNS-таймаут `socket.getaddrinfo` в `app/metadata_fetch.py` (не уважает deadline), размеры `paste_routes.py` (~1.9k строк) и `services.py` (~2.4k), переезд тестового клиента на `httpx2` (`StarletteDeprecationWarning` в pytest — 1 warning), неотслеживаемые SVG в основном клоне владельца (CM-41), `PUBLIC_BASE_URL` рекомендуется в production (без него синтаксически валидный подменённый `Host` может влиять на ссылки поиска, хотя кривой Host отклоняется). Техдолг §4.3 — CM-59, следующая итерация.
- **Обновление существующей БД (RIVU-23, PR #22):** репетиция на копии реальной SQLite-БД `f2acec5` прошла (backup/restore, `alembic upgrade head`, app smoke, повторяемость; [existing-db-rehearsal.md](existing-db-rehearsal.md)). Учесть: первый старт нового приложения удаляет просроченные по времени пасты (в копии — 3 пасты и 3 ревизии, сохранены в backup); после миграции старые сессии инвалидируются (`session_epoch`) — один повторный вход; 2 pre-existing FK-сироты (`paste_revisions` id 33, 34) на миграцию не влияют и не блокер.
- **Авто-ревью Capy на PR #19/#21/#22/#23** не завершилось из-за `insufficient_credits` (findings не записаны; пустые findings ≠ «нет замечаний»); перезапустить при доступных кредитах или проверить diff вручную. Код PR #19/#21/#22/#23 смержен (`db5a6f5`, `9fce464`, `e419aa6`, `5a67ac7`); контрольный diff для Джеммы — `handoffs/rivu-04/final/control-check-diff.patch`.

### 5.3. Риски обновления (с существующей установки)

1. **Миграция legacy-БД:** обязателен backup (`pg_dump -Fc`/копия SQLite) и проверенный restore. `alembic upgrade head` обновляет `f2acec5` и более старые установки без потери данных: `visibility` → `unlisted`, `session_epoch` бэкфилл, булевы default, naive `expire_at` → `TIMESTAMPTZ` UTC на PG, `creator_id`/`last_editor_id` из `owner_id`, синхронизация sequences; повторный запуск идемпотентен. Репетиция на копии реальной SQLite-БД (`f2acec5`, 36 паст / 42 ревизии / 2 пользователя) прошла: backup/restore, `alembic upgrade head` 0001→0002, идемпотентность, app smoke, повторяемость; подробности — [existing-db-rehearsal.md](existing-db-rehearsal.md). Docker-образ мигрирует автоматически в `docker-entrypoint.sh`; локальный запуск требует ручного `alembic upgrade head` до старта (иначе понятная ошибка). Откат — restore backup + предыдущий образ; `alembic downgrade` destructive и только для тестов/стейджинга.
2. **Сессии:** после #6 старые cookie недействительны — все браузеры один раз выходят и входят заново; на копии существующей БД после upgrade `session_epoch` заполнен (RIVU-23), т.е. после production-миграции потребуется один повторный вход. Если установка подозревается в использовании дефолтного `SECRET_SALT`, смена соли также инвалидирует сессии и reveal-гранты (решение владельца).
3. **CSP/URL-валидация:** inline-скрипты/обработчики больше не выполняются (CSP `script-src 'self'`); сторонние встраивания/расширения, полагавшиеся на `unsafe-inline`, могут перестать работать. Ранее сохранённые небезопасные `link`-пасты и закладки не удаляются и не редиректят: показываются как текст с предупреждением, владелец может исправить URL в редакторе/кабинете. Wiki-ссылки внутри `<code>`/`<pre>` больше не раскрываются.
4. **Legacy reserved slugs:** пасты с `search`/`revisions`/`toggle`/`redoc` и др. не удаляются: доступны через `/raw/{slug}`, в кабинете предупреждение и переименование; прямые публичные URL таких паст могли и раньше конфликтовать с маршрутами.
5. **Шифрованные пасты:** формат не менялся; для редактирования нужен полный `#key=`-фрагмент; экспорт v2 хранит только шифротекст; потеря ключа необратима.
6. **Burn/view-limited:** поведение изменилось осознанно — теперь подтверждение «Открыть», raw/PDF только в рамках 600-секундного гранта, `no-store`; ссылки/боты/превью не сжигают материал.
7. **Импорт v2:** свои slug/URL закладок/контент заметок пропускаются идемпотентно; slug другого владельца получает новый slug; истёкшие/невалидные элементы пропускаются и считаются; архив не содержит edit/decryption keys.
8. **Reverse proxy:** обязательно настроить `FORWARDED_ALLOW_IPS` (не `*`), `PUBLIC_BASE_URL` (рекомендуется), HTTPS; иначе `Secure` cookie/rate limit по IP могут работать неверно.
9. **Docker/GHCR:** `main` не тронут; GHCR `latest` обновится только после мержа PR #5 и push в `main`. До этого для стенда используйте локальную сборку `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d` или локальный SQLite.

### 5.4. План следующих шагов

1. **Владелец:** ознакомиться с handoff, матрицей, решениями и [ответом на аудит](audit-response.md); принять решения по лицензии проекта (CM-43) и остаточному Pillow CVE (CM-44/CM-58); проверить живой стенд `http://127.0.0.1:8090` (`mike / rivulet-demo-2026`, §2.4) и скриншоты `renders/RIVU-19/after/` + `renders/RIVU-19/compare/`, `renders/RIVU-22/`.
2. **Независимый аудит Джеммы (контрольная проверка):** проверить diff `9fce464…5a67ac7` из `handoffs/rivu-04/final/control-check-diff.patch` по `control-check-summary.md`; §4.1-1, все пункты §4.2 и косметика §4.3 закрыты в PR #23, репетиция существующей БД — в PR #22, ответ по каждому пункту — `docs/revitalization/audit-response.md`.
3. **Авто-ревью Capy:** перезапустить при доступных кредитах или проверить diff вручную для PR #19/#21/#22/#23 (findings пустые ≠ «нет замечаний»).
4. **После одобрения владельцем:** снять draft с PR #5, смержить `revitalization` → `main` (CI зелёный, ожидаемые ревью без открытых findings), проверить публикацию multi-arch образа в GHCR. Перед production-обновлением — backup, проверенный restore, `alembic upgrade head` (или автоматически через entrypoint), проверка `/healthz` и ключевых slug, мониторинг логов; учесть первый lifespan-cleanup просроченных паст и один повторный вход пользователей после миграции (RIVU-23).
5. **После релиза:** отслеживать выход фикса Pillow и обновить lock (`uv pip compile ... --generate-hashes --universal`); при росте лимитов контента добавить общий бюджет шагов Myers/SequenceMatcher; при необходимости multi-worker — внешний rate limiter; убрать неотслеживаемые SVG в основном клоне владельца; закрыть техдолг §4.3 (DNS-таймаут `getaddrinfo`, размеры `paste_routes.py`/`services.py`, `httpx2` — CM-59); при необходимости разобрать 2 pre-existing FK-сироты из репетиции существующей БД.
---

## 6. Ответ на аудит Джеммы (2026-12-30)

Полный ответ по каждому пункту — [audit-response.md](audit-response.md). Кратко:

- **§4.1-1** (`detect-syntax` + обход роутов) — fixed в PR #23: `SYSTEM_RESERVED_SLUGS` 22 записи, `tests/test_reserved_slugs.py` рекурсивно разворачивает `_IncludedRouter` и падает без записи (`missing=['detect-syntax']`); CM-51/D-18.
- **§4.1-2** (устаревшие шапки) — fixed в этом docs-only PR: финальный содержательный SHA `5a67ac7`, дата 2026-12-30, финальные цифры проверок; матрица 59 строк (54 fixed / 5 deferred), D-01…D-18.
- **§4.2** (5 UI-пунктов) — fixed в PR #23: дубль `Open sheet` (CM-52), мобильный кабинет 390 (CM-53), `propbar` Visibility (CM-54), wiki-ссылки в `/preview` (CM-55), локализация `SITE_TAGLINE` (CM-56); живой Chromium 57/57, 12 PNG + `manifest.json` в `renders/RIVU-22/`.
- **§4.3** — косметика (`marked.min.js`, комментарий) fixed (CM-57); DNS-таймаут/размеры файлов/`httpx2` — deferred (CM-59); Pillow `CVE-2026-137940` — перепроверено, фикса нет, путь недостижим, остаточный риск принимает владелец (CM-58, CM-44, D-18).
- **Апгрейд копии существующей БД + backup/restore** — выполнен в PR #22 (`e419aa6`), [existing-db-rehearsal.md](existing-db-rehearsal.md): оригинал не изменялся, upgrade 0001→0002 идемпотентен, restore и повторный upgrade работают, первый старт удаляет 3 просроченные пасты, старые сессии инвалидируются.
- **Browser E2E + PG rehearsal** — CI PR #23 `d6b8182` (run `52716199007`) и PR #5 `5a67ac7` (run `52718166557`): 7/7 jobs зелёные, включая `postgres` (375 passed, 2 skipped) и `browser-e2e` (2 passed).
- **PR после аудированной головы:** #22 (existing-db-rehearsal, merge `e419aa6`), #23 (audit fixes, merge `5a67ac7`), этот docs-only PR.
- **Открытые остатки:** CM-41 (SVG вне репо), CM-43 (лицензия — вопрос владельца), CM-44/CM-58 (Pillow CVE — принятие остаточного риска владельцем), CM-59 (несрочный долг), авто-ревью Capy падает с `insufficient_credits` на #19/#21/#22/#23 (findings пустые ≠ «нет замечаний»).
