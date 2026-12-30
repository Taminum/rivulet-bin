# Репетиция обновления существующей БД (`RIVU-04`)

**Дата:** 2026-12-30 (UTC)  
**Ветка/голова:** `origin/revitalization` (`9fce464`)  
**Предмет:** существующая SQLite-БД `pastebin.db` из основного клона (вне репозитория): 147 456 байт, mtime 2026-07-16 21:54, схема эпохи `f2acec5` (pre-Alembic).  
**Окружение:** Windows 11 x64, Python 3.11.9, SQLite 3.45.1, Alembic 1.20.1, SQLAlchemy 2.1.10, FastAPI 0.170.4; venv с зависимостями из `requirements-dev.txt` (`--require-hashes`).

> [!IMPORTANT]
> **Оригинальная БД не изменялась.** Все операции выполнялись только с копиями в `~/.capy/work/rivu-23/`. SHA-256 оригинала до и после репетиции совпадает (`f5342aeb…ffcc`), размер и mtime не изменились, файлы `-wal`/`-shm` рядом с оригиналом не создавались. Боевой `.env` не читался. В документе — только схема, агрегаты, счётчики, контрольные суммы и статусы; заголовки, слаги, содержимое, логины и ключи не приводятся.
>
> **Резервная копия:** `~/.capy/work/rivu-23/backup/pastebin-backup-20261230.db` (147 456 байт, SHA-256 `c5d37a9655cbd4e0711611582a47b9611c1503b0093ca99b02d085fe7b9cc03f`) и побайтовая копия `~/.capy/work/rivu-23/backup/pastebin-pristine-raw.db` (SHA-256 `f5342aeb42f3fd2d2d1de770fd8b78ea12d7223480b151b1404654ad8f22ffcc`).

## 1. Исходное состояние (before-state)

Копия оригинала: `~/.capy/work/rivu-23/existing/pastebin.db` (SHA-256 `f5342aeb42f3fd2d2d1de770fd8b78ea12d7223480b151b1404654ad8f22ffcc`, 147 456 байт).  
`PRAGMA integrity_check` → `ok`; `PRAGMA journal_mode` → `delete`; `PRAGMA encoding` → `UTF-8`; `PRAGMA user_version` → `0`.

**Эпоха схемы:** `f2acec5` (pre-Alembic, без `alembic_version`):

- 8 таблиц: `users`, `pastes`, `paste_revisions`, `paste_links`, `stickers`, `paste_collaborators`, `bookmarks`, `notes`.
- `users`: нет `session_version`/`session_epoch`; `pygments_theme` — nullable `TEXT` с дефолтом `'rivulet'` (колонка добавлена старым runtime-DDL).
- `pastes`: нет `visibility`; `is_encrypted` — nullable `BOOLEAN DEFAULT 0`; `is_url` — `BOOLEAN NOT NULL` без дефолта; `expire_at` — `TIMESTAMP`; `expire_after_views` — `INTEGER`; есть `creator_id`/`last_editor_id`.
- Индексы: 16 пользовательских индексов + уникальные autoindex для `paste_links`, `paste_revisions`, `paste_collaborators`; индекса `ix_pastes_visibility` нет.

### Агрегаты до обновления

| Таблица | Строк | Примечания (агрегаты) |
| :--- | ---: | :--- |
| `users` | 2 | `preferred_language`: 1 уникальное значение; `theme_preference`: 1; `pygments_theme`: 2 |
| `pastes` | 36 | `is_encrypted=1`: 3, `NULL`: 0; `is_url=1`: 10; `owner_id`/`creator_id`/`last_editor_id` заполнены у 13; `title` заполнен у 13; `expire_at` заполнен у 3; `expire_after_views` заполнен у 1; сумма `view_count` = 71; пустых `tags_json`/`syntax`/`view_mode`/`edit_key` нет |
| `paste_revisions` | 42 | события: `created` 38, `saved` 4; 38 уникальных `paste_id`; максимум `revision_number` = 2; `editor_id` заполнен у 19 |
| `paste_links` | 2 | 1 уникальный `source_paste_id`; 1 ссылка ведёт на существующий слаг, 1 — на отсутствующий |
| `stickers` | 1 | 1 уникальный `paste_id` |
| `paste_collaborators` | 0 | — |
| `bookmarks` | 2 | 2 уникальных `user_id` |
| `notes` | 2 | 1 уникальный `user_id` |

