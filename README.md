# Operations Automation Hub

Учебный Python Backend-проект: внутренняя платформа для автоматизации первичной обработки операционных заявок.

## Цель проекта

Система будет принимать CSV/XLSX-файлы с синтетическими заявками, валидировать их, сохранять данные в PostgreSQL и запускать фоновую обработку через внешние mock-интеграции.

Проект не использует реальные персональные, банковские или чувствительные данные.

## Технологии

- Python 3.12
- uv
- pytest
- Ruff
- FastAPI
- PostgreSQL
- SQLAlchemy
- Alembic
- Docker
- Docker Compose

Стек будет расширяться постепенно: Redis, Celery, интеграции и мониторинг.

## Подготовка окружения

Установить зависимости и создать виртуальное окружение:

```bash
uv sync
```

Проверить версию Python, используемую проектом:

```bash
uv run python --version
```

## Проверки качества

Запустить тесты:

```bash
uv run pytest
```
По умолчанию `uv run pytest` запускает тесты без внешней инфраструктуры.

Integration-тесты требуют запущенного PostgreSQL и применённой схемы БД:

```bash
docker compose up -d postgres
uv run alembic upgrade head
uv run pytest -m integration
```

Проверить текущую revision Alembic:

```bash
uv run alembic current
```

Проверить код линтером:

```bash
uv run ruff check .
```

Проверить форматирование:

```bash
uv run ruff format --check .
```

Применить автоматическое форматирование:

```bash
uv run ruff format .
```

## Дополнительно

### Как создать `.env`

Создайте локальный файл переменных окружения на основе шаблона:

```bash
cp .env.example .env
```
При необходимости измените значение `POSTGRES_PASSWORD` в локальном файле `.env`. Файл `.env` не должен попадать в Git.

### Как поднять PostgreSQL

Перед запуском установите и запустите Docker Desktop

Проверить итоговую конфигурацию Docker Compose:

```bash
docker compose config
```
Запустить PostgreSQL в фоновом режиме:

```bash
docker compose up -d
```
или для повторного запуска

```bash
docker compose start postgres
```

Проверить статус

```bash
docker compose ps
```

Проверка готовности через pg_isready

```bash
docker compose exec postgres pg_isready -U operations_user -d operations_automation_hub
```

Посмотреть логи

```bash
docker compose logs postgres
```

Остановить контейнер, без его удаления

```bash
docker compose stop
```

Удалить контейнер (останавливает и удаляет контейнеры и сеть проекта, но сохраняет named volume `postgres_data` и данные PostgreSQL)

```bash
docker compose down
```

Удалить контейнер (дополнительно удаляет named volume, поэтому локальная база будет полностью очищена)

```bash
docker compose down -v
```

#### Восстановление локальной БД после `docker compose down -v`

> `docker compose down -v` удаляет named volume `postgres_data`.
> Для этого учебного проекта это допустимо только для локальной БД с синтетическими данными.
> После удаления volume PostgreSQL запускается с чистой БД без таблиц и Alembic revision.

Чтобы восстановить локальную схему БД:

```bash
docker compose up -d postgres
docker compose ps
uv run alembic upgrade head
uv run alembic current
uv run pytest -m integration
```

Ожидаемый результат `uv run alembic current` — текущая последняя Alembic revision с отметкой `(head)`.

Подключиться к БД + SQL-команда для проверки

```bash
docker compose exec postgres psql -U operations_user -d operations_automation_hub -c "SELECT current_database(), current_user;"
```

#### PostgreSQL работает в Docker, но Python получает `Connection refused`

Если контейнер имеет статус `healthy`, но Python/FastAPI, запущенный на macOS, не подключается к `127.0.0.1:55432`, проверь публикацию порта:

```bash
docker compose ps
docker compose port postgres 5432
```

В выводе `docker compose ps` должен быть опубликованный порт, похожий на:

```text
127.0.0.1:55432->5432/tcp
```

Если отображается только:

```text
5432/tcp
```

Если порт не опубликован, PostgreSQL доступен внутри Docker network,
но приложение, запущенное на хост-машине, не сможет подключиться
к нему через 127.0.0.1:55432.

Для пересоздания контейнера без удаления named volume:

```bash
docker compose up -d --force-recreate postgres
```

### PostgreSQL: важные моменты

- Локальные переменные PostgreSQL лежат в `.env`.
- `.env` создаётся на основе `.env.example`.
- `.env` не коммитится.
- При запуске FastAPI на хосте используйте `POSTGRES_HOST=127.0.0.1` и `POSTGRES_PORT=55432`.
- Когда FastAPI будет запущен в Docker Compose, hostname будет `postgres` — имя Compose-сервиса.
- Внутри Docker-контейнера `localhost` указывает на сам контейнер FastAPI, а не на PostgreSQL.

