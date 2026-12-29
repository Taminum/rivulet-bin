# RIVU-04 Revitalization — план программы

Статус на 2026-12-29. Источники: ТЗ «RIVU-04 Revitalization» и два ревью (Gemma и Capy RIVU-3) — копии в `~/.capy/artifacts/captain-rivuet-bin/handoffs/rivu-04/`. Матрица закрытия — [closure-matrix.md](closure-matrix.md), продуктовые решения — [decisions.md](decisions.md).

Цель: безопасный, быстрый, узнаваемый self-hosted инструмент для хранения и передачи технической информации, которым приятно пользоваться ежедневно. Это не новый проект и не прототип: сохраняем характер продукта, материалы, прямые ссылки, slug, edit-ссылки, ревизии, закладки, заметки, шифрованные материалы, EN/RU, темы и клавиатурные сценарии. На выходе — единый проверяемый release candidate, а не набор демонстраций и не промежуточный релиз в production.

## Как ведём

- **Интеграционная ветка `revitalization`** от `main` (`f2acec5`). Все PR-ы слайсов идут в `revitalization` (`base: revitalization`) и мержатся туда по мере зелёного CI и разобранного ревью.
- **`main` и GHCR не трогаем** до завершения программы и приёмки владельцем: каждый пуш в `main` публикует `latest` в GHCR. Никаких прямых пушей в `main`, никаких промежуточных релизов.
- **Финальный RC** — PR `revitalization` → `main` (draft открыт: «RIVU-04 Revitalization — release candidate (in progress)»). Мерж и выход в production — только решение владельца после независимого аудита Джеммы; команда не ставит финальный штамп «принято».
- **CI:** PR в `main` и `revitalization` запускают `tests.yml` (pytest) и `docker-image.yml` (сборка multi-arch образа без push); push-триггеры — только `main` и теги `v*`. Push в `revitalization` образы не публикует.
- **Проверка слайса:** `pytest -q` + живой запуск `uvicorn app.main:app` на временной SQLite; для P0/P1 — обязательные регрессионные тесты. PostgreSQL и браузерный E2E — отдельным контуром (CI с сервисом PostgreSQL, облачная машина или локально после запуска Docker Desktop); до этого в матрице честно указывается, что PG-сценарий не прогнан.
- **Конфликты:** автор потока rebase-ит ветку на `origin/revitalization` и решает конфликты в своих файлах; общие горячие файлы — через капитана (см. «Границы владения файлами»).
- **Definition of Done слайса:** код + регрессионные тесты; зелёный `pytest`; smoke на живом uvicorn (для пользовательских изменений); обновлённые строки `closure-matrix.md` (статус/PR/тест); при изменении контракта — README/`.env.example`/`decisions.md`; без посторонних рефакторингов; CI зелёный; ревью-находки разобраны.
- **Документы программы** живут в `docs/revitalization/`; финальная актуализация матрицы и handoff-пакета — волна 4.

## Фактическое состояние на 2026-12-29

