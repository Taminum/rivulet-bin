# RIVU-04 Revitalization — матрица закрытия ревью

Состояние на 2026-12-29. Ветка интеграции — `revitalization`; `main` не трогаем до приёмки RC.

## Фактическое состояние

- `main` = `f2acec5` (Fix expiry bypass via /raw and /raw/pdf) — не изменялся.
- `origin/revitalization` = `89288f1` = `f2acec5` + `ab6f4d2` (PR #2) + `89288f1` (PR #3).
  - PR #2 (`ab6f4d2`): K1 `/search`, K3 CSRF первого визита, K2 `SECRET_SALT`, pytest-каркас `tests/`, `pytest.ini`, `requirements-dev.txt`, `.github/workflows/tests.yml`.
  - PR #3 (`89288f1`): S2 PDF Unicode, S1 SSRF в title-fetch коротких ссылок.
- Оба исходных ревью (Gemma и Capy RIVU-3) выполнены на `f2acec583b560f21661adbf441ea4a99ff71bf0d`; ТЗ — на том же коммите.
- `pytest -q` на `89288f1` (локально, Python 3.11 из `.venv`): **18 passed, 3 warnings** (`on_event` deprecated).

## Статусы

| Статус | Значение |
| --- | --- |
| `fixed-in-branch` | Исправление есть в `revitalization`; проверено по диффу PR #2/#3. |
| `in-progress` | Входит в скоуп активного потока волны 1 (RIVU-8 / RIVU-9); коммитов в `revitalization` на момент составления нет. |
| `planned` | Запланировано в волне/треке ТЗ; коммитов нет. |
| `deferred` | Осознанно отложено или вне репозитория. |
| `not-reproduced` | Не воспроизвелось. На момент составления не применялся: все проверенные находки подтверждаются кодом или диффом. PG-поведение K6/S8 на живом PostgreSQL не проверялось (Docker Desktop не запущен), но проблемный DDL присутствует в коде. |

Совпадающие находки сведены в одну строку с двумя source refs. Если находка содержит несколько независимых дефектов с разными статусами, она разбита на несколько строк; полное покрытие всех ID — в разделе «Покрытие источников».

## Матрица

| ID | Суть | Источник(и) | Статус | Поток / PR | Регрессионный тест | Заметки |
| --- | --- | --- | --- | --- | --- | --- |
| CM-01 | `/search` отдаёт истёкшие и burn-пасты; `%`/`_` в LIKE не экранируются | Gemma K4 (expiry/LIKE); Capy K1 (expiry/LIKE) | fixed-in-branch | RIVU-4 / PR #2 (`ab6f4d2`) | `tests/test_search.py` (5 тестов) | SQL-фильтр `_active_paste_conditions()` по `expire_at` и `view_count < expire_after_views`; `_purge_expired_pastes()` на старте и перед поиском; LIKE-экранирование с `!`. Политика публичного поиска и шифрованные превью — CM-02; единый предикат/очистка — CM-33. |
| CM-02 | Публичный `/search` ищет по всем пастам всех пользователей, включая шифрованные/приватные; нет модели видимости; нет лимита длины `q` | Gemma K4 (публичный поиск, `is_encrypted`/`owner_id`); Capy K1 (публичный поиск, base64-превью); Capy S12 (лимит `q`) | in-progress | RIVU-8 (P0-01, волна 1); лимит `q` — RIVU-9/P0-05 | план: RIVU-8 (два аккаунта + аноним; public/unlisted/private/encrypted) | Решение D-01: `unlisted` по умолчанию, `public` только явно, `private` — владелец и коллабораторы; legacy → `unlisted`; шифрованные, view-limited, истёкшие и private не попадают в публичный поиск; поиск в кабинете — по своим и коллабораторным. Сейчас фильтруется только expiry/LIKE. |
| CM-03 | Предсказуемый `SECRET_SALT` и рассинхрон `config.py` / `.env.example` / compose / README; `ENVIRONMENT` не задан | Gemma 5.2-2b; Capy K2; Capy M6 (часть: README/.env) | fixed-in-branch | RIVU-4 / PR #2 (`ab6f4d2`) | `tests/test_config.py` (10 тестов, вкл. параметризацию) | Пустая соль и известные плейсхолдеры отклоняются независимо от `ENVIRONMENT`; в production отсутствие соли — ошибка старта; в development без соли — эфемерная случайная соль с warning. Compose задаёт `ENVIRONMENT=production` и требует `SECRET_SALT`; `.env.example` пустой + команда генерации; README описывает `.env`, `SECRET_SALT`, `ENVIRONMENT`, Python 3.11. Остаток P0-05 (план ротации, проверка существующих установок) — RIVU-9. |
| CM-04 | CSRF-рассинхрон первого визита: токен в форме ≠ cookie → первый POST 403 | Gemma 5.2-1a; Capy K3 | fixed-in-branch | RIVU-4 / PR #2 (`ab6f4d2`) | `tests/test_csrf.py` (3 теста: publish/register/login) | Middleware генерирует токен до рендера, кладёт в `request.state` и cookie; `_base_context` берёт его оттуда. При реальном mismatch `_assert_csrf` всё ещё отдаёт JSON `{"detail":"CSRF validation failed"}` вместо страницы — формат ошибки в RIVU-9 (CM-05). |
| CM-05 | `/logout` через GET без CSRF; нет отзыва сессии; CSRF-ошибка — голый JSON | Gemma 5.2-1b; Capy S3 (logout/revocation); Capy S6 (logout); Capy S12 (CSRF на логауте) | in-progress | RIVU-9 (P0-05/P1-04, волна 1) | план: RIVU-9 (POST-логаут, CSRF, повторное использование токена) | Решение: logout только POST + CSRF; инвалидация сессий после logout/смены пароля/удаления аккаунта; понятная страница/сообщение вместо JSON. |
| CM-06 | Сессионная/history/preference cookie без `Secure`; в history лежат edit-ключи; `samesite`/нет nonce; мёртвый `is_https` | Gemma 5.2-2a; Capy S3; Capy M3 (часть: мёртвый `is_https`) | in-progress | RIVU-9 (P0-05/P1-04, волна 1) | план: RIVU-9 (cookie/proxy/две сессии) | Сейчас `_set_auth_cookie` хардкодит `secure=False`, `is_https` вычисляется из `Location` и не используется; history-cookie содержит `edit_key`. Нужны `Secure` по доверенной схеме/настройке, безопасное хранение/выдача edit-ключей, nonce/`session_version`. |
| CM-07 | SSRF в `_fetch_short_link_page_title`: DNS rebinding, авто-редиректы, CGNAT/Tailscale/metadata, IPv6-mapped | Gemma K3; Capy S1; Capy M9 (часть: charset `LookupError`) | fixed-in-branch | RIVU-5 / PR #3 (`89288f1`) | нет в репо; проверено скриптом `~/.capy/work/rivu-5/test_ssrf.py` (52 проверки) | Ручной цикл на `http.client`, валидация каждого хопа (до 3 редиректов), пиннинг проверенного IP, запрет `169.254.0.0/16`, `100.64.0.0/10`, private/loopback/reserved, IPv4-mapped, NAT64, 6to4, Teredo; userinfo отклоняется; дедлайн 3 с, лимит 64 KiB, fallback UTF-8 при неизвестном charset. Отказ не мешает публикации (fallback на host). Регрессионный тест в `tests/` не добавлен — перенести из скрипта. |
| CM-08 | PDF-экспорт падает 500 на кириллице/Unicode; строки обрезаются до 200 символов без переноса | Gemma 5.2-3a; Capy S2 | fixed-in-branch | RIVU-5 / PR #3 (`89288f1`) | нет в репо; проверено скриптом `~/.capy/work/rivu-5/test_pdf.py` (25 проверок) | Вендорен `app/static/vendor/dejavu/DejaVuSans.ttf` + `LICENSE.txt`; `multi_cell` с `wrapmode="CHAR"`, автоперенос страниц, нормализация CRLF/табов/управляющих символов, ASCII-fallback, 501 если шрифта нет. Регрессионный тест в `tests/` не добавлен — перенести из скрипта. |
| CM-09 | Stored XSS в коротких ссылках (`mode=link`) и JSON-импорте: невалидная схема URL сохраняется как link (`javascript:`, `data:`, `file:`); userinfo | Gemma K1; Capy M9 (часть: userinfo/URL) | planned | Волна 2 — P0-03 | план: P0-03 (publish/edit/import невалидных схем) | Воспроизведено на `89288f1`: `_normalize_url_scheme` возвращает `None`, но исходная строка сохраняется, а `decide_view_mode(..., "link", ...)` возвращает `(True, "link")`. Нужна строгая валидация URL везде (publish/edit/import/bookmarks/redirects), явная ошибка, безопасная обработка ранее сохранённых небезопасных ссылок. |
| CM-10 | Self-XSS в live-превью Markdown: `marked.parse` → `innerHTML`; CSP `script-src 'self' 'unsafe-inline'` | Gemma K2; Capy S4 | planned | Волна 2 — P0-03 | план: P0-03 (XSS markdown/revision/diff, CSP) | Санитизировать превью (DOMPurify или серверный pipeline с bleach/nh3), вынести inline-скрипты темы в файл, убрать `unsafe-inline` из CSP (nonce/hash только при необходимости), сохранить SSR/CodeMirror/подсветку. |
| CM-11 | Гонка burn-after-read: неатомарный инкремент `view_count`, параллельные запросы получают контент | Gemma K5 (часть: гонка); Capy S9 (п.1) | planned | Волна 2 — P0-02 | план: P0-02 (параллельные открытия на SQLite и PostgreSQL) | Нужен атомарный условный `UPDATE ... WHERE view_count < expire_after_views` с проверкой rowcount (или эквивалентная блокировка), ровно один успешный потребитель. |
| CM-12 | `/raw` и `/raw/{slug}/pdf` не расходуют просмотр burn/view-limited пастов | Gemma K5 (часть: raw/pdf); Capy M4 | planned | Волна 2 — P0-02 | план: P0-02 (raw/PDF для burn/limited, шифрованный и link case) | Решение D-02: для ограниченных материалов raw/PDF доступны только в рамках разрешённого чтения (короткоживущий доступ), бесконечного бесплатного чтения нет; бессрочные материалы работают как раньше. Сейчас в `raw_paste` комментарий «intentionally not counted». |
| CM-13 | Нужна явная страница «Открыть» для view-limited/burn; prefetch/HEAD/link-preview не расходуют просмотр; no-store и безопасный Open Graph | ТЗ P0-02; решение D-02; Capy M4 (пересмотр raw/burn) | planned | Волна 2 — P0-02 | план: P0-02 (HEAD/prefetch/боты, кэш) | Для обычных бессрочных паст дополнительный шаг не вводить. Не отдавать секретный контент через Open Graph/превью; запретить persist-кэширование sensitive/burn/edit/private ответов. |
| CM-14 | Гонка при создании одинакового custom slug (`_claim_slug`: check-then-insert → 500) | Gemma 5.4-3 (часть: гонки); Capy S9 (п.2) | planned | Волна 2 — P0-02 | план: P0-02 (конкурентная публикация одного slug) | Ловить `IntegrityError`, возвращать понятную ошибку с сохранением ввода; для сгенерированных slug — retry. |
| CM-15 | Гонка `_record_revision` (`max+1`), неограниченный рост ревизий, ревизии у шифрованных/коротких ссылок; toggle не пишет ревизию | Gemma 5.4-3 (часть: гонки); Capy S9 (п.3, п.4); Gemma 5.3-1 (часть: toggle без ревизии) | planned | Волна 2 — P0-02 (гонки/toggle) + P1-03 (retention) | план: P0-02/P1-03 (конкурентная запись, toggle, retention) | Решение D-05: историю по умолчанию не обрезаем; каждое реальное изменение (включая toggle чек-листов) фиксируется; retention-политика документируется; конкурентные записи защищены. |
| CM-16 | Миграция существующей PostgreSQL-БД падает на `BOOLEAN DEFAULT 0`; `expire_at TIMESTAMP` без TZ; ручные ALTER/UPDATE на каждом старте; недостижимая ветка | Gemma K6; Gemma 5.4-2; Capy S8; Capy M3 (часть: недостижимая ветка) | planned | Волна 3 — P1-01 (Alembic + PostgreSQL) | план: P1-01 (upgrade старой схемы на реальном PG, повторный запуск, backup/restore) | Код на `89288f1` всё ещё содержит `ALTER TABLE pastes ADD COLUMN is_encrypted BOOLEAN DEFAULT 0` и `expire_at TIMESTAMP`; живой PG не запускался (Docker Desktop недоступен). Нужны Alembic baseline/миграции, UTC/TZ, переносимость expiry, rehearsal на тестовом PG. |
| CM-17 | Экспорт/импорт теряет `is_encrypted` и `stickers`; неполный roundtrip | Gemma 5.2-5a | planned | Волна 2 — P1-02 | план: P1-02 (roundtrip обычных/шифрованных, ревизий, стикеров, связей) | `_export_paste_data` на `89288f1` не включает `is_encrypted` и `stickers`; зашифрованная паста восстанавливается как обычная с base64-текстом. Нужен versioned JSON roundtrip, явное описание неэкспортируемых секретов (edit/decryption keys), проверка восстановления без расширения прав. |
| CM-18 | Импорт профиля: чтение всего файла до лимита, нет проверки `max_content_size`/числа сущностей, `revision_number="abc"` → 500, блокировка event loop | Gemma 5.2-5b; Capy S7 | planned | Волна 2 — P1-02 | план: P1-02 (большой/битый архив, лимиты, транзакционность) | Сделать обработчик sync (`def`/threadpool) или фоновым, читать с лимитом до загрузки в память, валидировать контент/счётчики/типы, обернуть разбор в try/except; контролируемая ошибка без частично испорченной БД. |
| CM-19 | Live Markdown Preview читает скрытую `textarea` и слушает её `input`, а не CodeMirror; гонки editor-state/preview/save | Gemma 5.2-6 | planned | Волна 2 — P1-03 | план: P1-03 (CodeMirror → preview → save; browser E2E) | Читать актуальное значение CodeMirror, реагировать на реальное изменение, сохранять текст/выделение при переключениях, поддержка большого контента, fallback без JS; безопасный рендер — CM-10. |
| CM-20 | Захват владения анонимной пастой: первый вошедший редактор с `edit_key` становится `owner_id` | Gemma 5.2-7 | in-progress | RIVU-9 (P0-05/P1-04, волна 1) | план: RIVU-9 (анонимная паста + вошедший редактор) | Решение D-03: edit-ключ даёт редактирование и удаление, но не владение; первый вошедший редактор анонимной пасты становится коллаборатором, а не owner. Сейчас в `edit_paste` есть `if current_user and (paste.owner_id is None or paste.owner_id == current_user.id): paste.owner_id = current_user.id`. |
| CM-21 | E2E: Save не блокируется до расшифровки/при ошибке ключа (повторное шифрование блоба); ключ `ENC_KEY_STORAGE` не очищается из `sessionStorage` | Gemma 5.2-8a, 5.2-8b | planned | Волна 2 — P1-02 | план: P1-02 (E2E: нет/неверный/верный ключ, reload, вкладки) | Запретить Save до успешной расшифровки; неверный/отсутствующий ключ не должен перешифровывать/перезаписывать ciphertext; очищать/привязывать ключ к конкретной пасте; сервер не получает plaintext/ключ. |
| CM-22 | Чек-листы: `_apply_task_lists` и `toggle_task_item` расходятся (вложенные/ordered/параграфы), неверный индекс/400, соседний пункт; `_note_rich_html` `.strip()` ест отступ; toggle не пишет ревизию | Gemma 5.3-1; Capy S9 (п.4) | planned | Волна 2 — P1-03 | план: P1-03 (вложенные/ordered/параграфы, toggle, ревизия) | Единая модель parse/render/toggle на сервере и клиенте; одинаковый индекс и семантика; просмотр исторической ревизии не меняет текущее содержимое; toggle пишет ревизию (см. CM-15). |
| CM-23 | Wiki-ссылки срабатывают внутри `<code>`/`<pre>`; истёкшие пасты не исключены из wiki-link/backlinks; в ревизиях/сравнении wiki/чек-листы не рендерятся | Gemma 5.3-2; Capy M5 (часть: ревизии/diff, `_apply_wiki_links`, подпись) | planned | Волна 2 — P1-03 | план: P1-03 (wiki в тексте и code blocks, ревизии/diff, expired backlinks) | Исключать code/pre, безопасно обрабатывать подписи, соблюдать видимость/expiry в backlinks/wiki, применить безопасный рендер в ревизиях и diff. |
| CM-24 | Автодетекция синтаксиса на клиенте и сервере расходится; ложные YAML-срабатывания (логи, JS-объекты); дубли `ELIXIR_RE`/`JAVASCRIPT_RE` | Gemma 5.3-3; Capy S10 | planned | Волна 2 — P1-03 | план: P1-03 (кейсы Python/JS/JSON/YAML/logs/Rust/Go; client=server) | Один источник правды (серверный endpoint или синхронизированные правила), ручной выбор пользователя имеет приоритет, честные invalid/syntax unknown, logs не маскировать под YAML. |
| CM-25 | Неполный `reserved_slugs`: нет `search`, `revisions`, `toggle`, `redoc` (и новых endpoints); `custom_slug=search` создаётся, но не открывается | Gemma 5.3-4; Capy M2 | planned | Волна 2 — P1-04 | план: P1-04 (reserved slugs по всем маршрутам) | Сейчас в `config.py` зарезервированы `about, account, api, docs, edit, healthz, login, logout, openapi.json, publish, raw, register, static, success`. Нужен полный набор маршрутов; для существующих конфликтов — план восстановления/доступа без молчаливого удаления. |
| CM-26 | Пропущенные ключи i18n и захардкоженные строки: `search.*` (6), `common.new_paste`, `edit.shared_notice`, `stickerEmpty`; сырые ключи в UI | Gemma 5.3-5; Capy M1 | planned | Волна 2 — P1-04 | план: P1-04 (паритет EN/RU + тест используемых ключей) | Добавить ключи, убрать сырые ключи и зашитые строки в шаблонах/JS/роутах; имена языков/технологий не транслитерировать нелепо. |
| CM-27 | Дефекты модалок и форм: Escape не закрывает note-диалоги; не сбрасывается скрытое `title`; литеральные бэктики в `account.html`; `type=url` закладки конфликтует с `https://`; клик по тегу сбрасывает `q/created/month`; clipboard без try/catch | Gemma 5.3-6 | planned | Волна 2 — P1-04 | план: P1-04 (Escape/фокус, note modal, bookmarks, фильтры, clipboard) | Починить Escape и возврат фокуса, очистку hidden title, нормализацию URL закладок, сохранение фильтров, обработку отказа clipboard, недостающие сообщения/placeholders. |
| CM-28 | PWA/SW: scope ограничен `/static/`, ветка кэширования страниц не работает; precache URL не совпадают с `?v=`; при расширении scope кэшируются `/account`, export, `edit?key`, burn; manifest только SVG | Gemma 5.2-4; Capy S5 | planned | Волна 2 — P1-04 | план: P1-04 (scope/manifest/installability, нет sensitive cache после logout) | Решение D-04: минимальный безопасный SW (статика/app-shell), приватные страницы не кэшируются; полный offline не обещаем; версии ресурсов стабильны между воркерами; PNG-иконки 192/512; очистка старых SW/cache. |
| CM-29 | Нет смены пароля с отзывом сессий, удаления аккаунта, удаления анонимной пасты по edit-ключу; логаут не отзывает токен; анонимные/истёкшие записи копятся | Capy S6; Capy S3 (часть: инвалидация); Gemma 5.2-1b | in-progress | RIVU-9 (P0-05/P1-04, волна 1) | план: RIVU-9 (смена пароля, удаление аккаунта, удаление анонимной пасты) | Решение D-03: edit-ключ даёт edit/delete, но не владение; смена пароля подтверждает текущий и отзывает сессии; удаление аккаунта недеструктивное по UX с объяснением судьбы материалов; e-mail-подтверждение не навязываем (self-hosted). Очистка истёкших — RIVU-8 (CM-33). |
| CM-30 | Rate limit: in-memory dict без очистки, не общий между воркерами; ключ по IP; `--proxy-headers` без `--forwarded-allow-ips` → общий лимит; нет лимитов на `/publish` (внешний fetch), `/search`, `/raw/pdf`; нет лимита по username; тайминг/enumeration | Gemma 5.2-2c; Capy S11 | in-progress | RIVU-9 (P0-05, волна 1) | план: RIVU-9 (лимиты, proxy, перебор, тайминг) | Чистить устаревшие ключи, согласовать лимиты между воркерами или явно задокументировать один воркер, настроить доверенный proxy/`--forwarded-allow-ips`, добавить лимит по username и фиктивную проверку хеша, унифицировать ответ/стоимость для неизвестного пользователя. |
| CM-31 | Swagger/ReDoc/OpenAPI открыты по умолчанию; абсолютные ссылки зависят от `Host`/`X-Forwarded-*` без доверенного прокси | Capy S12 (часть: docs); Capy M9 (часть: `request.url_for`) | in-progress | RIVU-9 (P0-05, волна 1) | план: RIVU-9 (docs off в production, trusted proxy) | Решение D-06: `/docs`, `/redoc`, `/openapi.json` выключены в production по умолчанию, включаются настройкой. Абсолютные ссылки формировать только с валидным host/base URL и доверенным прокси. |
| CM-32 | `@app.on_event("startup")` устарел; относительные пути `app/static` и `app/templates` требуют запуска из корня | Capy S12 (часть); Gemma 5.4-3 (часть: on_event) | planned | Волна 3 — P2 | план: P2 (lifespan, пути независимо от cwd, smoke) | Перейти на FastAPI lifespan; разрешать пути статики/шаблонов независимо от cwd. Предупреждение `on_event is deprecated` видно в pytest на `89288f1`. |
| CM-33 | Ленивое expiry и очистка непоследовательны: PDF отдаёт 404 без удаления; `_history_items` показывает истёкшие; `success_page` без проверки expiry; нет единого предиката для всех точек чтения | Gemma 5.2-3b; Capy M9 (часть: history/success); Capy K1 (часть: очистка/ленивый expiry) | in-progress | RIVU-8 (P0-01, волна 1) | план: RIVU-8 (view/search/raw/PDF/success/history/wiki/backlinks/revisions/export/account) | PR #2 добавил `_active_paste_conditions`/`_purge_expired_pastes` только для поиска и старта. Нужен единый предикат доступа/срока жизни во всех точках выдачи, немедленная недоступность истёкших, контролируемая очистка с политикой для ревизий/ссылок/стикеров/метаданных. |
| CM-34 | `_assert_can_edit_paste` сравнивает `edit_key` через `==` (и `_maybe_attach_collaborator` через `!=`); права edit/delete/claim не разделены | Capy M9 (часть: `compare_digest`); ТЗ P0-05 | in-progress | RIVU-9 (P0-05/P1-04, волна 1) | план: RIVU-9 (безопасное сравнение, права edit/delete/claim) | Использовать `hmac.compare_digest`; явно документировать, что edit-ключ даёт редактирование и удаление, но не владение (D-03). |
| CM-35 | `ASSET_VERSION` вычисляется на процесс при импорте; `_render_account_page` грузит все пасты/закладки/заметки и подсвечивает превью каждого паста без пагинации | Capy M5 (часть) | planned | Волна 2 — P1-04 (профиль) + Волна 3 — P2 (ассеты) | план: P1-04/P2 (несколько тысяч синтетических записей, замер загрузки) | Пагинация/ограниченная выборка и превью в профиле; единая версия ассетов между воркерами; сохранить поиск/теги/даты, быстрый доступ к недавнему, empty state. |
| CM-36 | README (список возможностей устарел), нет LICENSE, Dockerfile без healthcheck/пиннинга digest, нет healthcheck на сервисе `app` в compose | Capy M6 (часть); Gemma 5.4-3 (часть: healthcheck app) | planned | Волна 3 — P2 | план: P2 (README, compose healthcheck/readiness, чистая установка) | README/.env.example/Python 3.11/ENVIRONMENT/SECRET_SALT уже обновлены в PR #2 (CM-03). Остались актуализация списка возможностей, healthcheck/readiness, пиннинг базового образа. Лицензию проекта назначает владелец (не команда) — открытый вопрос. |
| CM-37 | Зависимости: `requirements.txt` без lock/хешей; `tree_sitter_languages` заброшен; `bleach` deprecated; `psycopg[binary]` тянется для SQLite; `fpdf2` только для PDF; `pip-audit` не запускался; нет лицензий vendor-библиотек (кроме DejaVu) | Capy M7; Gemma 5.4-4 (часть: lock); Capy M9 (часть: vendor licenses) | planned | Волна 3 — P2 | план: P2 (lock, dependency audit, замена библиотек после проверки совместимости) | PR #2 добавил `requirements-dev.txt` (pytest/httpx); PR #3 добавил `LICENSE.txt` для DejaVu. Остаются lock/reproducible build, аудит, оценка замены `tree_sitter_languages` на `tree-sitter-language-pack` и `bleach` на `nh3`, лицензии CodeMirror/marked/Inter. |
| CM-38 | Не было автотестов и проверок в CI: GitHub Actions только собирал Docker-образ | Gemma 5.4-1 (часть); Capy M8 (часть) | fixed-in-branch | RIVU-4 / PR #2 (`ab6f4d2`); RIVU-6 / foundation PR (CI-триггеры `revitalization`) | `pytest -q`: 18 passed на `89288f1`; `.github/workflows/tests.yml` | Добавлены `tests/` (test_config — 10, test_csrf — 3, test_search — 5), `pytest.ini`, `requirements-dev.txt`, job `pytest`. Foundation PR добавляет `revitalization` в `pull_request`-триггеры `tests.yml` и `docker-image.yml` (сборка без push); push остаётся только `main` и теги. |
| CM-39 | Нет ruff/mypy/pip-audit/CodeQL, PostgreSQL и браузерного E2E в CI; нет `pyproject.toml`/конфига линтера | Gemma 5.4-1 (часть); Capy M8 (часть) | planned | Волна 3 — P2 | план: P2 (CI: ruff, pip-audit, PG service, Playwright; pyproject) | Тесты должны идти до сборки/публикации образов; PR без production deploy; прогон SQLite и PostgreSQL, smoke контейнера, критические браузерные сценарии; сохранять отчёты. |
| CM-40 | Мёртвый код и дубли: `SCHEMA_LIKE_KEYS`, `ELIXIR_RE`/`JAVASCRIPT_RE`, неиспользуемый `status`, мёртвый `is_https`, недостижимая ветка `database.py`, `SYNTAX_OPTIONS` vs `syntax_options`, захардкоженные подписи, `services.py` 2319 строк/135 функций, копипаста CRUD, повторный импорт `pygments_theme_css` | Capy M3; Gemma 5.4-3 (часть: дубли/устаревший код) | planned | Волна 3 — P2 | план: P2 (декомпозиция + ruff + существующие тесты) | Декомпозировать `services.py` по доменам (security/session, visibility/expiry, metadata fetch, transfer, account queries, markdown features), убрать дубли и мёртвые ветки, снизить копипасту CRUD notes/bookmarks; без десятков абстракций ради размера файла. |
| CM-41 | Неотслеживаемые SVG-файлы в корне (дубль иконки) | Gemma 5.4-4 (часть) | deferred | Вне репо / владелец | — | В git не отслеживаются; в worktree репозитория отсутствуют, лежат только в основном клоне владельца (`C:\Users\user\Documents\Claude\Rivulet Bin`). Уборка/документирование — на стороне владельца при финальной гигиене. |
| CM-42 | P0-04 остаток: title-fetch остаётся синхронным (до 3 с) на publish/edit, не опционален; нет отдельного ограничения частоты исходящих fetch | Capy S1 (часть: «опциональным/асинхронным»); Gemma 5.2-2c (часть: rate limit `/publish`); ТЗ P0-04 | planned | Волна 2 — P0-04 остаток + RIVU-9 (rate limit) | план: P0-04 (таймаут/отказ/лимит частоты, публикация не блокируется) | PR #3 закрыл SSRF и сделал отказ безопасным (fallback на host, публикация не падает); маршрут sync `def` выполняется в threadpool и не блокирует event loop, но добавляет до 3 с латентности. Остаётся опциональность/асинхронность и лимит частоты. |

## Покрытие источников

| Источник | Строки матрицы |
| --- | --- |
| Gemma K1 | CM-09 |
| Gemma K2 | CM-10 |
| Gemma K3 | CM-07 |
| Gemma K4 | CM-01, CM-02, CM-33 |
| Gemma K5 | CM-11, CM-12 |
| Gemma K6 | CM-16 |
| Gemma 5.2-1 | CM-04, CM-05 |
| Gemma 5.2-2 | CM-06, CM-03, CM-30 |
| Gemma 5.2-3 | CM-08, CM-33 |
| Gemma 5.2-4 | CM-28 |
| Gemma 5.2-5 | CM-17, CM-18 |
| Gemma 5.2-6 | CM-19 |
| Gemma 5.2-7 | CM-20 |
| Gemma 5.2-8 | CM-21 |
| Gemma 5.3-1 | CM-22, CM-15 |
| Gemma 5.3-2 | CM-23 |
| Gemma 5.3-3 | CM-24, CM-40 |
| Gemma 5.3-4 | CM-25 |
| Gemma 5.3-5 | CM-26 |
| Gemma 5.3-6 | CM-27 |
| Gemma 5.4-1 | CM-38, CM-39 |
| Gemma 5.4-2 | CM-16 |
| Gemma 5.4-3 | CM-40, CM-14, CM-15, CM-32, CM-36 |
| Gemma 5.4-4 | CM-37, CM-41 |
| Capy K1 | CM-01, CM-02, CM-33 |
| Capy K2 | CM-03 |
| Capy K3 | CM-04, CM-05 |
| Capy S1 | CM-07, CM-42 |
| Capy S2 | CM-08 |
| Capy S3 | CM-05, CM-06, CM-29 |
| Capy S4 | CM-10 |
| Capy S5 | CM-28 |
| Capy S6 | CM-29, CM-05 |
| Capy S7 | CM-18 |
| Capy S8 | CM-16 |
| Capy S9 | CM-11, CM-14, CM-15, CM-22 |
| Capy S10 | CM-24 |
| Capy S11 | CM-30 |
| Capy S12 | CM-05, CM-02, CM-31, CM-32 |
| Capy M1 | CM-26 |
| Capy M2 | CM-25 |
| Capy M3 | CM-40, CM-06, CM-16 |
| Capy M4 | CM-12, CM-13 |
| Capy M5 | CM-23, CM-35 |
| Capy M6 | CM-03, CM-36 |
| Capy M7 | CM-37 |
| Capy M8 | CM-38, CM-39 |
| Capy M9 | CM-07, CM-09, CM-31, CM-33, CM-34, CM-37 |

## Сводка по статусам

| Статус | Кол-во | Строки |
| --- | ---: | --- |
| fixed-in-branch | 6 | CM-01, CM-03, CM-04, CM-07, CM-08, CM-38 |
| in-progress | 9 | CM-02, CM-05, CM-06, CM-20, CM-29, CM-30, CM-31, CM-33, CM-34 |
| planned | 26 | CM-09, CM-10, CM-11, CM-12, CM-13, CM-14, CM-15, CM-16, CM-17, CM-18, CM-19, CM-21, CM-22, CM-23, CM-24, CM-25, CM-26, CM-27, CM-28, CM-32, CM-35, CM-36, CM-37, CM-39, CM-40, CM-42 |
| deferred | 1 | CM-41 |
| not-reproduced | 0 | — |
| **Итого** | **42** | |

## Уточнения и расхождения по фактам

- **Ветка:** оба отчёта RIVU-4/RIVU-5 указывают PR в `main`, но фактически PR #2 (`ab6f4d2`) и PR #3 (`89288f1`) влиты в интеграционную ветку `revitalization`; `main` остался на `f2acec5`. Это ожидаемо по плану программы, но в отчётах RIVU-4/RIVU-5 формулировка «PR в main» неточна.
- **Уже закрыто на `revitalization` (сверх исходного состояния ревью):** K1/K3/K2 (PR #2), S2/S1 (PR #3), а также часть M6/M8/Gemma 5.2-2b/5.4-1 (README/.env.example/Python 3.11/ENVIRONMENT, pytest-каркас и CI-job), часть M9 (charset-fallback в title-fetch, `LICENSE.txt` для DejaVu). В матрице это отражено в CM-03, CM-07, CM-08, CM-38 и в заметках CM-36/CM-37.
- **M9 charset:** утверждение Capy о `LookupError` при неизвестном charset в `_fetch_short_link_page_title` на `89288f1` больше не воспроизводится — PR #3 добавил fallback на UTF-8 (CM-07).
- **Vendor licenses (M9):** PR #3 добавил `app/static/vendor/dejavu/LICENSE.txt`; для остальных вендоренных библиотек (CodeMirror, marked, Inter) файлов лицензий по-прежнему нет (CM-37).
- **`reserved_slugs`:** Gemma перечисляет `search`, `revisions`, `toggle`, `redoc`, Capy — `search` и `revisions`. На `89288f1` отсутствуют все четыре; `docs` и `openapi.json` зарезервированы (CM-25).
- **Неотслеживаемые SVG (Gemma 5.4-4):** подтверждены в основном клоне владельца, но не в git и не в worktree репозитория; в матрице — `deferred` (CM-41).
- **PostgreSQL (K6/S8):** Gemma утверждает падение как факт, Capy помечает как предположение (на живом PG не запускалось). На `89288f1` в `app/database.py` по-прежнему `BOOLEAN DEFAULT 0` и `TIMESTAMP` без TZ; проверка на реальном PG запланирована в P1-01 (CM-16). Docker Desktop на устройстве Home не запущен.
- **Проверка K1 (Gemma) на `89288f1`:** `_normalize_url_scheme` для `javascript://%0aalert(1)`, `data://text/html,...`, `file:///etc/passwd` возвращает `None`, исходная строка сохраняется, `decide_view_mode(..., "link", ...)` возвращает `(True, "link")` — дефект подтверждён (CM-09).
- **`edit_key`:** небезопасное сравнение `==` есть и в `_assert_can_edit_paste`, и в `_maybe_attach_collaborator` (`key != paste.edit_key`) (CM-34).
- **Тесты S1/S2:** PR #3 не добавил регрессионные тесты в `tests/` (на момент его подготовки каркаса ещё не было); проверка выполнена внешними скриптами RIVU-5. Перенос тестов в `tests/` — обязательный пункт до финального RC (CM-07, CM-08).
