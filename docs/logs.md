# Логи

## Откуда берутся

Каждый контейнер пишет логи в stdout. Бэкенд (API, процессы фоновых задач, событий и сообщений браузеру, CLI-шаги)
пишет **одну JSON-строку на запись** — и свои строки, и строки библиотек (uvicorn, procrastinate, aiokafka).

```
контейнеры myjourney* ──stdout──▶ Alloy (ops/alloy-config.alloy) ──▶ Loki (ops/loki.yaml, 7 дней) ──▶ Grafana
```

- **Alloy** читает логи через Docker API, только у контейнеров с `myjourney` в имени, и помнит позицию чтения в
  томе `alloy_data`. Из JSON-строки он достаёт `level` и `logger` в метки, а `timestamp` — во время строки; у строки
  без `timestamp` (Centrifugo пишет `time`) время — момент чтения, разница — доли секунды.
- **Grafana** подключает Loki сама (`ops/grafana/provisioning/datasources/loki.yaml`), руками ничего настраивать не
  нужно. Дев: `http://localhost:${GRAFANA_PORT:-3000}`; прод — по SSH-туннелю (`docs/deployment.md`, раздел 8).
  Логин и пароль — `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` из `.env`.

## Метки (по ним Loki ищет быстро)

| Метка | Значение |
|---|---|
| `app` | всегда `myjourney` |
| `container` | имя контейнера: `myjourney_app`, `myjourney_tasks`, `myjourney_events`, `myjourney_browser_messages`, … |
| `stream` | `stdout` или `stderr` |
| `level` | бэкенд: `debug`, `info`, `warning`, `error`, `critical`; Centrifugo: `debug`, `info`, `warn`, `error`, `fatal` — только у JSON-строк |
| `logger` | имя логгера: `app.shared.logging.middleware`, `procrastinate.worker`, `uvicorn.error`, … |

## Поля строки

У строк бэкенда есть всегда: `event` (имя события), `level`, `logger`, `timestamp`.

Внутри HTTP-запроса API к любой строке добавляются:

- `trace_id` — номер запроса: по нему находятся все строки одного запроса;
- `span_id` — span, в котором написана строка. Пока отдельных этапов внутри запроса нет, у всех его строк он
  один;
- `user_id` — если запрос авторизован.

**Строка запроса** (`event="http.request"`, одна на каждый HTTP-запрос): `method`, `path`, `route` (шаблон пути,
например `/v1/journeys/{journey_id}/`), `status_code`, `process_time` (секунды), `client_ip`, `query_params`. Если
запрос закончился ошибкой — ещё `error_type`, `error_code` (код, ушедший клиенту), `error_message` и
`error_details` (детали ошибки; у сбоя хранилища — ключ, код и статус S3 или тип ошибки SDK); у ошибки уровня
`error` есть `exception` с трейсбеком. Текст ошибки валидации (422) не пишется: в нём сырой ввод клиента.

Уровень строки запроса: наш сбой (500, необработанное исключение) — `error` с трейсбеком; временный сбой внешнего
сервиса (503 `temporary`) и ошибка клиента (4xx) — `warning` без трейсбека; остальное — `info`.

**Имена событий** — `<домен или вертикаль>.<что случилось>`: `geo.city_ids_unknown`, `http_client.timeout`,
`component.startup_failed`, `api.started`. Строки библиотек сохраняют собственный текст в `event`, кроме
procrastinate: у него событие — `procrastinate.<действие>` (`start_job`, `job_success`, `job_error`,
`jobs_deferred`, …), а аргументы задач из строки убраны — среди них бывают секреты. Id задачи, имя и очередь
остаются в полях `job` и `jobs`, длительность выполненной задачи — в поле `duration`.

## Строки процесса событий

Контейнер `myjourney_events` отправляет события доменов в Kafka и читает их. Содержимого сообщений в строках нет: в
нём email. Сообщение находится по `topic`, `partition` и `offset`.

| `event` | Уровень | Что значит |
|---|---|---|
| `outbox.events_sent` | `info` | события домена `domain` ушли в Kafka, `count` штук |
| `outbox.events_send_failed` | `warning` | Kafka или база не ответила; повтор через `retry_in_seconds` |
| `outbox.sent_events_deleted` | `info` | раз в сутки и при старте: удалены события домена `domain`, отправленные больше недели назад, `count` штук |
| `kafka.message.read` | `info` | сообщение прочитано: обработано, отложено или пустое (`is_empty`) |
| `kafka.message.commit_rejected` | `warning` | сообщение обработано, но Kafka уже исключила процесс из группы и отметку не приняла: оно придёт ещё раз |
| `kafka.message.handle_failed` | `warning` | обработчик упал; повтор через `retry_in_seconds` |
| `kafka.message.parked` | `error` | сообщение отложено в `<группа>.dlq`, причина — в `exception` |
| `kafka.dead_letters.counted` | `info` / `warning` | сколько отложено; пишется при старте процесса и после возврата |
| `kafka.message.redriven` | `info` | отложенное сообщение обработано командой возврата |
| `event_worker.failed` | `error` | процесс остановился, Docker его перезапустит |

