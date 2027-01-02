# Деплой MyJourney на VPS

Прод-выкатка через docker compose + Caddy (авто-HTTPS) + GitHub Actions (CI/CD).
Все команды на сервере — из корня склонированного репозитория (compose-файлы живут в `ops/`,
запускаются через `make prod-*`).

## Архитектура прода

```
Интернет ──443/80──▶ Caddy (TLS, reverse-proxy) ─┬─ /v1/*  ▶ app:8000  (FastAPI)
                                                  ├─ /connection/websocket ▶ centrifugo:8000 (WebSocket)
                                                  └─ /*     ▶ frontend:8080 (nginx + SPA)
                     app + myjourney_tasks ▶ myjourney_pg (Postgres, НЕ виден снаружи)
                     myjourney_events ▶ myjourney_pg + kafka:9092 (брокер событий, НЕ виден снаружи)
                     myjourney_browser_messages ▶ myjourney_pg + centrifugo:8000 (HTTP API)
                     myjourney_pg_backup ▶ pg_dump по расписанию
                     loki/alloy/grafana — логирование (наружу не публикуется)
```

- **Наружу открыт только Caddy** (80/443). Postgres/Kafka/Grafana/Loki/app/frontend/Centrifugo — без проброса портов,
  доступны лишь внутри docker-сети `myjourney-network`. У Centrifugo снаружи достижима только точка подключения
  `/connection/websocket`: HTTP API (публикация по ключу `CENTRIFUGO_HTTP_API_KEY`) и `/health` Caddy не проксирует.
- **Centrifugo** (`ops/centrifugo/config.json`) держит постоянные соединения браузеров. Подключение проверяет сам,
  по access-токену и открытому ключу `JWT_PUBLIC_KEY`, без запроса к бэкенду.
- **Kafka** работает одним узлом, данные — в томе `kafka_data`. Вход по паролю: пользователь `myjourney`, пароль —
  `KAFKA_PASSWORD` из `.env` (`SASL_PLAINTEXT`, механизм `PLAIN`). Пароль и сообщения идут без шифрования, поэтому
  порт 9092 нельзя публиковать через `ports:`. Клиент без пароля получает не отказ, а таймаут. Топики создаёт
  `myjourney_events` на старте; сам брокер их не создаёт, запись в несуществующий топик заканчивается ошибкой. В
  деве есть адрес для программ на хосте (`localhost:9094`, пароль тот же) и UI (`http://localhost:8070`, без пароля),
  в проде их нет.
- **`myjourney_events`** отправляет события доменов в Kafka и читает их; больше к Kafka не подключается никто. Лежит
  он или Kafka — сайт работает, отстаёт только список аккаунтов в админке, и после запуска он догоняет сам. Что делать
  с событиями, которые не обработались, — раздел 10.
- **`myjourney_browser_messages`** отправляет сообщения открытым вкладкам через HTTP API Centrifugo. Лежит он или
  Centrifugo — сайт работает, но открытая вкладка узнаёт о смене роли не сразу. Kafka ему не нужна.
- У трёх фоновых процессов (`myjourney_tasks`, `myjourney_events`, `myjourney_browser_messages`) есть healthcheck, его
  статус виден в `docker ps`. Что он значит и что делать с `unhealthy` — раздел 9.
- Образы `myjourney-backend`/`myjourney-frontend` собирает CI и пушит в **GHCR**; сервер их только `pull`-ит.
- Миграции БД прогоняет one-shot `myjourney_migrate` (`backend/bootstrap.sh`: `alembic upgrade head` + схема procrastinate + начальные конфиги media, auth и users) до старта app, tasks, events и browser_messages.
- Газеттир загружает one-shot `myjourney_geo_load` (`python -m app.geo.scripts.load_datasets`) после миграций и до старта app: скачивает датасеты из `manifest.toml` (GitHub Release), проверяет sha256 и пропускает уже загруженные версии.

## Предпосылки

- **VPS** (рекомендуется тариф от 8 GB RAM: postgres + kafka + app + tasks + events + browser_messages + frontend +
  loki + alloy + grafana + caddy + centrifugo; потолки памяти Kafka (1 GiB) и Centrifugo (256 MiB) — `mem_limit` в
  `ops/docker-compose.base.yaml`).
