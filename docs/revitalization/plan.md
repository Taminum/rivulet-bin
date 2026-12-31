# RIVU-04 Revitalization — план программы

> **Статус на 2026-12-31: программа закрыта** — релиз `v1.0.0` выпущен, `main` = `7109d6b` (после переписывания истории), лицензия AGPL-3.0, риск Pillow принят (D-19). Документ остаётся историческим планом программы.

Статус на 2026-12-30 (финальная синхронизация RC после аудита Джеммы и мержа PR #22/#23). Источники: ТЗ «RIVU-04 Revitalization» и два ревью (Gemma и Capy RIVU-3), аудит Джеммы 2026-12-30 — копии в `~/.capy/artifacts/captain-rivuet-bin/handoffs/rivu-04/`. Матрица закрытия — [closure-matrix.md](closure-matrix.md), ответ на аудит — [audit-response.md](audit-response.md), продуктовые решения — [decisions.md](decisions.md), handoff-пакет — [handoff.md](handoff.md).

Цель: безопасный, быстрый, узнаваемый self-hosted инструмент для хранения и передачи технической информации, которым приятно пользоваться ежедневно. Это не новый проект и не прототип: сохраняем характер продукта, материалы, прямые ссылки, slug, edit-ссылки, ревизии, закладки, заметки, шифрованные материалы, EN/RU, темы и клавиатурные сценарии. На выходе — единый проверяемый release candidate, а не набор демонстраций и не промежуточный релиз в production.

## Как ведём

- **Интеграционная ветка `revitalization`** от `main` (`f2acec5`). Все PR-ы слайсов идут в `revitalization` (`base: revitalization`) и мержатся туда по мере зелёного CI и разобранного ревью.
- **`main` и GHCR не трогаем** до завершения программы и приёмки владельцем: каждый пуш в `main` публикует `latest` в GHCR. Никаких прямых пушей в `main`, никаких промежуточных релизов.
- **Финальный RC** — PR `revitalization` → `main` (draft открыт: «RIVU-04 Revitalization — release candidate (готов к приёмке владельцем и аудиту Джеммой; не мержить без решения владельца)»). Мерж и выход в production — только решение владельца после независимого аудита Джеммы; команда не ставит финальный штамп «принято».
- **CI:** PR в `main` и `revitalization` запускают `tests.yml` (pytest) и `docker-image.yml` (сборка multi-arch образа без push); push-триггеры — только `main` и теги `v*`. Push в `revitalization` образы не публикует.
- **Проверка слайса:** `pytest -q` + живой запуск `uvicorn app.main:app` на временной SQLite; для P0/P1 — обязательные регрессионные тесты. PostgreSQL и браузерный E2E — отдельным контуром (CI с сервисом PostgreSQL, облачная машина или локально после запуска Docker Desktop); до этого в матрице честно указывается, что PG-сценарий не прогнан.
- **Конфликты:** автор потока rebase-ит ветку на `origin/revitalization` и решает конфликты в своих файлах; общие горячие файлы — через капитана (см. «Границы владения файлами»).
- **Definition of Done слайса:** код + регрессионные тесты; зелёный `pytest`; smoke на живом uvicorn (для пользовательских изменений); обновлённые строки `closure-matrix.md` (статус/PR/тест); при изменении контракта — README/`.env.example`/`decisions.md`; без посторонних рефакторингов; CI зелёный; ревью-находки разобраны.
- **Документы программы** живут в `docs/revitalization/`; финальная актуализация матрицы и handoff-пакета — волна 4.

## Фактическое состояние на 2026-12-30

- `main` = `f2acec5` (не изменялся); **финальный содержательный SHA** `origin/revitalization` = `5a67ac76f0819341243c3abd79036b1b2aee1f40` (merge commit PR #23, RIVU-22: закрытие аудита Джеммы §4.1/§4.2, косметика §4.3, повторная проверка Pillow CVE; код идентичен `d6b8182`), поверх PR #22 (`e419aa6`, docs `existing-db-rehearsal.md`) и PR #21 (`9fce464`, Classic default / Workbench — база аудита). Влиты все слайсы и финальные PR: #2, #3, #4, #6, #7, #8, #9, #10, #11, #12, #13, #14, #15, #16, #17, #18, #19, #20, #21, #22, #23. Финальный SHA RC — голова `revitalization` после мержа docs-only синхронизации (PR #24, docs-only синхронизация RIVU-24, ветка `capy/final-sync`; актуальная голова = PR #5 `headRefOid`).
- **Финальные проверки на `d6b8182`/`5a67ac7`:** pytest SQLite **374 passed, 3 skipped**; PostgreSQL 16 в CI `postgres` — **375 passed, 2 skipped** (включая legacy-rehearsal); `browser-e2e` — **2 passed**; Node-харнессы **10/10, 10/10, 6/6, 4/4**; `ruff` — All checks passed; `pip-audit` — 1 advisory `pillow 13.0.0` / `CVE-2026-137940` (fix versions пусты, остаточный риск). CI на `d6b8182` (PR #23, run `52716199007`) и `5a67ac7` (PR #5, run `52718166557`) — 7/7 jobs зелёные (`lint`, `pytest`, `postgres`, `browser-e2e`, `dependency-audit`, `container-smoke`, `docker`). История: `f58a777` (PR #19) — 360/2 SQLite, 361/1 PG, browser 1 passed; `9fce464` — 371/3 SQLite.
- Оба ревью, ТЗ и аудит Джеммы выполнены на `f2acec583b560f21661adbf441ea4a99ff71bf0d` / `9fce464`; финальная матрица — **59 строк: 55 `fixed-in-branch`, 2 `accepted`, 2 `deferred`** (CM-41, CM-43, CM-44, CM-58, CM-59), 0 `in-progress`; решения D-01…D-18. CM-45…CM-50 — дефекты RIVU-19; CM-51…CM-59 — аудит Джеммы 2026-12-30 и повторная проверка Pillow CVE.
- RIVU-19 (UX B.2 фаза C) выполнен и смержен (PR #19, `f58a777` / merge `db5a6f5`): 6 дефектов исправлены, 10 новых тестов, 198 PNG «после» + `manifest.json` и 30 сравнений «до → после» в `renders/RIVU-19/`, живой стенд `http://127.0.0.1:8090` (`mike / rivulet-demo-2026`; handoff §2.4). RIVU-22 (PR #23, merge `5a67ac7`) закрыл аудит §4.1-1/§4.2/§4.3-косметику, перепроверил Pillow CVE (фикса нет — D-18/CM-58 deferred), добавил CM-51…CM-59, D-18; живой Chromium 57/57, 12 PNG + `manifest.json` в `renders/RIVU-22/`. RIVU-23 (PR #22, merge `e419aa6`) — репетиция обновления копии существующей SQLite-БД `f2acec5` (backup/restore, `alembic upgrade head` 0001→0002, app smoke, повторяемость), `existing-db-rehearsal.md`. Открытый пункт: авто-ревью Capy не завершилось из-за `insufficient_credits` на PR #19/#21/#22/#23 (findings не записаны; пустые findings ≠ «нет замечаний») — перезапустить при доступных кредитах или проверить diff вручную; контрольный пакет для Джеммы — `handoffs/rivu-04/final/control-check-diff.patch` (9fce464…5a67ac7) и `control-check-summary.md`.

## Волны и потоки

### Волна 0 — сделано

| Поток | Результат | PR / коммит |
| --- | --- | --- |
| RIVU-4 | K1 `/search` (expiry + LIKE), K3 CSRF первого визита, K2 `SECRET_SALT` fail-closed, pytest-каркас `tests/`, `tests.yml` | PR #2 → `ab6f4d2` в `revitalization` |
| RIVU-5 | S2 PDF Unicode (DejaVuSans, перенос строк), S1 SSRF в title-fetch (пошаговая валидация, пиннинг IP) | PR #3 → `89288f1` в `revitalization` |

### Волна 1 — сделано

| Поток | Зона | Трек ТЗ | Статус / PR |
| --- | --- | --- | --- |
| RIVU-6 | Фундамент: `docs/revitalization/*` (closure-matrix, plan, decisions), CI-триггеры `revitalization`, draft RC-PR `revitalization` → `main` | процесс | сделано, PR #4 (`999ed0f`), RC-PR #5 |
| RIVU-7 | UX: разбор текущего UI, 3 авторские концепции (прототипы/скриншоты), рекомендация; владелец выбрал B «Пульт» и утвердил B.2 «Refined Workbench» | UX §4 | сделано (артефакты RIVU-7; без PR в репо) |
| RIVU-8 | P0-01: модель видимости `unlisted`/`public`/`private`, единый предикат доступа и срока жизни, поиск, очистка, UI-селектор, тесты | P0-01 | сделано, PR #7 (`a499b43`) |
| RIVU-9 | P0-05 остаток + P1-04 аккаунт: logout POST/CSRF, инвалидация сессий, Secure cookie, права (коллаборатор вместо owner, удаление анонимной по edit-ключу), смена пароля, удаление аккаунта, rate limit, Swagger off, доверенный прокси | P0-05, P1-04 | сделано, PR #6 (`fc0ea5a`) |

### Волна 2 — сделано

| Поток / трек | Зона | Ключевые строки матрицы | PR |
| --- | --- | --- | --- |
| P0-02 | Атомарный расход просмотров (SQLite + PostgreSQL), страница «Открыть», raw/PDF для ограниченных, no-store/Open Graph, гонки slug/ревизий, ревизия при toggle | CM-11, CM-12, CM-13, CM-14, CM-15, CM-22 | PR #8 (`7a63e81`) |
| P0-03 + P0-04 остаток | Строгая валидация URL (link/import/bookmarks), санитизация live-preview, CSP без `unsafe-inline`, title-fetch опционален/асинхронен/ограничен | CM-09, CM-10, CM-42 | PR #10 (`92e456b`) |
| P1-02 | Импорт/экспорт v2 (`is_encrypted`, stickers, ревизии, лимиты, транзакционность), E2E-поток (Save до расшифровки, sessionStorage) | CM-17, CM-18, CM-21 | PR #9 (`e1ac0da`) |
| P1-03 остаток | Live preview под CodeMirror, чек-листы parse/render/toggle, wiki-ссылки вне code, автодетект синтаксиса, retention ревизий | CM-19, CM-22, CM-23, CM-24 | PR #13 (`aa8b300`) + PR #14 (`9d5d1ad`) |
| P1-04 остаток | PWA/SW scope и политика кэша, reserved slugs, пагинация профиля, модалки/Escape/clipboard, i18n-паритет и сырые ключи | CM-25, CM-26, CM-27, CM-28, CM-35 | PR #12 (`c69a374`) |

### Волна 3 — сделано

| Поток / трек | Зона | Ключевые строки матрицы | PR |
| --- | --- | --- | --- |
| P1-01 | Alembic (baseline + миграции), проверка на реальном PostgreSQL, `BOOLEAN`/`TIMESTAMPTZ`, backup/restore, UTC/expiry | CM-16 | PR #11 (`f13a3c8`) |
| P2 | Декомпозиция `services.py`, lifespan, пути статики/шаблонов, lock-файл, ruff/pip-audit, замена заброшенных библиотек после проверки, CI с PostgreSQL и Playwright, README, healthcheck, перф-замеры, лицензии vendor | CM-32, CM-36, CM-37, CM-39, CM-40 | PR #15 (`adf9208`) |
| UX-реализация | B.2 «Refined Workbench»: дизайн-система и основные экраны; кабинет и сравнение ревизий; скриншоты до/после | UX §4 | PR #16 (`237faa0`), PR #17 (`c109d1c`) |

### Волна 4 — финал

- Финальная верификация по обязательной матрице регрессии ТЗ §6 (Auth/CSRF, Access/expiry, Burn, XSS/URL/SSRF, Storage, Editor, PWA, UI) — RIVU-19 выполнен (PR #19, `f58a777` / merge `db5a6f5`): 6 дефектов (CM-45…CM-50), 10 новых тестов, живой Chromium 6/6 харнессов (0 ошибок/overflow на 198 кадрах), 198 PNG «после» + `manifest.json` и 30 сравнений «до → после»; живой стенд — handoff §2.4.
- Актуализация `closure-matrix.md`, `decisions.md`, `plan.md` и handoff-пакет ТЗ §7 под RIVU-19 — в этом документационном PR; чистая установка, smoke, ruff/pip-audit/Node/Playwright и `docker compose config` проверены локально, CI на `f58a777` — 7/7 (360/2 SQLite, 361/1 PG, browser 1 passed).
- Draft RC-PR #5 `revitalization` → `main` остаётся draft и переводится в ready только после независимого аудита Джеммы, закрытия открытых пунктов (авто-ревью PR #19, решения владельца по лицензии/Pillow) и согласования остаточных P1/P2; мерж — владелец. RIVU-19 завершён и больше не блокирует приёмку.

## Границы владения файлами

Правило: один поток владеет файлом в рамках своего PR; горячие файлы (`app/services.py`, `app/routers/paste_routes.py`, `app/static/app.js`, `app/templates/*`, `app/i18n.py`, `app/config.py`, `app/main.py`, `docker-compose.yml`, `README.md`) меняются хирургически, без попутных рефакторингов; полная декомпозиция — только в P2 (волна 3). При пересечении скоупов — координация через капитана и последовательные PR.

| Поток / трек | Основные файлы | Не трогает / ограничения |
| --- | --- | --- |
| RIVU-6 (фундамент) | `docs/revitalization/*`, `.github/workflows/tests.yml`, `.github/workflows/docker-image.yml` | `app/*`, `tests/*`, `README.md`, compose, существующие workflow-джобы не ослаблять |
| RIVU-7 (UX-концепции) | артефакты/прототипы в `~/.capy/work` / handoff капитана; на этапе концепций код приложения не меняет | `app/*` до выбора концепции владельцем |
| RIVU-8 (P0-01) | `app/models.py`, `app/services.py` (visibility/expiry, единый предикат), `app/routers/pages.py`, `app/routers/paste_routes.py` (точки чтения), шаблоны селектора видимости/поиска, `tests/test_visibility*.py`, `tests/test_expiry*.py` | auth/cookies/rate limit (RIVU-9), burn-атомарность/гонки (P0-02); схему БД согласовать с P1-01/Alembic |
| RIVU-9 (P0-05 + P1-04 аккаунт) | `app/auth.py`, `app/config.py` (proxy/docs/Swagger/сессии), `app/services.py` (session/cookies/rate limit/права), `app/routers/auth_routes.py`, `app/routers/account_routes.py`, `app/main.py` (middleware/docs), `docker-compose.yml`, `.env.example`, `README.md` (proxy/сессии), шаблоны login/account, `tests/test_auth*.py`, `tests/test_session*.py`, `tests/test_rate_limit*.py` | visibility (RIVU-8), burn/atomic (P0-02), `reserved_slugs` (P1-04) |
| Волна 2 — P0-02 | `app/routers/paste_routes.py` (view/raw/pdf/toggle/edit), `app/services.py` (view count, slug/revision, no-store), шаблоны страницы «Открыть»/expired, `tests/test_burn*.py`, `tests/test_races*.py` | предикат видимости/expiry — согласовать с RIVU-8 |
| Волна 2 — P0-03 + P0-04 остаток | `app/rendering.py`, `app/validation.py`, `app/static/app.js` (preview), `app/main.py` (CSP), `app/services.py` (URL/title-fetch), `app/routers/paste_routes.py` (link publish/edit), шаблоны (inline-скрипты), `app/static/vendor/*` (санитайзер, если выбран), `tests/test_url*.py`, `tests/test_xss*.py`, `tests/test_ssrf*.py` | не менять бизнес-логику вне URL/XSS/SSRF; CSP не ослаблять |
| Волна 2 — P1-02 | `app/services.py` (transfer/export/import), `app/routers/account_routes.py` (import), `app/static/app.js` (E2E-поток), шаблоны edit/success, `tests/test_transfer*.py`, `tests/test_e2e*.py` | не менять формат шифрования без отдельного решения; сервер не получает plaintext/ключ |
| Волна 2 — P1-03 | `app/rendering.py`, `app/services.py` (markdown features/task lists/wiki/syntax), `app/validation.py`, `app/static/app.js` (CodeMirror/preview/чек-листы/синтаксис), `app/templates/edit.html`, `view.html`, `revisions.html`, `tests/test_markdown*.py`, `tests/test_checklist*.py`, `tests/test_syntax*.py` | безопасный рендер — общий с P0-03; retention согласовать с P0-02 |
| Волна 2 — P1-04 остаток | `app/static/sw.js`, `app/static/manifest.json`, `app/static/icons/*`, `app/templates/base.html`, `app/config.py` (`reserved_slugs`), `app/i18n.py`, `app/templates/*`, `app/services.py` (пагинация профиля), `tests/test_pwa*.py`, `tests/test_i18n*.py` | `app/config.py` — координация с RIVU-9; UX-реализация — отдельно/после |
| Волна 3 — P1-01 | `app/database.py`, `alembic.ini`, `alembic/**`, `app/models.py` (миграции), `tests/test_migrations*.py` | миграции без потери данных; baseline для существующих установок; не менять slug/ID |
| Волна 3 — P2 | `app/services.py` (декомпозиция), `app/main.py` (lifespan/пути), `requirements*.txt`/lock, `pyproject.toml`, `.github/workflows/*` (CI PG/Playwright), `README.md`, `Dockerfile`, `docker-compose*.yml`, `tests/` | CI-триггеры `main`/`revitalization` сохранить; push-триггер только `main`/теги |
| Волна 3 — UX-реализация | `app/templates/*`, `app/static/styles.css`, `app/static/app.js`, `app/static/icons/*` | выполнять после/в координации с функциональными слайсами волны 2; не ломать семантику/доступность/EN/RU |
| Волна 4 | `docs/revitalization/*`, handoff-артефакты, RC-PR | финальная матрица и пакет ТЗ §7 |

## Продуктовые решения

Зафиксированы в [decisions.md](decisions.md): видимость (`unlisted` по умолчанию / `public` явно / `private`), одноразовые и лимитированные просмотры (страница «Открыть», атомарный расход SQLite+PG, raw/PDF только в рамках разрешённого чтения), права анонимного автора (edit-ключ ≠ владение; первый вошедший редактор — коллаборатор), PWA (минимальный безопасный SW, без кэша приватных страниц, полный offline не обещаем), ревизии (история не обрезается по умолчанию, каждое изменение включая toggle фиксируется, retention документируется), Swagger/ReDoc/OpenAPI выключены в production по умолчанию.

## Критерии допуска к независимому аудиту (ТЗ §7)

RC передаётся владельцу и Джемме одним пакетом; команда не ставит себе финальный штамп «принято» — Джемма проверяет реализацию независимо по исходным отчётам, diff, сценарию обновления существующей базы и фактическому UI.

**Допуск:**

- все P0 закрыты и подтверждены;
- нет известных незакрытых дефектов, способных раскрыть данный пользователю контент, сломать обновление или уничтожить данные;
- основные сценарии работают;
- RC пригоден к запуску с чистого окружения;
- все осознанные остаточные P1/P2 открыто перечислены и согласованы;
- критические тесты обязательны.

**Состав handoff-пакета:**

1. Ветка/PR и точный commit SHA; краткий changelog по P0/P1/P2 и UX; полная матрица закрытия обоих отчётов (совпадающие находки — одной строкой с двумя source refs; уникальные не потеряны); решённые продуктовые компромиссы (видимость, burn/raw, права анонимного автора, offline, retention).
2. Инструкция запуска отдельного стенда с fixtures: Docker/PG и локальный SQLite, команда миграции, backout/restore, безопасные dev credentials, ни одного production-ключа; чистая установка проверена по документации.
3. Реальные результаты: test suite, regression/browser E2E, dependency audit, PostgreSQL migration/rollback rehearsal, runtime smoke; явные пропуски и риски, без маскировки failed/skip под «всё зелёное».
4. Скриншоты «до/после»: home/editor, paste view, account, notes/bookmarks, short links, revisions, settings и критичные состояния; desktop/mobile, светлая/тёмная тема; живой стенд для владельца; краткое описание дизайна и отличия от старого шаблонного подхода. Не mockup вместо рабочего интерфейса.
5. Решение по каждой новой зависимости/изменению контракта; список известных ограничений/остаточного долга, риски обновления и план следующих шагов.

## Ограничения среды

- Docker Desktop на устройстве Home (Windows) не запущен → локальный PostgreSQL и сборка образа недоступны; PG-проверки и `container-smoke`/`docker` идут в CI (`postgres:16` service, build + smoke), локально проверены `docker compose config`, SQLite-стенд и Alembic. Docker Compose-конфиг с dev-`.env` валиден; пустой `SECRET_SALT` отклоняется интерполяцией.
- Потоки работают в своих worktree; для локальных прогонов используется свежий venv (`~/.capy/work/rivu-20/venv`, Python 3.11.9) и `.venv` основного клона.
- Боевые `.env`, `pastebin.db`, настоящие paste/edit/decryption keys и пользовательские материалы не читаем и не публикуем; для всех работ — отдельный стенд и синтетические данные. Production не изменяем, деструктивные операции на пользовательских данных не запускаем.
- Ветку `main` и GHCR не трогаем до приёмки RC.

## Открытые вопросы владельцу

- Лицензия проекта: выбрана владельцем — AGPL-3.0, `LICENSE` добавлен (CM-43 закрыт, D-19).
- Остаточный Pillow `CVE-2026-137940`: fix versions нет; требуется явное принятие риска до выхода фикса (CM-44).
- Мерж RC PR #5 `revitalization` → `main` и production-миграция: только после независимого аудита Джеммы и решения владельца (с backup/restore); аудит Джеммы — условный APPROVE, замечания §4.1–§4.2 и косметика §4.3 закрыты в PR #23 (`5a67ac7`), репетиция существующей БД — в PR #22 (`e419aa6`), остаётся открытым авто-ревью Capy на PR #19/#21/#22/#23 (`insufficient_credits`; пустые findings ≠ «нет замечаний»).
- Существующие установки с потенциально дефолтным `SECRET_SALT`: не заявляем компрометацию как факт; при подозрении — ротация соли/инвалидация сессий по решению владельца.
- RIVU-19/RIVU-22: владельцу — посмотреть живой стенд `http://127.0.0.1:8090` (`mike / rivulet-demo-2026`, handoff §2.4) и скриншоты `renders/RIVU-19/after/` + `renders/RIVU-19/compare/`, `renders/RIVU-22/`; открытый пункт — перезапустить авто-ревью Capy на PR #19/#21/#22/#23 при доступных кредитах или проверить diff вручную; Джемме передан контрольный пакет `handoffs/rivu-04/final/control-check-diff.patch` и `control-check-summary.md`.
