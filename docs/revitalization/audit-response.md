# Ответ на аудит Джеммы (2026-12-30)

**Объект аудита:** `origin/revitalization` на `9fce4644c2cac8a9fd44779992f554d286df1a9e` (PR #21, Classic default / Workbench), база — `main` `f2acec5`. Вердикт аудита: **условный APPROVE** — закрыть §4.1–§4.2, задокументировать §4.3, принять решения по §5.

**Финальное состояние:** `5a67ac76f0819341243c3abd79036b1b2aee1f40` — merge commit PR #23 (RIVU-22: закрытие замечаний аудита §4.1/§4.2, косметика §4.3, повторная проверка Pillow CVE; код идентичен `d6b818218c0b5cc2f9e24403c457e03763ac61f3`), поверх PR #22 (`e419aa656c36d37fdba411508ffb17dc1cfd4f04`, docs `existing-db-rehearsal.md`) и PR #21 (`9fce464`). Поверх — docs-only PR #24 (синхронизация RIVU-24, ветка `capy/final-sync`); актуальная голова ветки — PR #5 `headRefOid`.

**Дата ответа:** 2026-12-30.  
**Пакет документов:** [handoff.md](handoff.md), [closure-matrix.md](closure-matrix.md), [decisions.md](decisions.md), [existing-db-rehearsal.md](existing-db-rehearsal.md), [plan.md](plan.md).

## Сводка

| Пункт аудита | Статус | Закрыто в | Доказательства |
| --- | --- | --- | --- |
| §4.1-1: `detect-syntax` не в `SYSTEM_RESERVED_SLUGS`, тест не обходит роутеры FastAPI 0.170 | fixed | PR #23 (`d6b8182`, merge `5a67ac7`), CM-51, D-18 | `app/config.py` (22 записи reserved), `tests/test_reserved_slugs.py` (рекурсивный `_iter_route_paths`, `REQUIRED_RESERVED` с `detect-syntax`; 5 passed); тест падает без записи в reserved (`missing=['detect-syntax']`) |
| §4.1-2: устаревшие шапки `handoff.md` и `closure-matrix.md` (`db5a6f5`, 360/361) | fixed | этот docs-only PR | Шапки синхронизированы: финальный содержательный SHA `5a67ac7`, дата 2026-12-30, цифры финальных проверок (SQLite 374/3, PG CI 375/2, browser-e2e 2 passed, node 10/10 + 10/10 + 6/6 + 4/4, ruff clean); матрица — 59 строк (54 fixed / 5 deferred), решения D-01…D-18 |
| §4.2-1: дубль кнопки `Open sheet` на 1440 | fixed | PR #23, CM-52 | `revision_workbench.html` (`mob-only`), `styles.css` (`.btn.mob-only`); живой Chromium 57/57, 0 ошибок; `renders/RIVU-22/revisions-{en,ru}-dark-{1440,390}.png` |
| §4.2-2: мобильный кабинет 390px (обрез метаданных, скрытая вкладка) | fixed | PR #23, CM-53 | `styles.css` (`min-width: 0`, `overflow-wrap: anywhere`, `flex-wrap: wrap` для вкладок); замеры EN/RU 390; `renders/RIVU-22/account-{en,ru}-dark-390.png` |
| §4.2-3: `propbar` — обрезанный селект Visibility | fixed | PR #23, CM-54 | `styles.css` (`max-width: 220px`); EN 105.9/133 px, RU 171.3/194 px, `scrollWidth==clientWidth`; `renders/RIVU-22/edit-propbar-{en,ru}-dark-1440.png` |
| §4.2-4: `[[slug]]` в `/preview` сырым текстом | fixed | PR #23, CM-55 | `paste_routes.py` + `app.js` (тот же access-aware `apply_wiki_links`); `tests/test_wiki_links.py::test_preview_resolves_wiki_links_with_same_access_policy_as_view`; `renders/RIVU-22/preview-wiki-links-ru-dark-1440.png` |
| §4.2-5: английский `SITE_TAGLINE` в русском UI | fixed | PR #23, CM-56 | `config.py`, `services.py`, `i18n.py` (`site.tagline` EN/RU); `tests/test_i18n.py::test_default_tagline_is_localized_and_env_override_is_preserved`; `renders/RIVU-22/confirm-burn-ru-dark-1440.png` |
| §4.3: косметика (`marked.min.js`, комментарий «bleach pipeline») | fixed | PR #23, CM-57 | `tests/test_engineering.py::test_unused_marked_bundle_is_removed`; `node --check app/static/app.js`; `marked/LICENSE.md` сохранён |
| §4.3: несрочный техдолг (DNS-таймаут, размеры файлов, `httpx2`) | deferred | CM-59 | Задокументировано; поведение не менялось; 1 warning `StarletteDeprecationWarning` остаётся в pytest |
| Pillow `CVE-2026-137940` (GHSA-rr9w-vmjp-9cg9) | deferred / остаточный риск | D-18, CM-58 (CM-44 остаётся deferred) | Повторная проверка 2026-12-30: фикса нет, latest `13.0.0`, OSV affected ≤13.0.0, `pip-audit` fix_versions пусты; PIL/ImageMath не импортируются; принятие риска — владелец |
| Апгрейд копии существующей БД + backup/restore | done | PR #22 (`e419aa6`), `docs/revitalization/existing-db-rehearsal.md` | Before/after counts и хэши, backup/restore, `alembic upgrade head` 0001→0002, идемпотентность, app smoke; оригинал не изменялся (SHA-256 `f5342aeb…ffcc`) |
| Browser E2E + PostgreSQL rehearsal на финальной версии | done | CI PR #23 `d6b8182` run `52716199007` (7/7), CI PR #5 `5a67ac7` run `52718166557` (7/7) | `pytest` 374 passed / 3 skipped (36.37 с), `postgres` 375 passed / 2 skipped (59.23 с, включая legacy rehearsal), `browser-e2e` 2 passed (11.90 с), `lint` All checks passed, `dependency-audit` 1 advisory pillow (non-blocking), `container-smoke`, `docker` |

## §4.1. Средние замечания

### §4.1-1. `detect-syntax` и обход роутеров в `test_reserved_slugs.py`

- **Изменено:** `app/config.py` — `detect-syntax` добавлен в `SYSTEM_RESERVED_SLUGS` (итого 22 записи). `tests/test_reserved_slugs.py` — `REQUIRED_RESERVED` дополнен `detect-syntax`; добавлен рекурсивный обход `_iter_route_paths(routes, prefix)`, который разворачивает контейнеры FastAPI 0.170 `_IncludedRouter` (`original_router.routes` + `include_context.prefix`), собирает все top-level сегменты и проверяет их наличие в reserved; отдельно фиксирует, что `detect-syntax`, `preview`, `publish`, `revisions`, `account`, `raw` реально найдены обходом.
- **Доказательство:** при временном удалении `detect-syntax` из `SYSTEM_RESERVED_SLUGS` и `REQUIRED_RESERVED` тест падает с `assert not {'detect-syntax'}` (`top-level routes missing from reserved_slugs: ['detect-syntax']`); при возврате только конфига без `REQUIRED_RESERVED` — падает на `REQUIRED_RESERVED.issubset`. После восстановления `tests/test_reserved_slugs.py` — **5 passed**; полный `pytest -q` — **374 passed, 3 skipped**.
- **Где:** CM-51, D-18; PR #23.

### §4.1-2. Рассинхрон шапок `handoff.md` и `closure-matrix.md`

- **Изменено (этот docs-only PR):** в шапках `handoff.md`, `closure-matrix.md` и блоке «Фактическое состояние» `plan.md` зафиксированы финальный содержательный SHA `5a67ac76f0819341243c3abd79036b1b2aee1f40` (merge PR #23), PR #22 (`e419aa6`) и PR #21 (`9fce464`), дата 2026-12-30, пометка о docs-синхронизации поверх: PR #24 (docs-only синхронизация RIVU-24, ветка `capy/final-sync`); актуальная голова ветки = PR #5 `headRefOid`.
- **Цифры сверены с CI и локальным прогоном:** pytest SQLite **374 passed, 3 skipped** (CI 36.37 с; локально 84.41 с); pytest PostgreSQL 16 в CI **375 passed, 2 skipped** (59.23 с, включая legacy-rehearsal); browser smoke **2 passed**; Node-харнессы **10/10, 10/10, 6/6, 4/4**; `ruff` — **All checks passed**; `pip-audit` — 1 advisory `pillow 13.0.0` / `CVE-2026-137940` (fix versions пусты, остаточный риск); CI на `d6b8182` (PR #23, run `52716199007`) и на `5a67ac7` (PR #5, run `52718166557`) — **7/7 jobs green**.
- **Матрица:** скриптовая сверка `closure-matrix.md` — 59 строк (`CM-01`…`CM-59`, без пропусков и дублей), **55 `fixed-in-branch` / 2 `accepted` / 2 `deferred`**; `deferred`: CM-41, CM-43, CM-44, CM-58, CM-59. `decisions.md` — D-01…D-18.

## §4.2. Мелкие UI-заусенцы (все закрыты в PR #23 и проверены живым Chromium)

1. **Дубль `Open sheet` на экране ревизий (1440).** `app/templates/revision_workbench.html`: кнопка в `view-head` получила класс `mob-only`; `app/static/styles.css`: `.btn.mob-only { display: none }` и показ `display: inline-flex` при `≤760px`. На 1440 видна одна кнопка в topbar (`view-head` скрыт), на 390 — одна в `view-head` (topbar `.desk` скрыт). Скриншоты: `renders/RIVU-22/revisions-en-dark-1440.png`, `revisions-ru-dark-1440.png`, `revisions-en-dark-390.png`, `revisions-ru-dark-390.png`. CM-52.
2. **Мобильный кабинет 390px.** `styles.css`: `.acc-head > div { min-width: 0 }`, `.acc-head .sub { overflow-wrap: anywhere }`, сняты `max-height: 34px; overflow: hidden` у `.acc-head .sub` при `≤420px`; на `≤760px` `.acc-tabs-row` и `.seg-tabs` переносятся (`flex-wrap: wrap`, `overflow: visible`, `row-gap: 2px`) — все 6 вкладок видны в две строки. Замеры EN/RU 390: metadata `scrollWidth==clientWidth` (246/246 EN, 206/206 RU), `scrollHeight==clientHeight` (48/48), `sub.right <= 390`; все вкладки в пределах вьюпорта; `overflow=0`. Скриншоты: `renders/RIVU-22/account-en-dark-390.png`, `account-ru-dark-390.png`. CM-53.
3. **Селект Visibility в `propbar` редактора.** `styles.css`: `.prop select { max-width: 112px → 220px }` при `width: auto`. EN: `Public (searchable)` 105.9 px в select 133 px; RU: максимум `Приватный (только владелец)` 171.3 px в select 194 px; `propbar.scrollWidth == clientWidth` (1425) на 1440. Скриншоты: `renders/RIVU-22/edit-propbar-en-dark-1440.png`, `edit-propbar-ru-dark-1440.png`. CM-54.
4. **Wiki-ссылки в `/preview`.** `app/routers/paste_routes.py`: `POST /preview` принимает `key: str = Form(default="")`, получает `session`, `current_user`, `language` и вызывает `render_markdown` → `apply_wiki_links(rendered, session, current_user, key or None, language=current_language)` → `apply_task_lists(..., False)` — тот же access-aware lookup (`active_paste_conditions()` + `can_read_paste`), что во view/ревизиях; `app/static/app.js` передаёт `key` из формы edit. Приватные/истёкшие/несуществующие цели рендерятся одинаковым `<span class="wiki-link-broken" title="wiki.not_found">slug</span>` без утечки существования/заголовка/содержимого; `<code>`/fence не трогаются. Тест: `tests/test_wiki_links.py::test_preview_resolves_wiki_links_with_same_access_policy_as_view` (анонимный читатель, владелец, держатель ключа). Живой Chromium подтвердил совпадение preview и view на синтетической пасте `wiki-preview-demo`; скриншот `renders/RIVU-22/preview-wiki-links-ru-dark-1440.png`. CM-55.
5. **`SITE_TAGLINE` в русском UI.** `app/config.py`: `Settings.tagline: str | None`, `None` если `SITE_TAGLINE` не задан или пуст/пробельный; при заданном env сохраняется как задано. `app/services.py`: `_base_context` подставляет `settings.tagline or translate(language, "site.tagline")`; в `app/i18n.py` добавлен ключ `site.tagline` EN/RU. Локализуются `confirm-burn` (через `base.html`: meta description + statusbar), `auth.html` и остальные страницы. `.env.example` больше не задаёт дефолт (закомментирован), README уточняет. Тест: `tests/test_i18n.py::test_default_tagline_is_localized_and_env_override_is_preserved` (RU/EN на `/`, confirm-burn RU + meta description, override env в обоих языках). Скриншот `renders/RIVU-22/confirm-burn-ru-dark-1440.png` — русский tagline в statusbar и meta. CM-56.

Итог живой проверки RIVU-22: стенд `127.0.0.1:8022`, **57/57 проверок**, 0 console/page/request errors, 0 CSP violations, 0 горизонтального overflow на 1440 и 390; 12 PNG + `manifest.json` в `renders/RIVU-22/`.

## §4.3. Несрочный техдолг и косметика

- **Косметика (fixed, CM-57):** удалён неиспользуемый `app/static/vendor/marked/marked.min.js` (`marked/LICENSE.md` и запись в `app/static/vendor/README.md` сохранены); комментарий «bleach pipeline» в `app/static/app.js` заменён на `markdown + nh3 pipeline`. Тест `tests/test_engineering.py::test_unused_marked_bundle_is_removed`; `node --check app/static/app.js` OK.
- **Отложенный техдолг (deferred, CM-59):** DNS-таймаут `socket.getaddrinfo` в `app/metadata_fetch.py` (не уважает deadline), размеры `paste_routes.py` (~1.9k строк) и `services.py` (~2.4k), переезд тестового клиента на `httpx2` (`StarletteDeprecationWarning` — 1 warning в pytest). Осознанно вне объёма финальной полировки; вынести в следующую итерацию.
- **Pillow `CVE-2026-137940` (deferred, CM-58; CM-44 остаётся deferred; D-18):** повторная проверка 2026-12-30 — исправления нет. `pip index versions pillow`: установлен и последний `13.0.0`; PyPI JSON: latest `13.0.0` (выпущен 2026-10-16), других версий 13+/14+ нет; OSV `GHSA-rr9w-vmjp-9cg9` / `CVE-2026-137940`: affected range `introduced: 0`, `last_affected: 13.0.0` — уязвимы все версии ≤13.0.0, понижение не помогает; `pip-audit 2.10.1 -r requirements.txt` и `-r requirements-dev.txt`: по 1 advisory, `pillow 13.0.0`, `fix_versions` пусты. Уязвимость — SIGFPE в `ImageMath` div/mod (`INT32_MIN / -1`) на mode-`I` изображении из недоверенного TIFF (CWE-190, DoS). В приложении `PIL`/`ImageMath` не импортируются (`rg` по `app` — 0 совпадений), изображения не принимаются и не обрабатываются, PDF генерируется только текстом через `fpdf2 2.9.0` (требует Pillow `!=9.2.*,>=8.3.2`). Затронутый код-путь недостижим; lock-файлы не менялись; `dependency-audit` остаётся non-blocking; обновить lock при выходе фикса. **Принятие остаточного риска — владелец.**

## Апгрейд копии существующей БД и backup/restore (PR #22, RIVU-23)

Выполнено на копии существующей SQLite-БД (`pastebin.db` из основного клона, 147 456 байт, mtime 2026-07-16 21:54, схема эпохи `f2acec5` pre-Alembic); оригинал не изменялся (SHA-256 `f5342aeb…ffcc` до и после, `-wal`/`-shm` не создавались, боевой `.env` не читался). Подробный документ — [existing-db-rehearsal.md](existing-db-rehearsal.md).

- **Before:** 8 таблиц: `users` 2, `pastes` 36, `paste_revisions` 42, `paste_links` 2, `stickers` 1, `paste_collaborators` 0, `bookmarks` 2, `notes` 2; `integrity_check` ok; `foreign_key_check` — 2 **pre-existing** нарушения (`paste_revisions` id 33, 34 ссылаются на отсутствующие `pastes` id 31, 32); 3 просроченные по `expire_at` пасты с 3 ревизиями.
- **Backup:** `sqlite3` CLI отсутствует — использован `sqlite3.Connection.backup()` + побайтовая raw-копия. `backup/pastebin-backup-20261230.db` (147 456 б, SHA-256 `c5d37a96…c03f`) открывается, `integrity_check` ok; схема, counts, stats и хэши содержимого совпадают с эталоном; `backup/pastebin-pristine-raw.db` побайтово равен эталону.
- **Upgrade:** `alembic upgrade head` на `upgrade/pastebin.db` → `0001_baseline` → `0002_revitalization_schema`, `current` = `0002_revitalization_schema (head)`, rc=0; повторный `upgrade head` — no-op, SHA файла не изменился. Все counts и хэши legacy-колонок совпали (ни одно legacy-значение не изменено); `visibility` = `unlisted` у всех 36 паст; `session_version` = 0 и `session_epoch` (32 hex, 2 уникальных) заполнены у обеих записей; `is_encrypted` 3 true / 33 false / 0 NULL; `is_url` 10 true / 26 false; `alembic_version` = 1 строка; `integrity_check` ok; FK-нарушения — те же 2 pre-existing.
- **App smoke на клоне upgraded-копии:** `/healthz` 200 `{"status":"ok"}`, `/` 200, `/search` 200, `/search?q=test` 200, существующая активная паста: view 200 и raw 200. Первый `lifespan`-cleanup удалил 3 просроченные пасты и их 3 ревизии (ожидаемо): `pastes` 36→33, `paste_revisions` 42→39; integrity ok, FK — те же 2 pre-existing.
- **Restore:** backup → `restore/pastebin.db` (SHA `c5d37a96…c03f`); integrity ok; counts/колонки/индексы/stats/хэши содержимого совпадают с before-state; `alembic_version` нет, `alembic current` пусто. Повторный upgrade → head, второй запуск no-op; counts/схема/stats/legacy-хэши совпадают с первым upgrade (отличаются только SHA файла и случайные значения `session_epoch` — by design). Повторный app smoke: те же статусы и counts (33/39). Повторяемость подтверждена.
- **Что учесть при production-обновлении:** первый старт нового приложения удалит просроченные по времени пасты (в проверенной копии — 3 пасты и 3 ревизии; сохранены в backup); после миграции старые сессии инвалидируются (`session_epoch`) — пользователям потребуется один раз войти заново; 2 pre-existing осиротевшие ревизии (id 33, 34) на миграцию и запуск не влияют, не блокер, можно разобрать отдельно. Production-миграция без разрешения владельца не выполнялась.

## Browser E2E и PostgreSQL rehearsal на финальной версии

- **CI PR #23 на `d6b8182` (run [`52716199007`](https://github.com/Taminum/rivulet-bin/actions/runs/52716199007)):** 7/7 jobs зелёные — `lint` (All checks passed), `pytest` (SQLite **374 passed, 3 skipped**, 36.37 с), `postgres` (**375 passed, 2 skipped**, 59.23 с, включая legacy-rehearsal `test_postgres_legacy_migration_backup_and_restore`), `browser-e2e` (**2 passed**, 11.90 с), `dependency-audit` (1 advisory `pillow 13.0.0` `CVE-2026-137940`, non-blocking), `container-smoke`, `docker`.
- **CI PR #5 на `5a67ac7` (merge head, run [`52718166557`](https://github.com/Taminum/rivulet-bin/actions/runs/52718166557)):** 7/7 jobs зелёные.
- **Локально (RIVU-22, `d6b8182`):** `RUN_BROWSER_E2E=1 pytest tests/test_browser_smoke.py -q` — **2 passed** (11.64 с); живой Chromium на стенде `127.0.0.1:8022` — 57/57 проверок, 0 console/page/request errors, 0 CSP violations, 0 overflow; 12 PNG + `manifest.json` в `renders/RIVU-22/`.
- **PG rehearsal:** локальный Docker daemon на устройстве Home недоступен (задокументированное ограничение), поэтому PostgreSQL-репетиция выполняется в CI job `postgres` на `postgres:16` (legacy-схема → backup до → `upgrade head` → проверка всех сущностей → повторный upgrade → backup после → restore в чистую БД → проверка + вставка новой строки). Финальные прогоны на `d6b8182` и `5a67ac7` зелёные.

## PR после аудированной головы

| PR | Head → merge | Содержимое |
| --- | --- | --- |
| #22 | `9a1d6ce` → `e419aa6` | docs-only: `docs/revitalization/existing-db-rehearsal.md` (репетиция обновления копии существующей SQLite-БД, backup/restore) |
| #23 | `d6b8182` → `5a67ac7` | Закрытие аудита: §4.1-1, все 5 пунктов §4.2, косметика §4.3; повторная проверка Pillow CVE (D-18); строки CM-51…CM-59; 18 файлов, `+224/−46` |
| PR #24 (docs-only синхронизация RIVU-24, ветка `capy/final-sync`) | docs-only | Синхронизация шапок `handoff.md`/`closure-matrix.md`/`plan.md`, `audit-response.md`, обновление копий в `handoffs/rivu-04/final/`, контрольный diff-пакет для Джеммы (`control-check-diff.patch`, `control-check-summary.md`) |

Draft RC PR #5 (`revitalization` → `main`) не изменялся в теле/статусе и не мержился; актуальная голова ветки — PR #5 `headRefOid` (`gh pr view 5 --repo Taminum/rivulet-bin --json headRefOid`).

## Открытые остатки и решения владельца

- **CM-41 (deferred):** неотслеживаемые SVG-файлы в основном клоне владельца вне репозитория (в git/worktree отсутствуют; на RC не влияет).
- **CM-43 (fixed-in-branch, 2026-12-31):** владелец выбрал AGPL-3.0; `LICENSE` добавлен, README/vendor/OCI-label обновлены (D-19).
- **CM-44 / CM-58 (deferred):** принятие остаточного риска по Pillow `CVE-2026-137940`; фикса нет, путь `ImageMath`/недоверенные изображения недостижим; обновить lock при выходе исправленной версии.
- **CM-59 (deferred):** несрочный техдолг §4.3 — DNS-таймаут `getaddrinfo` в `metadata_fetch.py`, размеры `paste_routes.py`/`services.py`, переезд тестового клиента на `httpx2` (1 warning `StarletteDeprecationWarning`).
- **Авто-ревью Capy:** не завершилось с `insufficient_credits` на PR #19, #21, #22, #23 — findings пустые, но это **не** означает отсутствие замечаний; требуется ручная проверка diff или перезапуск при доступных кредитах. Контрольный diff-пакет для Джеммы: `~/.capy/artifacts/captain-rivuet-bin/handoffs/rivu-04/final/control-check-diff.patch` (9fce464…5a67ac7) и `control-check-summary.md`.
- **Production:** миграция production не выполнялась; перед обновлением — backup, проверенный restore, `alembic upgrade head` (или автоматически через `docker-entrypoint.sh`), проверка `/healthz` и ключевых slug. Draft PR #5 не снимать и не мержить без решения владельца.

## Как воспроизвести проверки

```bash
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements-dev.txt

pytest -q
RUN_BROWSER_E2E=1 pytest tests/test_browser_smoke.py -q
node tests/e2e_js_harness.mjs
node tests/editor_js_harness.mjs
node tests/sw_harness.mjs
node tests/theme_init_harness.mjs
ruff check app tests scripts migrations
pip-audit -r requirements.txt
pip-audit -r requirements-dev.txt
```

PostgreSQL: CI job `postgres` (`postgres:16` + `postgresql-client-16`, `TEST_DATABASE_URL=postgresql+psycopg://...`) — включает `tests/test_pg_migration_rehearsal.py`; локально требуется запущенный PostgreSQL 16. Контрольный diff: `git diff 9fce4644c2cac8a9fd44779992f554d286df1a9e..5a67ac76f0819341243c3abd79036b1b2aee1f40`.

## Артефакты

- `reports/RIVU-22.md`, `reports/RIVU-23.md`, `reports/RIVU-24.md`.
- `renders/RIVU-22/` — 12 PNG + `manifest.json` (живой Chromium RIVU-22, 57/57 проверок).
- `docs/revitalization/existing-db-rehearsal.md` (в репо и в `handoffs/rivu-04/final/`).
- `handoffs/rivu-04/final/revitalization_audit.md` — исходный аудит.
- `handoffs/rivu-04/final/control-check-diff.patch`, `control-check-summary.md`.
- `handoffs/rivu-04/final/{handoff,closure-matrix,decisions,existing-db-rehearsal,audit-response}.md` — актуальные копии из репо.

> **2026-12-31:** владелец принял остаточный риск Pillow (CM-44/CM-58 → `accepted`, D-19), выбрал лицензию AGPL-3.0 (CM-43 → `fixed-in-branch`), программа закрыта релизом `v1.0.0`.