- **Домен** с возможностью править DNS.
- Аккаунт **Resend** для отправки email (верификация домена-отправителя).

---

## 1. Подготовка сервера

### 1.1. Docker

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"   # разлогиниться/залогиниться для применения группы
```

### 1.2. Глобальный лимит логов Docker (предохранитель от переполнения диска)

Дублирует per-service лимиты из compose на уровне демона — на случай контейнеров без явного `logging`.
Создай `/etc/docker/daemon.json`:

```json
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" }
}
```

```bash
sudo systemctl restart docker
```

### 1.3. Firewall (ufw)

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp     # SSH (укажи свой порт, если не 22)
sudo ufw allow 80/tcp     # HTTP (ACME + редирект на HTTPS)
sudo ufw allow 443/tcp    # HTTPS
sudo ufw allow 443/udp    # HTTP/3
sudo ufw enable
```

> ⚠️ Docker управляет iptables в обход ufw: если пробросить порт через `ports:`, он станет доступен
> извне **мимо** ufw. Поэтому в `ops/docker-compose.prod.yaml` внутренние сервисы намеренно без
> `ports:` — наружу торчит только Caddy. Не добавляй `ports:` postgres/kafka/grafana на проде.

### 1.4. Docker-сеть

```bash
docker network create myjourney-network
```

### 1.5. Клонирование репозитория и секреты

```bash
git clone -b main git@github.com:DzmitryZhybryk/MyJourney.git /opt/myjourney
cd /opt/myjourney
cp .env.example .env
```

`-b main` обязателен: ветка репозитория по умолчанию — `dev`, а автодеплой делает `git pull` той ветки, на
которой стоит сервер. Клон с `dev` выкатывал бы ops-файлы из `dev` к образам из `main`.

Заполни `.env` **новыми** прод-секретами (не переиспользуй dev-значения):

```bash
# сгенерировать секреты
make jwt-keys >> .env     # -> JWT_PRIVATE_KEY, JWT_PUBLIC_KEY (пара ES256, сразу в .env)
openssl rand -base64 32 | tr '+/' '-_'   # -> CHALLENGE_CODE_ENCRYPTION_KEY
openssl rand -base64 32   # -> POSTGRES_PASSWORD, GRAFANA_ADMIN_PASSWORD
openssl rand -hex 32      # -> CENTRIFUGO_HTTP_API_KEY, KAFKA_PASSWORD (каждому свой)
```

Обязательно проставь: `ENVIRONMENT=production`, `RELOAD=` (пусто), `POSTGRES_ECHO=false`,
`DOMAIN=<твой домен>`, `ACME_EMAIL=<email>`, `RESEND_*`.

### 1.6. Доступ к приватным образам GHCR

По умолчанию GHCR-пакеты приватные. На сервере нужно залогиниться, чтобы `pull` работал:

```bash
# PAT с правом read:packages (github.com → Settings → Developer settings → Tokens)
echo "$GHCR_PAT" | docker login ghcr.io -u <github-username> --password-stdin
```

Альтернатива — сделать пакеты `myjourney-backend`/`myjourney-frontend` публичными в настройках GHCR
(тогда `docker login` на сервере не нужен).

---

## 2. DNS и TLS

Пропиши **A-запись** домена на IP VPS **до первого старта Caddy** — Caddy берёт сертификат
Let's Encrypt по ACME HTTP-01, для чего домен уже должен резолвиться на сервер, а порты 80/443 быть
доступны из интернета.

```
A   @   <IP VPS>
```

Проверка: `dig +short <домен>` должен вернуть IP сервера.

> Для отладки прод-стека без реального домена задай в `.env` `DOMAIN=localhost` — Caddy выдаст
> самоподписанный внутренний сертификат.

---

## 3. Resend (email)

Отправка писем (верификация email) требует верифицированного домена-отправителя:

1. В Resend добавь домен и пропиши выданные **SPF/DKIM** DNS-записи.
2. В `.env`: `RESEND_FROM_EMAIL=no-reply@<твой-домен>`, `RESEND_API_KEY=<ключ>`.