**Целостность до миграции:** `integrity_check` — `ok`; `foreign_key_check` — **2 нарушения, существовавшие до миграции**: две строки `paste_revisions` (id 33 и 34, событие `created`) ссылаются на отсутствующие пасты (id 31 и 32). Остальные таблицы FK-нарушений не имеют. Это не результат миграции; см. §5.

**Истёкшие материалы до запуска нового приложения:** 3 пасты с `expire_at` в прошлом (относительно 2026-12-30 UTC), у каждой по 1 ревизии; паст с исчерпанным лимитом просмотров нет.

## 2. Backup до любых изменений

`sqlite3` CLI на устройстве отсутствует, поэтому использован эквивалентный API `sqlite3.Connection.backup()` из стандартной библиотеки Python (то же, что `sqlite3 pastebin.db ".backup '...'"`), плюс сделана побайтовая копия:

```bash
cp "<исходный pastebin.db>" ~/.capy/work/rivu-23/existing/pastebin.db
sha256sum ~/.capy/work/rivu-23/existing/pastebin.db

# логический backup через SQLite backup API (Python)
python - <<'PY'
import sqlite3
src = sqlite3.connect("file:.../existing/pastebin.db?mode=ro", uri=True)
dst = sqlite3.connect(".../backup/pastebin-backup-20261230.db")
src.backup(dst)
PY

# побайтовая копия
cp ~/.capy/work/rivu-23/existing/pastebin.db ~/.capy/work/rivu-23/backup/pastebin-pristine-raw.db
```

| Файл | Размер | SHA-256 | Проверка |
| :--- | ---: | :--- | :--- |
| `existing/pastebin.db` (эталон) | 147 456 | `f5342aeb42f3fd2d2d1de770fd8b78ea12d7223480b151b1404654ad8f22ffcc` | integrity `ok`; совпадает с оригиналом |
| `backup/pastebin-backup-20261230.db` | 147 456 | `c5d37a9655cbd4e0711611582a47b9611c1503b0093ca99b02d085fe7b9cc03f` | открывается; integrity `ok`; схема, counts, stats и хэши содержимого по общим колонкам совпадают с эталоном |
| `backup/pastebin-pristine-raw.db` | 147 456 | `f5342aeb42f3fd2d2d1de770fd8b78ea12d7223480b151b1404654ad8f22ffcc` | побайтово идентичен эталону |

Логический backup через API имеет другую SHA-256, чем исходный файл (SQLite перезаписывает страницы/заголовок), но совпадает по схеме, счётчикам, агрегатам и хэшам содержимого — это подтверждено отдельной сверкой.

## 3. Upgrade копии

Рабочая копия `~/.capy/work/rivu-23/upgrade/pastebin.db` сделана из эталона (`existing/pastebin.db`, SHA-256 `f5342aeb…ffcc`), чтобы сохранить нетронутую копию для сравнения.

```bash
export DATABASE_URL="sqlite:///C:/Users/user/.capy/work/rivu-23/upgrade/pastebin.db"
python -m alembic -c alembic.ini current          # до миграции: пусто, rc=0 (таблицы alembic_version нет)
python -m alembic -c alembic.ini upgrade head
python -m alembic -c alembic.ini current          # 0002_revitalization_schema (head)
python -m alembic -c alembic.ini upgrade head     # повторно — no-op, rc=0
```

- Результат upgrade: `rc=0`, применены `-> 0001_baseline`, затем `0001_baseline -> 0002_revitalization_schema`.
- `alembic current` → `0002_revitalization_schema (head)`; `alembic heads` → `0002_revitalization_schema (head)`.
- Повторный `alembic upgrade head`: `rc=0`, сообщений о миграциях нет, SHA-256 файла не изменился (`c38e71a4…cf99`) — **идемпотентно**.
- Файл после upgrade: 172 032 байт, SHA-256 `c38e71a4c11013b6a0a329da572237c3b43658be963042a80790c70af5a2cf99`.

## 4. Сохранность данных после upgrade

Сравнение эталона (`existing/pastebin.db`) и `upgrade/pastebin.db`:

