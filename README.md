
## Status
Lab 1 completed successfully.
## Лабораторна робота №2: PostgreSQL у пайплайні даних (S02)

- **Середовище:** PostgreSQL 17.12, Python 3.15.2 (`psycopg[binary]`, `python-dotenv`).
- **Налаштування:** скопіювати `.env.example` у `.env` та вказати параметри підключення до локальної БД `cityflow_s02`.
- **Порядок запуску:**
  1. Ініціалізація схем і таблиць (`stg`, `core`, `audit`):
     `psql -U postgres -h localhost -d cityflow_s02 -f sql/lab02/01_init_schemas_and_tables.sql`
  2. Завантаження у staging, валідація та публікація у core:
     `python src/lab02/pipeline.py S02_v1`
  3. Контрольні SQL-перевірки:
     `psql -U postgres -h localhost -d cityflow_s02 -f sql/lab02/04_verification_queries.sql`
  4. Тести надійності (зламаний заголовок і транзакційний ROLLBACK):
     `python tests/test_lab02_reliability.py`

## Лабораторна робота №4: Надійний прийом даних (Ingestion)

Реалізовано модуль прийому даних (`src/lab04/student.py`) із ZIP-архівів (`PACKAGE_INFO.json`, `orders.csv`, `order_items.csv` з перевіркою розмірів та SHA-256) та курсорного REST API (`/api/v1/delivery-events` з повторними спробами для HTTP 429/500/502/503/504, підтримкою `Retry-After` та збереженням raw-відповідей до розбору JSON).

- **Команди конвеєра:**
  - `python src/lab04/main.py check` — перевірка доступності API та `student_id`.
  - `python src/lab04/main.py init-db` — створення таблиць `stg.lab04_records` та `audit.lab04_runs`.
  - `python src/lab04/main.py run` — атомарне завантаження даних у PostgreSQL.
  - `python src/lab04/main.py verify` — звірка фактичної кількості записів у `stg.lab04_records` з очікуваними.
- **Звіт про результати:** `docs/lab04/results.md`.

## Лабораторна робота №4: Надійний прийом даних (Ingestion)

Реалізовано модуль прийому даних (`src/lab04/student.py`) із ZIP-архівів (`PACKAGE_INFO.json`, `orders.csv`, `order_items.csv` з перевіркою розмірів та SHA-256) та курсорного REST API (`/api/v1/delivery-events` з повторними спробами для HTTP 429/500/502/503/504, підтримкою `Retry-After` та збереженням raw-відповідей до розбору JSON).

- **Команди конвеєра:**
  - `python src/lab04/main.py check` — перевірка доступності API та `student_id`.
  - `python src/lab04/main.py init-db` — створення таблиць `stg.lab04_records` та `audit.lab04_runs`.
  - `python src/lab04/main.py run` — атомарне завантаження даних у PostgreSQL.
  - `python src/lab04/main.py verify` — звірка фактичної кількості записів у `stg.lab04_records` з очікуваними.
- **Звіт про результати:** `docs/lab04/results.md`.
