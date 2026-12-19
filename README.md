# Operations Automation Hub

Учебный backend-проект на Python для автоматизации первичной обработки операционных заявок.

Сервис принимает заявки через REST API и CSV-файлы, валидирует данные, исключает дубликаты при импорте и сохраняет заявки в PostgreSQL. Фоновая обработка на базе Celery и Redis применяет бизнес-правила и сохраняет решение по каждой заявке.

Все примеры и тестовые сценарии используют синтетические данные.

## Реализованная функциональность

- Создание и получение отдельных заявок через REST API.
- Валидация CSV с отчётом об ошибках и повторяющихся идентификаторах.
- Частичный импорт CSV с сохранением новых валидных заявок и созданием связанного Job.
- Асинхронный запуск обработки Job через Celery.
- Определение статуса заявки и причины решения по результатам проверок.
- Управление схемой БД через Alembic, логирование и автоматизированные тесты.

## Технологический стек

| Область | Технологии |
| --- | --- |
| Язык и управление зависимостями | Python 3.12, uv |
| REST API и валидация | FastAPI, Uvicorn, Pydantic |
| Хранение данных | PostgreSQL 17, SQLAlchemy 2, psycopg, Alembic |
| Фоновая обработка | Celery, Redis 7 |
| Локальная инфраструктура | Docker, Docker Compose |
| Качество кода | pytest, Ruff |

## Архитектура

```mermaid
flowchart TD
    Client["Клиент REST API"] --> API["FastAPI"]
    API --> CSV["CSV-валидация"]
    CSV --> Import["RequestImportService"]
    API --> Repo["Репозитории"]
    Import --> Repo
    Repo --> DB[("PostgreSQL")]
    API --> Redis[("Redis Broker")]
    Redis --> Worker["Celery Worker"]
    Worker --> Decision["JobDecisionService / RequestDecisionService"]
    Decision --> Repo
```

При импорте CSV новые заявки сохраняются со статусом `NEW` и привязываются к Job со статусом `PENDING`. Запуск обработки передаёт идентификатор Job и результаты проверок в очередь. Воркер применяет бизнес-правила и сохраняет статус и причину решения в PostgreSQL.

## Быстрый старт

Для запуска необходимы uv, Docker с Docker Compose и запущенный Docker Engine (например, Docker Desktop).

Все команды выполняются из корня проекта.

### 1. Подготовить окружение

```bash
uv sync --locked
uv run python --version
test -f .env || cp .env.example .env
```

Проверьте согласованность настроек PostgreSQL в `.env`.

| Переменная | Назначение |
| --- | --- |
| `POSTGRES_HOST` | `127.0.0.1` при запуске API на хосте |
| `POSTGRES_PORT` | `55432` — опубликованный порт PostgreSQL |
| `POSTGRES_DB` | `operations_automation_hub` |
| `POSTGRES_USER` | `operations_user` |
| `POSTGRES_PASSWORD` | Локальный пароль PostgreSQL |
| `CELERY_BROKER_URL` | Переменная окружения процесса, по умолчанию `redis://127.0.0.1:6379/0` |

Настройки PostgreSQL загружаются из `.env` или окружения. При изменении адреса Redis установите `CELERY_BROKER_URL` в окружении API, воркера и отправителя задачи. Файл `.env` исключён из Git.

### 2. Запустить PostgreSQL и Redis

```bash
docker compose up -d --wait postgres
uv run --locked alembic upgrade head
docker run --rm -d --name oah-redis -p 127.0.0.1:6379:6379 redis:7-alpine
docker exec oah-redis redis-cli ping
```

Ожидаемый ответ Redis — `PONG`. Docker Compose управляет PostgreSQL, Redis запускается отдельным контейнером.

### 3. Запустить Celery worker

Выполните команду в отдельном терминале.

```bash
uv run --locked celery -A operations_automation_hub.celery_app:celery_app \
  worker --loglevel=INFO --pool=solo
```

### 4. Запустить API

Запустите сервер в другом терминале.

```bash
uv run --locked uvicorn operations_automation_hub.main:app \
  --reload --host 127.0.0.1 --port 8000 --log-config logging.json
```

Проверьте доступность API.

```bash
curl -sS http://127.0.0.1:8000/health
```

Ожидаемый ответ — `{"status":"ok"}`. Эндпоинт проверяет доступность API. Состояние PostgreSQL и Redis проверяется отдельно.