| Таблица | До | После upgrade | Совпадение counts | Хэш legacy-колонок |
| :--- | ---: | ---: | :---: | :---: |
| `users` | 2 | 2 | да | совпадает |
| `pastes` | 36 | 36 | да | совпадает |
| `paste_revisions` | 42 | 42 | да | совпадает |
| `paste_links` | 2 | 2 | да | совпадает |
| `stickers` | 1 | 1 | да | совпадает |
| `paste_collaborators` | 0 | 0 | да | совпадает |
| `bookmarks` | 2 | 2 | да | совпадает |
| `notes` | 2 | 2 | да | совпадает |
| `alembic_version` | — | 1 | добавлена | — |

Хэш содержимого считался по каноническому представлению всех строк в общих (legacy) колонках с сортировкой по `rowid`; значения в отчёт не выводились. Совпадение по всем 8 таблицам означает, что **ни одна существующая строка и ни одно значение legacy-колонок не изменились и не потерялись**.

### Новые колонки, дефолты и нормализация

- `pastes.visibility`: `VARCHAR(16) NOT NULL DEFAULT 'unlisted'`, добавлен индекс `ix_pastes_visibility`; все 36 legacy-паст получили `unlisted` (33 после очистки истёкших при запуске приложения, см. §5).
- `users.session_version`: `INTEGER NOT NULL DEFAULT '0'`; у обеих записей не NULL, значение `0`.
- `users.session_epoch`: `VARCHAR(64) NOT NULL` (без server default); у обеих записей заполнен, длина 32 hex-символа, значения различаются (генерируются случайно при миграции).
- `pastes.is_encrypted`: `BOOLEAN NOT NULL DEFAULT '0'`; 3 `true` / 33 `false`, `NULL` — 0; совпадает с исходным распределением (3 `true`, 0 `NULL`).
- `pastes.is_url`: `BOOLEAN NOT NULL DEFAULT '0'`; 10 `true` / 26 `false`.
- `users.pygments_theme`: приведён к `VARCHAR(40) NOT NULL` (было nullable `TEXT` с дефолтом `'rivulet'`); значения сохранены.
- `creator_id`/`last_editor_id`: заполнены у 13 паст, строк с `creator_id IS NULL AND owner_id IS NOT NULL` нет — бэкфилл не потребовался.
- Уникальные ограничения и все прежние индексы сохранены; добавлен только `ix_pastes_visibility`.
- `integrity_check` → `ok`. `foreign_key_check` → те же **2 pre-existing нарушения** (`paste_revisions` id 33, 34 → отсутствующие `pastes` id 31, 32); новых нарушений нет.
- `alembic_version`: одна строка `0002_revitalization_schema`.

## 5. Запуск приложения на обновлённой копии

Чтобы сохранить чистый артефакт после upgrade, приложение запускалось на клоне `upgrade/pastebin.db` → `~/.capy/work/rivu-23/app/pastebin.db` (SHA-256 клона до запуска совпадал с upgraded-копией).

```bash
export DATABASE_URL="sqlite:///C:/Users/user/.capy/work/rivu-23/app/pastebin.db"
export ENVIRONMENT=development
export SECRET_SALT="$(python -c 'import secrets; print(secrets.token_hex(32))')"  # эфемерный dev-секрет, не сохранялся
export ENABLE_TITLE_FETCH=0
export ENABLE_API_DOCS=0
python -m uvicorn app.main:app --host 127.0.0.1 --port 15213
```

Порт 15213 был свободен; после проверок сервер остановлен. Результаты (тела HTML/данные не выводились):

| Запрос | Статус | Content-Type | Размер |
| :--- | ---: | :--- | ---: |
| `GET /healthz` | 200 | `application/json` | 15 байт, тело `{"status":"ok"}` |
| `GET /` | 200 | `text/html; charset=utf-8` | 31 118 байт |
| `GET /search` | 200 | `text/html; charset=utf-8` | 12 184 байта |
| `GET /search?q=test` | 200 | `text/html; charset=utf-8` | 12 478 байт |

Дополнительно на отдельном клоне `upgrade/pastebin.db` (`app-view/pastebin.db`) проверено открытие существующей активной бессрочной пасты: `GET /{slug}` → 200 (`text/html`, 36 605 байт), `GET /raw/{slug}` → 200 (`text/plain`, 1 080 байт); слаг и содержимое не записывались.

**Важное поведение нового жизненного цикла:** при старте `lifespan` вызывает `_purge_expired_pastes`, и в этой БД были удалены **3 просроченные по времени пасты и их 3 ревизии** (это ожидаемая политика очистки истёкших материалов, а не потеря данных при миграции):