### Локальная проверка Celery
Проверка подтверждает доставку и выполнение пробной задачи через Redis и Celery. Она не запускает обработку Job и не требует PostgreSQL.
- Запустить Redis
```bash
docker run --rm -d --name oah-redis-smoke -p 127.0.0.1:6379:6379 redis:7-alpine
docker exec oah-redis-smoke redis-cli ping
```
Ожидаемый ответ Redis — PONG.

- Запустить воркер в первом терминале.
```bash
uv run --locked celery \
  -A operations_automation_hub.celery_app:celery_app \
  worker --loglevel=INFO --pool=solo
```

- Во втором терминале проверь, какие задачи зарегистрированы у воркера. Используй тот же `CELERY_BROKER_URL`, что и при запуске воркера.

```bash
uv run --locked celery \
  -A operations_automation_hub.celery_app:celery_app \
  inspect registered
```

В ответе воркера должны быть две задачи:

```text
* operations_automation_hub.celery_app.run_job_decisions_task
* operations_automation_hub.celery_app.smoke_task
```

Этот список подтверждает, что воркер знает обе задачи. Команда не запускает ни одну из них и не проверяет запись в PostgreSQL.

```bash
uv run --locked python -c "from operations_automation_hub.celery_app import smoke_task; print(smoke_task.delay().id)"
```
Вывод отправителя — ID задачи, а признак успеха — succeeded ...: 'PONG' с тем же ID в логе воркера.

- Нажать Ctrl+C в терминале воркера, затем выполнить docker stop oah-redis-smoke. Из-за --rm контейнер удалится, поэтому для следующей проверки нужно снова выполнить docker run, а не docker start.

### Отправка одного Job через Celery

Пример предназначен только для локальной БД с синтетическими данными.
Перед запуском подставьте UUID существующего Job и UUID заявки,
которая принадлежит этому Job. У отправителя и воркера должен быть
одинаковый `CELERY_BROKER_URL`, а воркер должен быть настроен на эту БД.

```bash
uv run --locked python - <<'PY'
from uuid import UUID

from operations_automation_hub.celery_app import enqueue_job_decisions
from operations_automation_hub.services.request_decision import ScoringStatus

job_id = "REPLACE_WITH_JOB_UUID"
request_id = "REPLACE_WITH_REQUEST_UUID"

if job_id.startswith("REPLACE_") or request_id.startswith("REPLACE_"):
    raise SystemExit("Сначала подставьте UUID существующих Job и заявки")

task_id = enqueue_job_decisions(
    job_id=UUID(job_id),
    checks_by_request_id={
        UUID(request_id): {
            "inn_is_valid": True,
            "risk_score": 85,
            "scoring_status": ScoringStatus.DECLINED,
        },
    },
)
print(task_id)
PY
```

Команда выводит ID задачи Celery, а не ID Job и не результат обработки.
По этому ID найдите выполнение задачи в логе воркера. Результат обработки
заявки проверяется отдельно в PostgreSQL.


#### Критерий успешной сквозной проверки

Сквозная проверка считается успешной, если выполнены все условия:

- Job и связанная с ним заявка заранее сохранены в PostgreSQL (`COMMIT` выполнен до отправки задачи).
- Celery worker подключён к тому же Redis broker и PostgreSQL, что и отправитель.
- В логе worker есть запись `succeeded` с тем же ID задачи Celery, который вывел отправитель.
- После выполнения задачи результат заявки подтверждён отдельным запросом к PostgreSQL:

```sql
SELECT request_id, status, decision_reason, job_id
FROM requests
WHERE request_id = '<REQUEST_UUID>';
```

Для проверки с `risk_score = 85` и `inn_is_valid = True` ожидаются:

- `status` — `MANUAL_REVIEW`;
- `decision_reason` — `HIGH_RISK_SCORE`;
- `job_id` — UUID проверяемого Job.

### Отправка одного Job через API

`POST /jobs/{job_id}/process?request_id=<uuid>` принимает Job с одной
привязанной заявкой и возвращает HTTP `202` с `task_id`.
`202` означает, что задача принята, а не что обработка завершилась.

Интеграционный тест `test_process_job_returns_accepted` использует тестовую
PostgreSQL и проверяет HTTP `202`, `task_id` в ответе и аргументы,
с которыми эндпоинт вызывает `enqueue_job_decisions`. Отправка в очередь
подменена: тест не проверяет доставку задачи в Redis и её выполнение воркером.

Для локальной проверки подставьте UUID сохранённого Job и его единственной
синтетической заявки. Перед запросом запустите API и Celery worker;
оба должны использовать один и тот же Redis broker и одну и ту же локальную базу PostgreSQL.

