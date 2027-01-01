[English](README.md) | Русский

<p align="center">
  <img src="docs/logo.svg" alt="Rivulet Bin" width="420">
</p>

Самостоятельно разворачиваемый сервис для обмена кодом, Markdown и ссылками — с шифрованием, историей изменений и совместным редактированием.

## Быстрый старт

Требования: Linux-хост (`amd64` или `arm64`) с Docker и Docker Compose v2. Не нужны git clone, Python и ручное редактирование `.env`.

Скачайте версионируемый установщик из релиза v1.0.1 по HTTPS и запустите его, только если скачивание прошло успешно:

```bash
curl -fsSL -o rivulet-install.sh https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh && bash rivulet-install.sh
```

Установщик спросит:

- каталог установки (Enter = `./rivulet-bin`);
- HTTP-порт (Enter = `15212`);
- пароль PostgreSQL скрытым вводом (Enter = сгенерировать надёжный случайный пароль). Пароль PostgreSQL — это учётные данные базы, а не аккаунт Rivulet Bin: аккаунт создаётся в веб-интерфейсе после запуска. `SECRET_SALT` генерируется автоматически.

Когда оба контейнера станут healthy и `/healthz` вернёт HTTP 200, откройте [http://localhost:15212](http://localhost:15212) (или выбранный вами порт). По умолчанию привязка `127.0.0.1` (только локально); для доступа извне используйте `--bind 0.0.0.0` или адрес только за HTTPS reverse proxy и задайте `--public-url` — см. [HTTPS и reverse proxy](docs/guide.md#https-and-reverse-proxy). Полный список параметров: `bash rivulet-install.sh --help` (`--dir`, `--port`, `--bind`, `--public-url`, `--version`, `--non-interactive`, `--password-stdin`, `--dry-run`). Повторный запуск на существующей установке ничего не меняет и показывает, как проверить статус, логи и обновление.

Отдельная проверка скачанного файла по SHA-256:

```bash
curl -fsSLO https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh
curl -fsSLO https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1/install.sh.sha256
sha256sum -c install.sh.sha256
bash install.sh
```

Ручная установка через Docker Compose (включая Windows/macOS с Docker), HTTPS/reverse proxy, резервное копирование, обновление и инструкции для разработки — в [docs/guide.md](docs/guide.md). Установщик одной командой работает только в Linux/Bash; PowerShell-установщик не предусмотрен.

## Скриншоты

Снято с `main` (v1.0.0) на синтетических демо-данных; маршруты, размеры экранов, темы и описания кадров перечислены в [`docs/screenshots/manifest.json`](docs/screenshots/manifest.json).

| | |
| --- | --- |
| ![Главная — Classic light](docs/screenshots/01-home-classic-light.png) **Главная / редактор публикации** — Classic light с демо-черновиком Markdown | ![Просмотр пасты — Markdown](docs/screenshots/02-view-markdown-classic-light.png) **Просмотр пасты** — чек-лист, блок кода, wiki-ссылки и стикеры |
| ![Редактор с живым предпросмотром](docs/screenshots/03-edit-live-preview-classic-light.png) **Редактор** — исходник с живым предпросмотром Markdown, очищаемым на сервере | ![Личный кабинет](docs/screenshots/04-account-workspace-classic-light.png) **Личный кабинет** — Сохранённые, Общие, Закладки, Заметки, Короткие ссылки, Настройки |
| ![Diff ревизий](docs/screenshots/05-revisions-diff-classic-light.png) **Ревизии** — параллельный diff со статистикой изменений | ![Подтверждение одноразовой ссылки](docs/screenshots/06-confirm-burn-classic-light.png) **Одноразовая ссылка** — подтверждение перед расходованием просмотра |
| ![Публичный поиск](docs/screenshots/07-search-classic-light.png) **Поиск** — только публичные пасты | ![Мобильный вид](docs/screenshots/08-view-mobile-classic-light.png) **Мобильный вид** — просмотр пасты 390×844 с нижней панелью действий |
| ![Главная — Classic dark](docs/screenshots/09-home-classic-dark.png) **Classic dark** — главная в тёмной теме | ![Главная — Workbench light](docs/screenshots/10-home-workbench-light.png) **Workbench light** — альтернативная тёпло-оранжевая палитра |
| ![Главная — русский интерфейс](docs/screenshots/11-home-ru-classic-light.png) **Русский интерфейс** — главная на русском | ![Одноразовая ссылка на русском](docs/screenshots/12-confirm-burn-ru-classic-light.png) **Русский интерфейс** — локализованное подтверждение и слоган |

## Возможности

- **Публикуйте осознанно** — `unlisted` по умолчанию (только по ссылке, никогда не попадает в публичный поиск), явные `public` (индексируется поиском) или `private` (только владелец и соавторы). Одноразовые пасты и пасты с лимитом просмотров (`burn`, 10/100 просмотров, срок 1h/1d/1w/1m) показывают страницу подтверждения «Открыть материал», атомарно расходуют просмотр и выдают кратковременный подписанный доступ к raw/PDF.
- **Шифруйте в браузере** — zero-knowledge пасты с AES-GCM-256, фрагмент `#key=` никогда не попадает на сервер; просмотры, предпросмотры, экспорты, ревизии и логи видят только шифртекст.
- **Сохраняйте документы живыми** — секретные ссылки редактирования, роли владельца и соавторов, снимки ревизий с diff бок о бок, чек-листы, фиксирующие ревизии, `[[wiki-ссылки]]` с обратными ссылками, стикеры и личный кабинет с версионируемым импортом и экспортом JSON.
- **Запускайте где угодно** — одно приложение FastAPI с SQLite локально или PostgreSQL 16 в Docker Compose, миграции Alembic, непривилегированный контейнер с healthcheck, мультиархитектурный (`linux/amd64`, `linux/arm64`) образ GHCR, PWA-оболочка, интерфейс EN/RU, тёмная/светлая/авто темы и палитры Classic (по умолчанию) / Workbench.

## Документация

- [docs/guide.md](docs/guide.md) — полное руководство: установщик одной командой, ручной Docker Compose и `.env.example`, конфигурация, HTTPS и reverse proxy, управление стеком, резервное копирование и обновление, возможности, тесты, самостоятельный хостинг.
- [docs/security.md](docs/security.md) — сессии, CSRF, матрица прав, лимиты запросов, правила получения `<title>`.
- [docs/revisions.md](docs/revisions.md) и [docs/pdf-export.md](docs/pdf-export.md) — хранение ревизий и детали экспорта PDF.
- [docs/screenshots/manifest.json](docs/screenshots/manifest.json) — маршруты, размеры экранов и описания всех скриншотов.
- [CHANGELOG.md](CHANGELOG.md) — заметки о релизах; [docs/revitalization/](docs/revitalization/) — передача программы RIVU-04, решения и аудит.

## Лицензия

GNU Affero General Public License v3.0 (AGPL-3.0) — см. [LICENSE](LICENSE). Встроенные сторонние ресурсы сохраняют собственные лицензии ([app/static/vendor/README.md](app/static/vendor/README.md)).