Пока Kafka лежит, библиотека aiokafka пишет ещё одну-две строки `error` в секунду. Не вернулась за пять минут —
процесс падает с `event_worker.failed`, и Docker перезапускает его, пока она не поднимется.

## Строки процесса сообщений браузеру

Контейнер `myjourney_browser_messages` отправляет сообщения вкладкам через Centrifugo. Содержимого сообщений в строках
нет.

| `event` | Уровень | Что значит |
|---|---|---|
| `outbox.browser_messages_sent` | `info` | Centrifugo принял сообщения домена `domain`, `count` штук |
| `outbox.browser_messages_send_failed` | `warning` | Centrifugo или база не ответили; повтор через `retry_in_seconds` |
| `outbox.browser_messages_expired` | `warning` | `count` сообщений удалены без отправки: пока они ждали, их срок вышел |
| `outbox.browser_message_rejected` | `error` | Centrifugo отверг сообщение для канала `channel` со статусом `status`; оно удалено |
| `browser_message_worker.failed` | `error` | процесс остановился, Docker его перезапустит |

Пока Centrifugo лежит, процесс обычно не падает: просроченные сигналы он удаляет сам и считает это удачным проходом. Пять
минут без единого удачного прохода (например, лежит база) — он падает с `browser_message_worker.failed`, и Docker
перезапускает его, пока всё не поднимется. Если он падает сразу, а в `exception` статус 401 — у него и у Centrifugo разные
`CENTRIFUGO_HTTP_API_KEY`.

## Строки Centrifugo

Контейнер `myjourney_centrifugo` пишет свой JSON: `level`, `time`, `message` (текст события) и поля контекста. Токены в
строки не попадают. `fatal` — Centrifugo не стартовал: битый ключ `JWT_PUBLIC_KEY` или конфиг.

Отказы в подключении Centrifugo пишет уровнем **`info`**, в запрос по `warn|error` они не попадают:

- `invalid connection token` — подпись, `iss` или `aud` токена не сошлись;
- `client command error` с `error: token expired` — токен протух;
- `request Origin is not authorized` — страница не из `client.allowed_origins` своего стека.

## Строки Kafka

Контейнер `myjourney_kafka` пишет обычный текст, а не JSON: метки `level` у его строк нет, уровень ищется в тексте.
Пишутся только `WARN` и выше (`KAFKA_LOG4J_ROOT_LOGLEVEL` в `ops/docker-compose.base.yaml`): на `INFO` один старт даёт
больше двух тысяч строк. Ещё при каждом старте есть полтора десятка строк от образа и JVM; `[error][cds]` среди них — не
сбой: JVM сообщает, что загрузит классы без ускорения.

## Частые запросы (LogQL, Grafana → Explore → Loki)

```logql
# Все строки одного запроса
{app="myjourney"} | json | trace_id="e051fadea4d9e0c466de59cca022cbfd"

# Ошибки бэкенда
{container="myjourney_app", level="error"}

# Запросы с ошибкой сервера и их тип
{container="myjourney_app"} | json | event="http.request" and status_code >= 500

# Временные сбои внешних сервисов (в «Ошибки бэкенда» не попадают — у них уровень warning)
{container="myjourney_app"} | json | error_code="temporary"

# Медленные запросы
{container="myjourney_app"} | json | event="http.request" and process_time > 1

# Запросы к одному эндпоинту
{container="myjourney_app"} | json | route="/v1/journeys/{journey_id}/"

# Всё, что делал пользователь
{app="myjourney"} | json | user_id="<uuid>"

# Фоновые задачи
{container="myjourney_tasks", logger="procrastinate.worker"}

# Упавшие фоновые задачи
{container="myjourney_tasks"} | json | event=~"procrastinate.job_error.*"

# Отложенные события: не обработаны, ждут возврата
{container="myjourney_events"} | json | event="kafka.message.parked"

# Почему список аккаунтов отстаёт: повторы отправки и обработки
{container="myjourney_events", level="warning"}

# Почему вкладки не обновляются сами: повторы, просроченные и отвергнутые сообщения
{container="myjourney_browser_messages", level=~"warning|error"}

# Сбои Centrifugo
{container="myjourney_centrifugo", level=~"warn|error|fatal"}

# Отказы в подключении к Centrifugo (уровень info — в запрос выше не попадают)
{container="myjourney_centrifugo"} |~ "invalid connection token|token expired|request Origin is not authorized"

# Сбои Kafka
{container="myjourney_kafka"} |~ " (WARN|ERROR|FATAL) "
```

## Без Grafana

В деве Loki открыт на порту 3100:

```bash
curl -G -s "http://localhost:3100/loki/api/v1/query_range" \
  --data-urlencode 'query={container="myjourney_app", level="error"}' \
  --data-urlencode "start=$(($(date +%s) - 3600))000000000" \
  --data-urlencode 'limit=50' | jq -r '.data.result[]?.values[]?[1]'
```

Последние строки одного контейнера без Loki: `docker logs --tail 50 myjourney_app`.
