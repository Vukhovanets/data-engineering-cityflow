# Лабораторна №5 — результати

ПІБ / група / student_id: Вихованець Максим Вікторович / ФЕП-34 / S02  
Гілка / commit / Pull Request: lab/05-data-quality -> main / fd754b0 / PR #5 (Vukhovanets/data-engineering-cityflow)  
Версії Python / PostgreSQL / залежностей: Python 3.15.2 / PostgreSQL 17.12 / psycopg 3.3.9, pytest  
Каталог робочого експорту / contract_version / reference_time: runtime/source_01 / cityflow_v1 / 2026-09-08T08:00:00Z (та 2026-10-15T08:00:00Z для Q10)  
Команди запуску (без паролів):
- python lab05/export_sources.py --student S02 --out runtime/source_01
- python lab05/inspect_export.py runtime/source_01
- python lab05/run_sql.py lab05/05_schema.sql
- python -m pytest -q tests/lab05
- python -m pipeline quality --student S02 --input runtime/source_01 --reference-time 2026-09-08T08:00:00Z

## 1. Контрольні тести — лише події з test_data/S02

| Сценарій | Очікування | Фактично | Доказ |
|---|---|---|---|
| normal | 24 accepted / 0 rejected / 0 duplicate | 24 accepted / 0 rejected / 0 duplicate (status: PASS, publish: True) | tests/lab05/test_quality.py::test_fixture_normal (5 passed) |
| mixed | 23 accepted / 6 rejected / 1 duplicate | 23 accepted / 6 rejected / 1 duplicate (publish: True) | tests/lab05/test_quality.py::test_fixture_mixed (5 passed) |
| incomplete | BLOCKED; публікації немає | status: BLOCKED, error_code: INCOMPLETE_EVENT_BATCH, publish: False (23 з 24 подій) | tests/lab05/test_quality.py::test_fixture_incomplete_blocked (5 passed) |
| Зміна порядку mixed | Ті самі кількості та accepted event_id | 23 accepted / 6 rejected / 1 duplicate та ідентична множина accepted_event_ids після random.Random(42).shuffle | tests/lab05/test_quality.py::test_fixture_mixed_order_independence (5 passed) |

## 2. Робочий CityFlow — ваші фактичні кількості

| Сутність | input | accepted | rejected | duplicate | Чи збігається баланс? |
|---|---:|---:|---:|---:|---|
| orders | 6416 | 6416 | 0 | 0 | Так (6416 = 6416 + 0 + 0) |
| items | 13926 | 13926 | 0 | 0 | Так (13926 = 13926 + 0 + 0) |
| events | 3982 | 3419 | 563 | 0 | Так (3982 = 3419 + 563 + 0) |

Для кожної сутності: input = accepted + rejected + duplicate. Попередження не є четвертим класом рядків: Q09 = 1 (розбіжність підсумку total_amount у 1 замовленні) та Q10 = 0 для 2026-09-08T08:00:00Z.

## 3. Публікація та відновлення

| Сценарій | run_id / статус | Стан validated до / після | Доказ |
|---|---|---|---|
| Основний запуск | 3c985d8b-99db-495f-93bc-79be5a8238a7 / WARN (Q09: 1, Q10: 0) | Порожньо (0 / 0 / 0) -> опубліковано 6416 / 13926 / 3419 | Записи у quality.runs, quality.row_decisions, quarantine.records (563) та validated.* |
| Повтор того самого експорту | 3f0f236d-effb-40c5-90a6-7bbe1865669f / WARN (Q09: 1, Q10: 0) | 6416 / 13926 / 3419 -> 6416 / 13926 / 3419 | Новий run_id, незмінний бізнес-стан і суми validated.* |
| Неповний export | 94e81e46-1f39-4832-b36d-0ef47a2c4c9f / BLOCKED (INCOMPLETE_EXPORT) | 6416 / 13926 / 3419 -> 6416 / 13926 / 3419 (без змін) | Відсутні 5 із 7 файлів у runtime/source_incomplete; код завершення 2, validated не зачеплено |
| Збій перед COMMIT | fe2d0eb1-5c6e-465f-9cdb-fe3f47db5c39 / FAILED (INJECTED_BEFORE_COMMIT) | 6416 / 13926 / 3419 -> 6416 / 13926 / 3419 (без змін) | Запуск із --fail-before-commit: транзакція відкотилася, статус FAILED записано окремо |
| Повтор після збою | f149ed33-5d5f-478e-be36-afed681c1d91 / WARN (Q09: 1, Q10: 0) | 6416 / 13926 / 3419 -> 6416 / 13926 / 3419 | Успішне оновлення quality_run_id на f149ed33-5d5f-478e-be36-afed681c1d91 |