- [Swagger UI](http://127.0.0.1:8000/docs)
- [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)

## REST API

| Метод | Эндпоинт | Назначение |
| --- | --- | --- |
| GET | `/` | Приветственное сообщение |
| GET | `/health` | Проверка доступности API |
| POST | `/requests` | Создание заявки |
| GET | `/requests/{request_id}` | Получение заявки по UUID |
| POST | `/imports/csv/validate` | Валидация CSV без сохранения |
| POST | `/imports/csv` | Импорт заявок в PostgreSQL |
| GET | `/jobs/{job_id}` | Получение Job по UUID |
| POST | `/jobs/{job_id}/process?request_id=<uuid>` | Запуск фоновой обработки Job с одной заявкой |

Создание отдельной заявки возвращает HTTP 201. При повторном `external_request_id` API возвращает HTTP 409.

### CSV-валидация и импорт

Оба эндпоинта принимают multipart-поле `file` с CSV в кодировке UTF-8 размером до 1 MiB. CSV должен содержать следующие столбцы.

```csv
external_request_id,client_name,phone,email,inn,product_type,amount,created_at
```

Валидируйте [тестовый файл](examples/csv/validation_demo.csv).

```bash
curl -sS -F 'file=@examples/csv/validation_demo.csv;type=text/csv' \
  http://127.0.0.1:8000/imports/csv/validate
```

HTTP 200 содержит две валидные записи (включая дубликаты), одну ошибку суммы в записи №4 и повторяющийся идентификатор `DEMO-001`. Результат включает `valid_records`, `issues` и `duplicate_request_ids`.

Импортируйте одну валидную заявку.

```bash
curl -sS -F 'file=@-;filename=requests.csv;type=text/csv' \
  http://127.0.0.1:8000/imports/csv <<'CSV'
external_request_id,client_name,phone,email,inn,product_type,amount,created_at
CSV-DEMO-001,Тестовый клиент,+70000000001,operator@example.test,000000000001,LOAN,125000.50,2026-10-10T10:00:00
CSV
```

При первом импорте в чистую БД ожидается `imported_count: 1` и Job со статусом `PENDING`. При повторном запросе — `imported_count: 0` и `existing_request_ids: ["CSV-DEMO-001"]`.

| Поле ответа импорта | Значение |
| --- | --- |
| `job` | Созданный Job или `null`, если новых заявок нет |
| `imported_count` | Количество сохранённых заявок |
| `issues` | Ошибки валидации полей с номерами записей |
| `duplicate_request_ids` | Повторяющиеся ID среди валидных записей |
| `existing_request_ids` | ID уникальных валидных заявок, уже сохранённых в БД |

При импорте исключаются все записи с повторяющимся ID в файле и заявки, которые уже существуют в БД. Если подходящих заявок нет, импорт возвращает HTTP 200 с `job: null` и `imported_count: 0`. Новые записи и Job сохраняются в одной транзакции.

Общие HTTP-статусы для обоих эндпоинтов.

| Статус | Значение |
| --- | --- |
| 200 | Файл обработан. Ошибки отдельных записей возвращаются в результате |
| 400 | Ошибка структуры CSV, парсинга или кодировки |
| 413 | Размер файла превышает 1 MiB |
| 422 | Отсутствует файл или нарушен контракт запроса |

Ограничение размера применяется после приёма multipart-загрузки.

## Бизнес-логика

Правила в [decide_request](src/operations_automation_hub/services/request_decision.py) применяются в приведённом ниже порядке. Первое выполненное условие определяет решение.

| Условие | Статус заявки | Причина |
| --- | --- | --- |
| Проверка ИНН не пройдена | `REJECTED` | `INVALID_INN` |
| Risk Score ≥ 80 | `MANUAL_REVIEW` | `HIGH_RISK_SCORE` |
| Отрицательный скоринг | `REJECTED` | `SCORING_DECLINED` |
| Сумма > 500 000 | `MANUAL_REVIEW` | `HIGH_AMOUNT` |
| Остальные случаи | `APPROVED` | `AUTOMATIC_APPROVAL` |

## Демонстрация фоновой обработки

После выполнения быстрого старта создайте Job с одной синтетической заявкой.

```bash
uv run --locked python scripts/seed_job_demo.py
```

Скрипт сохранит обе записи и выведет `JOB_UUID` и `REQUEST_UUID`. Подставьте эти значения в запрос.

```bash
curl -sS -X POST -w '\nHTTP %{http_code}\n' \
  'http://127.0.0.1:8000/jobs/<JOB_UUID>/process?request_id=<REQUEST_UUID>'
```

Ожидаемый ответ — HTTP 202 и `task_id`. Дождитесь сообщения `succeeded` с этим ID в логе воркера и проверьте заявку.

```bash
curl -sS 'http://127.0.0.1:8000/requests/<REQUEST_UUID>'
```

Ожидаемый статус — `MANUAL_REVIEW`. Причину решения можно проверить в PostgreSQL.

```bash
docker compose exec postgres psql -U operations_user -d operations_automation_hub
```

```sql
SELECT request_id, status, decision_reason, job_id
FROM requests
WHERE request_id = '<REQUEST_UUID>';
```

Ожидаемые значения — `MANUAL_REVIEW` и `HIGH_RISK_SCORE` (эндпоинт передаёт фиксированный Risk Score 85, успешную проверку ИНН и отрицательный скоринг). UUID Job должен совпадать с выведенным скриптом. Для выхода из psql используйте `\q`.

## Тестирование и качество кода

Для всех тестов подготовьте `.env` на основе `.env.example`.

```bash
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

По умолчанию pytest исключает тесты с маркером `integration`. Сейчас один тест, `tests/test_celery_app.py::test_run_job_decisions`, использует PostgreSQL без этого маркера. До исправления маркировки используйте следующую команду для запуска тестов без работающей БД.

```bash
uv run --locked pytest -k 'not test_run_job_decisions or test_run_job_decisions_task'
```

Интеграционные тесты запускайте на локальной БД с синтетическими данными после запуска PostgreSQL и применения миграций.

```bash
uv run --locked pytest -m integration
```

Тесты с маркером `integration` проверяют работу с PostgreSQL. Тест эндпоинта обработки Job подменяет отправку задачи в очередь. Сквозная демонстрация выше проверяет также Redis и Celery worker.

## Структура проекта

```text
src/operations_automation_hub/
├── main.py           # REST API
├── core/             # Настройки
├── schemas/          # Pydantic-схемы
├── models/           # SQLAlchemy-модели
├── repositories/     # Доступ к данным
├── importers/        # Парсинг и валидация CSV
├── services/         # Импорт и бизнес-правила
├── database.py       # Подключение и сессии SQLAlchemy
├── celery_app.py     # Celery и постановка задач
└── job_runner.py     # Выполнение обработки в транзакции
alembic/              # Миграции БД
tests/                # Автоматизированные тесты
examples/             # Примеры CSV и логирования
scripts/              # Подготовка демонстрационных данных
```

## Управление локальным окружением

```bash
docker compose ps
docker compose logs postgres
uv run --locked alembic current
```

При проблемах подключения проверьте публикацию порта командой `docker compose port postgres 5432`. Ожидаемый адрес — `127.0.0.1:55432`.

Для проверки регистрации задач и доставки сообщения можно использовать работающий воркер.

```bash
uv run --locked celery -A operations_automation_hub.celery_app:celery_app inspect registered
uv run --locked python -c "from operations_automation_hub.celery_app import smoke_task; print(smoke_task.delay().id)"
```

Воркер должен вывести `succeeded` и результат `PONG` с ID отправленной задачи.

Для остановки API и воркера нажмите Ctrl+C в соответствующих терминалах. Затем остановите инфраструктуру.

```bash
docker stop oah-redis
docker compose stop postgres
```

`docker compose down` удаляет контейнер PostgreSQL и сохраняет данные в volume. `docker compose down -v` удаляет также локальные данные. После пересоздания БД выполните `uv run --locked alembic upgrade head`.

## Текущие ограничения и планы

- Поддерживается CSV. Поддержка XLSX запланирована.
- Эндпоинт обработки принимает Job ровно с одной заявкой. Многозаявочная обработка реализована на уровне сервиса.
- Результаты проверок для запуска через API пока фиксированы. Планируются внешние mock-интеграции.
- Воркер обновляет статусы заявок. Переходы Job между статусами ещё предстоит реализовать.
- Планируется развитие мониторинга и покрытия сквозных сценариев.