---

## 4. GitHub Secrets (для автодеплоя)

`Settings → Secrets and variables → Actions` в репозитории:

| Secret | Значение |
|---|---|
| `SSH_HOST` | IP/хост VPS |
| `SSH_USER` | пользователь SSH на сервере |
| `SSH_KEY` | приватный SSH-ключ для деплоя (пару сгенерируй `ssh-keygen`, публичный — в `~/.ssh/authorized_keys` на сервере) |
| `SSH_PORT` | порт SSH (например `22`) |
| `DEPLOY_PATH` | путь к репо на сервере (например `/opt/myjourney`) |

`GITHUB_TOKEN` для пуша образов в GHCR выдаётся автоматически (`packages: write` в workflow).

### CI-гейты и запрет мержа при красных тестах

Тесты гоняют два воркфлоу по стратегии git-flow (feature → dev → main): `ci.yml` — быстрый гейт,
`prod.yml` — тяжёлый гейт + сборка образов + деплой. На PR → `dev` `prod.yml` не запускается вовсе,
поэтому там нет skipped-чеков:

| Событие | Workflow | Job'ы | Что проверяется |
|---|---|---|---|
| PR → `dev` | `ci.yml` | `Backend gate`, `Frontend gate` | быстрые: lint, typecheck, arch, unit, api, component |
| PR → `main` | `ci.yml` + `prod.yml` | + `Backend integration`, `E2E (Playwright)` | + integration (testcontainers) + e2e |
| push → `main` | `ci.yml` + `prod.yml` | всё + `Build & push` + `Deploy` | полный гейт → сборка образов → деплой |

Чтобы **красные тесты блокировали мерж**, включи branch protection (нужны admin-права на репо):
`GitHub → Settings → Branches → Add branch ruleset` для `dev` и `main`:

- ✅ **Require a pull request before merging** (запрет прямого push);
- ✅ **Require status checks to pass** → добавь для `dev`: `Backend gate`, `Frontend gate`;
  для `main` — ещё `Backend integration`, `E2E (Playwright)`;
- ✅ **Require branches to be up to date before merging** (перегон гейта после rebase).

> Без этой настройки CI лишь *показывает* статус, но не мешает мержить красное — branch protection
> на `dev`/`main` обязателен. На push в `main` деплой жёстко связан с тяжёлыми тестами внутри
> `prod.yml`: `build-push` объявлен через `needs: [backend-integration, e2e]`, а `deploy` — через
> `needs: build-push`, поэтому **красные integration/e2e блокируют сборку образов и деплой**. Быстрый
> гейт (`Backend`/`Frontend gate`) живёт в `ci.yml` и гейтит деплой не через `needs`, а через
> Required status checks (branch protection не даёт смержить красный PR в `main`).

---

## 5. Первый деплой

```bash
cd /opt/myjourney
make prod-pull    # стянуть образы из GHCR
make prod-up      # поднять стек (миграции прогонятся автоматически до app)
```

Проверка:

```bash
make prod-config                              # раскрытый прод-конфиг
docker compose --project-directory . -f ops/docker-compose.base.yaml -f ops/docker-compose.prod.yaml ps
curl -I https://<домен>/                      # должен ответить 200/301 через Caddy
```

Первый админ: зарегистрируйтесь через сайт, затем на сервере

```bash
make prod-set-admin-role email=<email>
```

Скрипт работает только пока админа нет; дальше роли меняются из админки. Новая роль попадёт в токен при
следующем входе или обновлении сессии (откройте сайт в новой вкладке).