### Приклад запису з quarantine.records

- source_name: events, source_row_no: 74
- reason_codes: ["INVALID_EVENT"] (усього 45 записів із event_type = "cancelled", якого немає в дозволеному переліку контракту; ще 518 записів відхилено з кодом ["PARENT_REJECTED"] через відсутність відповідного order_id у 6416 прийнятих замовленнях)
- Первинний payload: {"source": "cityflow_delivery_service", "event_id": "S02-EVT000050696", "order_id": "S02-00006009", "courier_id": "S02-CR00068", "event_type": "cancelled", "_source_key": "S02-EVT000050696", "delivery_id": "S02-D0006009", "occurred_at": "2026-09-01T12:23:56Z", "sequence_no": 2, "available_at": "2026-09-01T12:34:56Z", "payload_version": 1, "service_zone_id": "KYI-Z02", "source_batch_id": "batch_01_normal"}

### Звірка грошових сум accepted orders та validated.orders за валютами

| Валюта | Кількість замовлень | Сума accepted orders | Сума validated.orders | Розбіжність |
|---|---:|---:|---:|---:|
| EUR | 30 | 340.44 | 340.44 | 0.00 |
| UAH | 6337 | 3622598.81 | 3622598.81 | 0.00 |
| USD | 49 | 651.03 | 651.03 | 0.00 |

### Перевірка свіжості (правило Q10) для двох моментів оцінювання

1. reference_time = 2026-09-08T08:00:00Z (run_id: f149ed33-5d5f-478e-be36-afed681c1d91): різниця від max(available_at) не перевищує 10 днів -> Q10 = 0 (попередження відсутнє).
2. reference_time = 2026-10-15T08:00:00Z (run_id: c6b1ffc8-914a-4e01-a6b8-85433d4d9217, --scope test): різниця перевищує поріг у 10 днів -> Q10 = 1, статус запуску WARN, часові мітки подій у джерелі та validated не змінювалися.

## 4. Висновок

У межах лабораторної роботи №5 для варіанта S02 створено декларативний контракт якості даних contracts/cityflow_v1.json (правила Q01–Q10) та реалізовано Python-пакет pipeline із CLI-інтерфейсом python -m pipeline quality і транзакційною публікацією в PostgreSQL (quality, quarantine, validated). Пайплайн класифікує кожен вхідний рядок на accepted, rejected або duplicate, зберігає відхилені записи з первинним JSON-вмістом і причинами в quarantine.records, блокує публікацію при порушенні цілісності маніфесту (BLOCKED) та відкочує зміни при аварійному завершенні (FAILED) без втрати попереднього зрізу validated. Перевірки доводять синтаксичну, доменну та посилальну цілісність даних у межах заданого контракту, але не гарантують бізнес-істинності значень поза межами правил.

## 5. AI BLACK BOX

Для прискорення розробки використовувався ШІ-асистент (Gemini) для проєктування структури контракту contracts/cityflow_v1.json, модулів пакета pipeline/ (validator.py, __main__.py) та модульних тестів tests/lab05/test_quality.py. Показовий запит стосувався реалізації дедуплікації та виявлення конфліктів (правила Q05–Q06) і блокування публікації при неповному пакеті (Q01) без залежності від порядку елементів у масиві. Запропоноване рішення з нормалізацією бізнес-полів у канонічний кортеж і сортуванням за (source_name, source_row_no) було перевірено тестом test_fixture_mixed_order_independence із перемішуванням масивів orders та events, а також живими прогонами на БД cityflow_s02 (зокрема з прапорцем --fail-before-commit та неповним каталогом runtime/source_incomplete). Виправлення знадобилося під час адаптації експорту до структури таблиці stg.lab04_records із ЛР №4 (створення представлень lab04_stg.orders і lab04_stg.delivery_events за колонкою source).
