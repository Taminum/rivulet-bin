# Rivulet Bin — политика ревизий и retention (P1-03, D-05)

Статус: 2026-12-30. Решение D-05 зафиксировано в [revitalization/decisions.md](revitalization/decisions.md).

## Что считается ревизией

- Каждое создание материала (`event="created"`), сохранение из редактора (`event="saved"`) и переключение чек-листа (`event="toggled"`) записывают полный снапшот `content`, `title`, `syntax`, `view_mode` и автора в `paste_revisions`.
- Ревизия создаётся в той же транзакции, что и изменение `pastes.content`, поэтому состояние материала и истории не расходятся.
- Просмотр исторического снапшота или сравнения (`/revisions/...`) — только чтение: он не меняет текущее содержимое и не создаёт ревизию.
- Шифрованные материалы хранят в ревизиях только шифротекст; plaintext и ключ на сервер не попадают (P1-02).
- Конкурентные сохранения и переключения защищены блокировкой/повтором записи (`WRITE_RETRY_ATTEMPTS`, `with_for_update`, обработка `IntegrityError`/`OperationalError`), уникальность `(paste_id, revision_number)` гарантирует отсутствие потери или дублирования номеров.

## Retention по умолчанию

- **История не обрезается автоматически.** Никакого TTL, `DELETE` по возрасту, «последние N ревизий» или фоновой очистки в приложении нет.
- Ограничение размера контента (`MAX_CONTENT_SIZE`, по умолчанию 200 000 символов) действует на сам материал и на каждый снапшот, но не удаляет старые ревизии.
- Истечение/удаление материала (`expire_at`, burn, удаление аккаунта) удаляет связанные ревизии каскадом вместе с материалом — это часть контракта удаления материала, а не retention-очистка.
- **Quota/очистка — только явная.** Если в будущем понадобится квота (например, лимит ревизий на материал или общего объёма), она должна:
  1. включаться отдельной настройкой (по умолчанию выключена);
  2. сначала выдавать отчёт: сколько ревизий/байт будет удалено, по каким материалам, с каким порогом;
  3. выполняться только после подтверждения владельца/оператора, с предварительным backup БД;
  4. логировать/показывать фактический результат очистки.
  Молчаливая потеря истории запрещена. Автоматического quota-кода в этой ветке нет намеренно.

## Метрики объёма

Скрипт (использует `DATABASE_URL` из окружения или значение по умолчанию, как приложение):

```bash
python scripts/revision_metrics.py
```

Он выводит JSON: `total_revisions`, `total_content_bytes`, `average_content_bytes`, `max_content_bytes`, `by_event`, `top_pastes` (топ-10 по сумме байт контента), `growth_by_day` (число ревизий и байт по дням). `content_bytes` — именно UTF-8 байты, а не число символов. Реализация — `app/revision_metrics.py::collect_revision_metrics`: для SQLite используется `length(CAST(content AS BLOB))`, для PostgreSQL — `octet_length(content)`; остальные функции (`coalesce`, `sum`, `date`) переносимы между диалектами.

То же самое можно получить SQL-запросами (ниже вариант для SQLite; в PostgreSQL замените `LENGTH(CAST(... AS BLOB))` на `OCTET_LENGTH(...)`):

```sql
-- Общий объём истории
SELECT COUNT(*) AS revisions,
       COALESCE(SUM(LENGTH(CAST(content AS BLOB))), 0) AS content_bytes,
       COALESCE(MAX(LENGTH(CAST(content AS BLOB))), 0) AS max_revision_bytes
FROM paste_revisions;

-- По событиям
SELECT event, COUNT(*) FROM paste_revisions GROUP BY event;

-- Топ материалов по объёму истории
SELECT p.slug, COUNT(r.id) AS revisions,
       COALESCE(SUM(LENGTH(CAST(r.content AS BLOB))), 0) AS content_bytes
FROM paste_revisions r JOIN pastes p ON p.id = r.paste_id
GROUP BY p.id, p.slug
ORDER BY content_bytes DESC
LIMIT 10;

-- Рост по дням
SELECT DATE(created_at) AS day, COUNT(*) AS revisions,
       COALESCE(SUM(LENGTH(CAST(content AS BLOB))), 0) AS content_bytes
FROM paste_revisions
GROUP BY DATE(created_at)
ORDER BY day;
```

## Безопасная очистка (если когда-то понадобится)

1. Сделать backup БД (SQLite-файл или `pg_dump`) и проверить restore на копии.
2. Запустить отчёт по метрикам выше и зафиксировать план (какие `paste_id`/`revision_number`, сколько байт).
3. Удалять только явно перечисленные ревизии, оставляя как минимум последнюю и `created` (если политика требует), в одной транзакции с проверкой количества удалённых строк.
4. Повторить метрики и проверить, что текущие материалы и страницы `/revisions` открываются.

## Проверки

- `tests/test_races.py`: конкурентные правки и toggle дают различные последовательные номера ревизий без потери; toggle пишет ревизию; снапшот не меняет текущее содержимое.
- `tests/test_tasks.py`: toggle вложенных/ordered чек-листов пишет ревизию и отражается в истории/сравнении.
- `tests/test_revisions_policy.py`: метрики объёма, отсутствие автоматического обрезания истории.
- `tests/test_e2e_flow.py`: шифрованные материалы хранят в ревизиях только шифротекст.