| Таблица | До запуска приложения | После запуска приложения | Дельта |
| :--- | ---: | ---: | :--- |
| `pastes` | 36 | 33 | −3 (истёкшие по `expire_at`) |
| `paste_revisions` | 42 | 39 | −3 (ревизии этих паст) |
| `paste_links` / `stickers` / `paste_collaborators` / `bookmarks` / `notes` / `users` | 2 / 1 / 0 / 2 / 2 / 2 | без изменений | 0 |
| `alembic_version` | 1 | 1 | 0 |

После запуска: `integrity_check` → `ok`; `foreign_key_check` → те же 2 pre-existing нарушения; `pastes.expire_at IS NOT NULL` → 0; сумма `view_count` 71 → 70. Приложение переводит SQLite-соединение в WAL (`journal_mode=wal`); после остановки сервера выполнен `wal_checkpoint(TRUNCATE)`, чтобы копия осталась самодостаточным файлом. Оригинальный backup сохраняет все 36 паст и 42 ревизии.

## 6. Restore rehearsal

Восстановление из логического backup в новый файл:

```bash
cp ~/.capy/work/rivu-23/backup/pastebin-backup-20261230.db ~/.capy/work/rivu-23/restore/pastebin.db
```

### 6.1. Восстановленная копия до upgrade

- SHA-256 `c5d37a96…c03f`, 147 456 байт; `integrity_check` → `ok`.
- 8 таблиц (без `alembic_version`), counts, колонки, индексы и stats полностью совпадают с before-state; хэши содержимого по всем таблицам совпадают с эталоном.
- `alembic current` → пусто, `rc=0` (таблицы `alembic_version` нет — задокументировано).

### 6.2. Повторный upgrade восстановленной копии

```bash
export DATABASE_URL="sqlite:///C:/Users/user/.capy/work/rivu-23/restore/pastebin.db"
python -m alembic -c alembic.ini upgrade head
python -m alembic -c alembic.ini current
python -m alembic -c alembic.ini upgrade head   # повторно — no-op, SHA не изменился
```

- `rc=0`; применены `-> 0001_baseline` и `0001_baseline -> 0002_revitalization_schema`; `alembic current` → `0002_revitalization_schema (head)`.
- Повторный `upgrade head`: `rc=0`, SHA-256 файла не изменился (`1e8bbdd99cd5bc5ecf251b08c35b14ebc11274431320b67bb99b6acc36093f52`, 172 032 байт) — идемпотентно.
- Результат совпадает с первым upgrade: counts (`users` 2, `pastes` 36, `paste_revisions` 42, `paste_links` 2, `stickers` 1, `paste_collaborators` 0, `bookmarks` 2, `notes` 2, `alembic_version` 1), колонки, индексы, stats и хэши legacy-колонок — идентичны; `visibility` у всех 36 = `unlisted`; `is_encrypted` 3/33, `NULL` 0; `session_version` = 0 у обеих записей; `session_epoch` заполнен у обеих (32 hex, 2 уникальных).
- Отличие только в SHA-256 файла и конкретных значениях `session_epoch`: миграция генерирует случайный `session_epoch` каждому пользователю заново (by design), поэтому побайтового совпадения между двумя прогонами миграции нет. `integrity_check` → `ok`; `foreign_key_check` → те же 2 pre-existing нарушения (id 33, 34 → 31, 32).

### 6.3. Повторный запуск приложения на восстановленной копии

Клон `restore/pastebin.db` → `restore/app.db`, uvicorn на порту 15214 с тем же dev-окружением: `/healthz` 200 (`{"status":"ok"}`), `/` 200 (31 118 байт), `/search` 200 (12 184 байта), `/search?q=test` 200 (12 478 байт). После старта — те же counts, что и в первом запуске: `pastes` 33, `paste_revisions` 39, остальные таблицы без изменений; stats совпадают; `integrity_check` → `ok`; FK-нарушения — те же 2 pre-existing. Повторяемость сценария «upgrade → запуск приложения» подтверждена.

## 7. Выводы и замечания