Дальнейшие деплои идут **автоматически**: push/merge в `main` → `prod.yml` прогоняет тяжёлый гейт →
при зелёных тестах job'ы `build-push` (образы в GHCR) и `deploy` (SSH: `git pull && make prod-pull &&
make prod-up`) выкатывают прод. Красные тесты → деплой не запускается.

Ручной деплой (без CI): `make prod-pull && make prod-up` на сервере.

`make prod-up` ждёт, пока `app` и три фоновых процесса станут `healthy`, но не дольше трёх минут. Если хотя бы один не
ожил, команда завершается ошибкой и job `deploy` краснеет. Назад при этом ничего не откатывается: новые контейнеры
остаются запущенными. Причину ищи в логах контейнера, который назвала команда; откат — раздел 9.

### Релиз с новыми переменными окружения

Автодеплой обновляет код и образы, но не `.env` на сервере. Если релиз требует переменную, которой в
серверном `.env` нет, `myjourney_migrate` падает на чтении настроек, а `app` и фоновые процессы не стартуют —
они ждут его успешного завершения. Подтверждения перед деплоем нет: он начинается сам после зелёных тестов.
Поэтому новые переменные дописываются на сервер **до** мержа релизного PR `dev → main`.

1. Какие переменные стали обязательными, называет CHANGELOG релиза («новая обязательная переменная», «без
   них не стартуют»); как сгенерировать значение — `.env.example`.
2. Сервер стоит на `main` (см. 1.5): `git -C /opt/myjourney branch --show-current`.
3. Секреты генерируются на сервере, а не копируются из dev; команды — в `.env.example`.
4. После мержа — проверка, как после первого деплоя (`ps`, `curl`). Деплой упал на `myjourney_migrate` —
   `docker compose ... logs myjourney_migrate` назовёт недостающую переменную; допиши её и запусти
   `make prod-up`.

Переменные, которые настройки больше не читают (например, `JWT_SECRET_KEY`), игнорируются: их можно
удалить из `.env` в любой момент.

---

## 6. Миграции

- Прогоняются автоматически one-shot сервисом `myjourney_migrate` — `app` и фоновые процессы
  стартуют только после его успешного завершения (`service_completed_successfully`). Он запускает
  `backend/bootstrap.sh`, а тот по порядку выполняет шаги: `alembic upgrade head` (таблицы приложения),
  `python -m app.shared.infra.procrastinate` (таблицы очереди задач), `python -m app.media.scripts.seed_config`
  (начальные правила загрузки файлов), `python -m app.auth.scripts.seed_config` (начальные правила кода
  подтверждения и сессий, срок хранения отправленных событий `auth`) и `python -m app.users.scripts.seed_config`
  (срок хранения отправленных событий `users`); начальные значения — константа
  `DEFAULT_SNAPSHOT` в каждом скрипте. Первый упавший шаг останавливает остальные. Новый шаг
  (например, начальный конфиг другого домена) — строка `step` в скрипте, compose не меняется. Без схемы
  очереди не работает ни `myjourney_tasks`, ни регистрация в app: она кладёт письмо в очередь. Без конфига auth не
  работают вход, регистрация, обновление сессии, отправка и ввод кода, админский экран «Коды, сессии и
  события» и ночные чистки истёкших сессий, истёкших кодов и отправленных событий. Без конфига users не работают
  только админский экран «События профилей» и ночная чистка отправленных событий `users`.
- Начальный конфиг домена записывается, только если в его таблице (`media.media_config`, `auth.auth_config`,
  `users.users_config`) ещё нет ни одной версии: правки администратора деплой не перезаписывает. Изменённые
  начальные значения на уже развёрнутую базу не влияют — меняйте значения в админке.
- Схема procrastinate применяется, только если её ещё нет в базе: версию команда не сверяет. При обновлении
  procrastinate проверь `procrastinate/sql/migrations/` в установленном пакете — файлы новее прежней версии
  нужно применить к базе вручную до деплоя новой версии.
- Если миграция упала — app не поднимется (это защита: не запускаем код на несовместимой схеме).
  Смотри логи: `docker compose ... logs myjourney_migrate`. Упавший шаг назван в строке
  `"event":"bootstrap.step_failed"`, причина — в traceback над ней. В Grafana логов этого контейнера нет:
  он завершается раньше, чем Alloy его замечает, поэтому только `docker logs` на сервере.
- **Перед деплоем с рискованной миграцией сделай бэкап** (см. ниже).
- После миграций one-shot `myjourney_geo_load` загружает газеттир; app тоже ждёт его успешного
  завершения. Повторный деплой без смены `manifest.toml` ничего не скачивает. Новая версия датасета =
  новый ассет в GitHub Release + новые version/url/sha256 в `backend/app/geo/infra/datasets/manifest.toml`.
  Упал — смотри `docker compose ... logs myjourney_geo_load` (нет сети до GitHub, не сошёлся sha256, битый файл).

---

## 7. Бэкапы и восстановление

Сервис `myjourney_pg_backup` (`prodrigestivill/postgres-backup-local`) делает `pg_dump` по расписанию
(`@daily`) с ротацией (7 дней / 4 недели / 6 месяцев) в volume `myjourney_pg_backups`.

```bash
# посмотреть дампы
docker run --rm -v myjourney_pg_backups:/backups alpine ls -lah /backups/daily