```bash
curl -sS -X POST \
  -w '\nHTTP %{http_code}\n' \
  'http://127.0.0.1:8000/jobs/<JOB_UUID>/process?request_id=<REQUEST_UUID>'
```

Ожидаемый ответ — HTTP `202` и `task_id`. Для сквозной проверки найдите
этот ID в логе воркера и проверьте результат заявки в PostgreSQL по
критериям из предыдущего раздела.

### CSV-валидация

`POST /imports/csv/validate` — проверка CSV-файла с заявками **без сохранения в базу**.
Endpoint принимает multipart-файл и возвращает результат проверки: какие заявки
корректны, какие поля содержат ошибки и какие `external_request_id` повторяются.
Это не импорт в PostgreSQL и не создание Job — только валидация.

Ожидаемый результат: HTTP 200; две валидные заявки в исходном порядке;
одна ошибка суммы у записи №4; один повторяющийся ID (`DEMO-001`).

#### Пример

Синтетический пример: [examples/csv/validation_demo.csv](examples/csv/validation_demo.csv).

```bash
curl -sS \
  -F "file=@examples/csv/validation_demo.csv;type=text/csv" \
  -w '\nHTTP %{http_code}\n' \
  http://127.0.0.1:8000/imports/csv/validate
```

### Поля результата

| Поле | Значение |
|---|---|
| `valid_records` | Заявки, прошедшие проверку полей, в исходном порядке (включая повторяющиеся) |
| `issues` | Ошибки полей заявок: номер записи (`record_number`, заголовок — №1), имя поля, сообщение, код типа ошибки |
| `duplicate_request_ids` | Повторяющиеся `external_request_id` среди валидных заявок, отсортированные, без повторов |

### HTTP-статусы

| Статус | Значение |
|---|---|
| 200 | Файл проверен; ошибки отдельных заявок и дубли находятся в результате |
| 400 | Ошибка структуры, CSV-парсера или кодировки UTF-8 |
| 413 | Содержимое файла превышает 1 MiB |
| 422 | Отсутствует обязательный файл либо нарушен контракт входного запроса |

### Ограничения

- Принимается только CSV в кодировке UTF-8.
- Endpoint ничего не сохраняет в БД и не создаёт Job.
- Повторяющиеся заявки остаются в `valid_records`.
  В `duplicate_request_ids` перечислены только их идентификаторы.
- Размер проверяется после приёма multipart-загрузки и не защищает сервер
  от большого HTTP-запроса на уровне веб-сервера.

### CSV-импорт: только существующие заявки

Если CSV содержит одну валидную заявку с `external_request_id`,
который уже существует в PostgreSQL, импорт возвращает HTTP 200:

- `job` — `null`: новая задача обработки не создаётся;
- `imported_count` — `0`: новая заявка не сохраняется;
- `existing_request_ids` содержит идентификатор существующей заявки;
- `issues` и `duplicate_request_ids` — пустые списки.

Количество заявок и задач в БД не меняется.
Существующая заявка без связи с Job остаётся без этой связи.

Сценарий покрыт интеграционным тестом
`test_csv_import_only_existing_records_creates_nothing`.

### Полезная информация

Запуск uvicorn на 8000 порте с автоперезагрузкой.

```bash
uv run uvicorn operations_automation_hub.main:app \
  --reload \
  --host 127.0.0.1 \
  --port 8000 \
  --log-config logging.json
```
Команду нужно выполнять из корня проекта. Файл `logging.json` настраивает
текстовый вывод логов приложения и Uvicorn в stderr с порогом INFO.
После изменения конфигурации перезапустите сервер.

Для обычной остановки сервера нажми `Ctrl+C` в терминале, где он запущен.

Поиск процессов, слушающих 8000 порт.

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

Завершить процесс.
```text
kill PID
```

Аварийное завершение всех процессов, в командной строке которых встречается `uvicorn`.

Использовать только если обычная остановка не помогла.
Команда может затронуть серверы других проектов и не позволяет выполнить
штатную очистку ресурсов.

```bash
pkill -9 -f uvicorn
```

## Текущий статус

Этап 0: настройка Python-проекта, uv, pytest и Ruff.

Этап 1: минимальный FastAPI: эндпоинты GET и POST, первые тесты, Pydantic схемы, запуск Uvicorn

Этап 2: PostgreSQL и SQLAlchemy

Этап 3. Selery и Redis

### Применение решения к заявке

Реализован `RequestDecisionService`: сервис получает сохранённую заявку,
вычисляет бизнес-решение на основе её суммы и переданных результатов
проверок, затем обновляет статус и причину решения через репозиторий.

Сценарий для суммы `500000.01` покрыт интеграционным тестом:
при благоприятных результатах остальных проверок заявка получает
`MANUAL_REVIEW` с причиной `HIGH_AMOUNT`.


TO BE CONTINUED...