- `main` = `f2acec5`; `origin/revitalization` = `89288f1` = `f2acec5` + `ab6f4d2` (PR #2) + `89288f1` (PR #3).
- `pytest -q` на `89288f1`: 18 passed (test_config — 10, test_csrf — 3, test_search — 5).
- Оба ревью и ТЗ выполнены на `f2acec583b560f21661adbf441ea4a99ff71bf0d`; `closure-matrix.md` фиксирует расхождения с текущим состоянием ветки.

## Волны и потоки

### Волна 0 — сделано

| Поток | Результат | PR / коммит |
| --- | --- | --- |
| RIVU-4 | K1 `/search` (expiry + LIKE), K3 CSRF первого визита, K2 `SECRET_SALT` fail-closed, pytest-каркас `tests/`, `tests.yml` | PR #2 → `ab6f4d2` в `revitalization` |
| RIVU-5 | S2 PDF Unicode (DejaVuSans, перенос строк), S1 SSRF в title-fetch (пошаговая валидация, пиннинг IP) | PR #3 → `89288f1` в `revitalization` |

### Волна 1 — в работе

| Поток | Зона | Трек ТЗ | Статус |
| --- | --- | --- | --- |
| RIVU-6 | Фундамент: `docs/revitalization/*` (closure-matrix, plan, decisions), CI-триггеры `revitalization`, draft RC-PR `revitalization` → `main` | процесс | в работе (этот поток) |
| RIVU-7 | UX: разбор текущего UI, 2–3 существенно разные авторские концепции (прототипы/скриншоты), рекомендация; выбор концепции — за владельцем | UX §4 | в работе |
| RIVU-8 | P0-01: модель видимости `unlisted`/`public`/`private`, единый предикат доступа и срока жизни, поиск, очистка, UI-селектор, тесты | P0-01 | в работе |
| RIVU-9 | P0-05 остаток + P1-04 аккаунт: logout POST/CSRF, инвалидация сессий, Secure cookie, права (коллаборатор вместо owner, удаление анонимной по edit-ключу), смена пароля, удаление аккаунта, rate limit, Swagger off, доверенный прокси | P0-05, P1-04 | в работе |

### Волна 2 — следующая

| Поток / трек | Зона | Ключевые строки матрицы |
| --- | --- | --- |
| P0-02 | Атомарный расход просмотров (SQLite + PostgreSQL), страница «Открыть», raw/PDF для ограниченных, no-store/Open Graph, гонки slug/ревизий, ревизия при toggle | CM-11, CM-12, CM-13, CM-14, CM-15, CM-22 |
| P0-03 + P0-04 остаток | Строгая валидация URL (link/import/bookmarks), санитизация live-preview, CSP без `unsafe-inline`, title-fetch опционален/асинхронен/ограничен | CM-09, CM-10, CM-42 |
| P1-02 | Импорт/экспорт v2 (`is_encrypted`, stickers, ревизии, лимиты, транзакционность), E2E-поток (Save до расшифровки, sessionStorage) | CM-17, CM-18, CM-21 |
| P1-03 остаток | Live preview под CodeMirror, чек-листы parse/render/toggle, wiki-ссылки вне code, автодетект синтаксиса, retention ревизий | CM-19, CM-22, CM-23, CM-24 |
| P1-04 остаток | PWA/SW scope и политика кэша, reserved slugs, пагинация профиля, модалки/Escape/clipboard, i18n-паритет и сырые ключи | CM-25, CM-26, CM-27, CM-28, CM-35 |

### Волна 3

| Поток / трек | Зона | Ключевые строки матрицы |
| --- | --- | --- |
| P1-01 | Alembic (baseline + миграции), проверка на реальном PostgreSQL, `BOOLEAN`/`TIMESTAMPTZ`, backup/restore, UTC/expiry | CM-16 |
| P2 | Декомпозиция `services.py`, lifespan, пути статики/шаблонов, lock-файл, ruff/pip-audit, замена заброшенных библиотек после проверки, CI с PostgreSQL и Playwright, README, healthcheck, перф-замеры, лицензии vendor | CM-32, CM-36, CM-37, CM-39, CM-40 |
| UX-реализация | Реализация выбранной концепции: шаблоны/CSS/JS, скриншоты до/после, живой стенд | UX §4 |

### Волна 4 — финал

- Финальная верификация по обязательной матрице регрессии ТЗ §6 (Auth/CSRF, Access/expiry, Burn, XSS/URL/SSRF, Storage, Editor, PWA, UI).
- Актуализация `closure-matrix.md` (все строки, тесты, остаточный долг) и handoff-пакет ТЗ §7.
- Draft RC-PR `revitalization` → `main` переводится в ready только после закрытия всех P0 и согласования остаточных P1/P2; мерж — владелец после независимого аудита Джеммы.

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

- Docker Desktop на устройстве Home (Windows) не запущен → локальный PostgreSQL недоступен; PG-проверки — в CI (service postgres), на облачной машине или после запуска Docker Desktop.
- Потоки работают в своих worktree; для локального запуска приложения используется `.venv` основного клона `C:\Users\user\Documents\Claude\Rivulet Bin\.venv` (Python 3.11).
- Боевые `.env`, `pastebin.db`, настоящие paste/edit/decryption keys и пользовательские материалы не читаем и не публикуем; для всех работ — отдельный стенд и синтетические данные. Production не изменяем, деструктивные операции на пользовательских данных не запускаем.
- Ветку `main` и GHCR не трогаем до приёмки RC.

## Открытые вопросы владельцу

- Выбор UX-концепции — когда RIVU-7 принесёт 2–3 варианта.
- Docker Desktop для локального PostgreSQL (опционально; альтернатива — CI/облачная машина).
- Лицензия проекта: ТЗ запрещает назначать её за владельца; до решения файл `LICENSE` не добавляем.
- Существующие установки с потенциально дефолтным `SECRET_SALT`: не заявляем компрометацию как факт; при подозрении — информировать владельца и предложить план ротации/инвалидации (P0-05).