# ручной бэкап прямо сейчас
docker exec myjourney_pg_backup /backup.sh
```

**Восстановление** из дампа. Нынешняя база при этом удаляется, поэтому сначала сделай ручной бэкап, а нужный дамп
(`/backups/{daily,weekly,monthly}`) скопируй в `backup.sql.gz`.

Если какое-то событие с даты дампа переименовали или убрали из кода, после загрузки дампа и до команд `UPDATE` ниже удали
его строки: `DELETE FROM <домен>.outbox_events WHERE event_name = '…'`. Топика для него больше нет, и на первой такой
строке отправка всех событий домена встанет. Исключить их из `UPDATE` мало: в дампе могут быть и ещё не отправленные.

```bash
make prod-down

# Kafka помнит события, которых после отката в базе нет: топики собираются заново
docker volume rm myjourney_kafka_data

docker compose --project-directory . -f ops/docker-compose.base.yaml -f ops/docker-compose.prod.yaml \
  up -d --wait myjourney_pg

# дамп создаёт таблицы сам и поверх существующих не ложится: база нужна пустая
docker exec myjourney_pg sh -c \
  'dropdb -U "$POSTGRES_USER" --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker exec -i myjourney_pg sh -c \
  'gunzip | psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < backup.sql.gz

# события, которые дамп считает отправленными, уйдут в новые топики ещё раз; повтор безвреден
docker exec myjourney_pg sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "UPDATE auth.outbox_events SET sent_at = NULL; UPDATE users.outbox_events SET sent_at = NULL"'