1. **Обновление этой существующей БД безопасно и повторяемо.** Все 8 таблиц и все legacy-данные сохранены без изменений (подтверждено counts и хэшами содержимого), новые колонки и бэкфилл корректны, `alembic upgrade head` идемпотентен, backup/restore проверены, приложение работает на обновлённой копии.
2. **Pre-existing FK-нарушения:** 2 осиротевшие строки `paste_revisions` (id 33, 34 → отсутствующие `pastes` id 31, 32) были в БД до миграции и сохраняются после неё; миграция их не создаёт и не усугубляет. Данные не удалялись; при желании владелец может отдельно разобрать эти две записи.
3. **Очистка истёкших при первом старте:** 3 просроченные по времени пасты и их 3 ревизии удаляются новым `lifespan`-cleanup при первом запуске приложения — это ожидаемое поведение. В резервной копии они сохранены.
4. **Сессии:** после миграции у пользователей заполнены `session_version=0` и случайный `session_epoch`, поэтому старые cookie станут недействительны — пользователям потребуется один раз войти заново (совпадает с риском обновления в `handoff.md` §5.3).
5. **Границы проверки:** выполнен локальный SQLite-сценарий на Windows; PostgreSQL-репетиция в этом прогоне не запускалась (Docker на устройстве недоступен; PG-путь покрыт CI-джобом `postgres` согласно `handoff.md`). Fallback на синтетической legacy-схеме `f2acec5` (`tests/legacy_schema.py`) не потребовался: реальная БД непустая, совместимая и прошла upgrade.
6. **Оригинал не изменялся:** SHA-256 оригинала `f5342aeb42f3fd2d2d1de770fd8b78ea12d7223480b151b1404654ad8f22ffcc` до и после; размер 147 456 байт и mtime 2026-07-16 21:54 не изменились.

## 8. Артефакты и воспроизведение

Рабочая директория `~/.capy/work/rivu-23/` (вне репозитория; в git не коммитится):

- `existing/pastebin.db` — нетронутая копия оригинала (SHA-256 `f5342aeb…ffcc`);
- `backup/pastebin-backup-20261230.db` — логический backup (SHA-256 `c5d37a96…c03f`);
- `backup/pastebin-pristine-raw.db` — побайтовая копия оригинала (SHA-256 `f5342aeb…ffcc`);
- `upgrade/pastebin.db` — копия после `alembic upgrade head` (SHA-256 `c38e71a4…cf99`, 172 032 байт);
- `restore/pastebin.db` — восстановленная из backup и обновлённая копия (SHA-256 `1e8bbdd9…3f52`, 172 032 байт);
- `app/pastebin.db` (SHA-256 `681c3a54…2e60`) и `restore/app.db` (SHA-256 `52dda7d0…45d0`) — копии после запуска приложения и очистки истёкших (33 пасты / 39 ревизий);
- `inspect_db.py`, `compare_db.py`, `smoke_app.py` — вспомогательные скрипты инспекции/сравнения/запуска (только агрегаты, без вывода пользовательских данных);
- JSON-снимки `before.json`, `after_upgrade.json`, `after_app.json`, `restore_before.json`, `restore_after_upgrade.json`, `restore_after_app.json` и логи uvicorn.

Команды воспроизведения (пути-заглушки заменяются на локальные; секреты не коммитятся):

```bash
# 1. копия и backup
cp "<original>/pastebin.db" ~/.capy/work/rivu-23/existing/pastebin.db
sha256sum ~/.capy/work/rivu-23/existing/pastebin.db
# backup API Python (аналог sqlite3 ... ".backup ...") → backup/pastebin-backup-20261230.db

# 2. upgrade
export DATABASE_URL="sqlite:///C:/Users/user/.capy/work/rivu-23/upgrade/pastebin.db"
python -m alembic -c alembic.ini upgrade head
python -m alembic -c alembic.ini current
python -m alembic -c alembic.ini upgrade head

# 3. запуск приложения на копии
export ENVIRONMENT=development
export SECRET_SALT="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export ENABLE_TITLE_FETCH=0
export DATABASE_URL="sqlite:///C:/Users/user/.capy/work/rivu-23/app/pastebin.db"
python -m uvicorn app.main:app --host 127.0.0.1 --port 15213
# curl -fsS http://127.0.0.1:15213/healthz; curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:15213/; .../search

# 4. restore + повторный upgrade
cp ~/.capy/work/rivu-23/backup/pastebin-backup-20261230.db ~/.capy/work/rivu-23/restore/pastebin.db
export DATABASE_URL="sqlite:///C:/Users/user/.capy/work/rivu-23/restore/pastebin.db"
python -m alembic -c alembic.ini upgrade head
python -m alembic -c alembic.ini current
```