make prod-up
```

В новых топиках будут только события, строки которых ещё лежат в `outbox_events`: за срок хранения из админки, у `auth` и
`users` он свой (по умолчанию 7 дней). Списку аккаунтов этого достаточно, он сам лежит в дампе; новый подписчик, который
читает топик с начала, остальных аккаунтов и профилей в нём не найдёт.

> ⚠️ Дампы лежат на диске сервера — это защита от логической порчи, **не от гибели диска**.
> Для durability: (1) тарифные снапшоты сервера (evps «Backups: Included»), (2) периодически
> копируй `myjourney_pg_backups` во внешнее хранилище (S3/rclone) отдельным cron.
> `pg_data` и `myjourney_pg_backups` НЕ удаляй командой `down -v` — потеряешь данные.

---

## 8. Логи и мониторинг

- **Loki** хранит логи 7 дней (`ops/loki.yaml`, `retention_period: 168h`).
- **Alloy** собирает логи контейнеров `myjourney*` через Docker API (`ops/alloy-config.alloy`) и помнит позицию
  чтения в томе `alloy_data`. Первый запуск один раз перечитывает историю контейнеров — дубли в Loki за это
  окно ожидаемы. Устаревший контейнер `myjourney_promtail` удаляет `make prod-up` (`--remove-orphans`).
- Docker json-file логи ограничены `10m × 3` на контейнер (compose + `daemon.json`).
- **Grafana** наружу не публикуется; источник данных Loki подключается сам
  (`ops/grafana/provisioning/datasources/`). Доступ админа — по SSH-туннелю:

  ```bash
  ssh -L 3000:localhost:3000 <user>@<VPS>
  # затем http://localhost:3000 (логин/пароль из GRAFANA_ADMIN_*)
  ```

---

## 9. Troubleshooting и откат

- **Caddy не берёт сертификат** — проверь, что DNS указывает на сервер (`dig +short <домен>`) и
  порты 80/443 открыты (ufw + провайдер). Логи: `docker compose ... logs caddy`.
- **app unhealthy** — `docker compose ... logs app`; проверь секреты в `.env`.
- **Фоновый процесс unhealthy** — смотри его логи.
  - `myjourney_events` и `myjourney_browser_messages`: больше двух минут не было удачной отправки хотя бы у одного
    домена. Обычно лежит Kafka, Centrifugo или база; домен и причина — в строках `outbox.*_send_failed`. Через пять
    минут неудач процесс завершается сам, и Docker его перезапускает. Строки в outbox при этом не теряются. Чтение
    событий healthcheck не проверяет, о нём — раздел 10.
  - `myjourney_tasks`: процесс завис. Упавшие задачи на статус не влияют.
  - Сам по себе `unhealthy` Docker не перезапускает и никого не уведомляет, а у остановленного контейнера healthcheck
    не выполняется.
- **Откат на предыдущую версию** — образы тегируются commit-SHA. На сервере:

  ```bash
  IMAGE_TAG=<предыдущий-sha> make prod-pull
  IMAGE_TAG=<предыдущий-sha> make prod-up
  ```

- **Автодеплой упал на `git pull --ff-only`** — на сервере правили tracked-файл руками (например,
  `ops/Caddyfile`). Перед мержем в `main`: `git restore <файл>` на сервере. Сменился только конфиг
  Caddy — `make prod-up` контейнер не пересоздаст, нужен `docker compose ... restart caddy`.
- **Правка `ops/centrifugo/config.json`** доходит только после рестарта контейнера: `docker compose ... restart
  centrifugo` (в деве — `make restart`). Перед рестартом проверь конфиг одноразовым контейнером:
  `docker compose ... run --rm --no-deps centrifugo centrifugo checkconfig --strict`. Не `exec`: после `git pull`
  работающий контейнер видит прежнюю версию файла до рестарта. Без `--strict` опечатка в ключе молча игнорируется.
- **Полная остановка** (данные сохраняются): `make prod-down`.

---

## 10. События, которые не обработались

Событие, которое группа подписчиков не смогла обработать, ждёт в топике `<группа>.dlq` бессрочно и остальным не мешает.
Группа сейчас одна — `backoffice` (список аккаунтов). Как узнать об отложенных: в логе `myjourney_events` строка
`kafka.message.parked` с причиной, а при каждом старте процесса — `kafka.dead_letters.counted` с их числом.

**Вернуть в обработку**, когда причина устранена:

```bash
make prod-events-redrive group=backoffice    # в деве — make events-redrive group=backoffice
```

Обработанное из топика удаляется, а то, что снова не вышло, откладывается с новой причиной. База недоступна —
команда останавливается, необработанное остаётся на месте; запусти её ещё раз.

**Удалить мусор**, который не разберётся никогда (например, битые байты). Удаляется **всё** отложенное, поэтому сперва
верни в обработку то, что ещё нужно, и просмотри остаток.

```bash
docker exec -it myjourney_kafka bash

# внутри контейнера: своя память для утилит, иначе они займут столько же, сколько сам брокер
export KAFKA_HEAP_OPTS=-Xmx128m
cd /opt/kafka/bin
printf 'security.protocol=SASL_PLAINTEXT\nsasl.mechanism=PLAIN\nsasl.jaas.config=%s\n' \
  "$KAFKA_LISTENER_NAME_INTERNAL_PLAIN_SASL_JAAS_CONFIG" > /tmp/client.properties

# посмотреть; TimeoutException в конце — сообщения кончились
./kafka-console-consumer.sh --bootstrap-server localhost:9092 --command-config /tmp/client.properties \
  --topic backoffice.dlq --partition 0 --offset earliest --timeout-ms 5000 --formatter-property print.headers=true

# удалить всё: offset -1 — до конца топика
echo '{"version":1,"partitions":[{"topic":"backoffice.dlq","partition":0,"offset":-1}]}' > /tmp/offsets.json
./kafka-delete-records.sh --bootstrap-server localhost:9092 --command-config /tmp/client.properties \
  --offset-json-file /tmp/offsets.json

rm /tmp/client.properties /tmp/offsets.json    # в первом файле — пароль
```
