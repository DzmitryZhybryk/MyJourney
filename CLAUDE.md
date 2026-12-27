# CLAUDE.md

Guidance для Claude Code (claude.ai/code) при работе с этим репозиторием. Здесь — только то, что
нужно в каждой сессии. Конвенции по областям лежат в `.claude/rules/` и подгружаются сами, когда
Claude читает или правит подходящие файлы (frontmatter `paths:`); процедуры — в `.claude/skills/`.

## Project Overview

MyJourney — FastAPI-сервис (Python 3.14+, async), Domain-Driven Design. Менеджер пакетов — **uv**.
БД — PostgreSQL через SQLAlchemy async (типизированный ORM: `DeclarativeBase` + `Mapped`/`mapped_column`).
Работает в Docker со стеком логов Loki/Alloy/Grafana. Фронтенд — Vite/React SPA.
**Прода и прод-базы нет**: не спрашивать, не считать риском.

### Архитектурная политика (осознанные решения владельца)

- **Монолит сейчас, готовность к распилу потом.** Любой домен должен извлекаться в отдельный сервис без редизайна. Cross-domain связи делаются явными и узкими (`InternalUsersClient` мимикрирует под будущую HTTP-границу). Связность оценивать против этой цели.
- **Overengineering допустим.** Пет-проект без дедлайна: нужен архитектурно чистый код, переживающий распил, а не прагматичные сокращения. Не предлагать «тебе это пока не нужно» — только если абстракция активно вредит (запутывает вместо прояснения).

## Repository layout

Монорепо из самодостаточных частей:

- **`backend/`** — FastAPI-сервис: `app`, `migrations`, `tests`, `devtools` (только dev и тесты), `pyproject.toml`, `uv.lock`, `Dockerfile`, `Makefile`. Backend-команды (`uv`, `make`, `pytest`) запускаются **из `backend/`**, venv — `backend/.venv`. Домены — каталоги в `backend/app/` (слои `domain/` `application/` `infra/` `presentation/`, у домена — только нужные ему), сборка — `app/composition/`, общая инфраструктура — `backend/app/shared/`.
- **`frontend/`** — Vite/React SPA.
- **`ops/`** — оркестрация и инфра-конфиги: compose-файлы (общий `base` плюс override dev, prod, e2e), `Caddyfile`, конфиги логирования и Centrifugo. Compose запускается через `make`-таргеты (`--project-directory .`), поэтому пути внутри относятся к **корню** репо, а не к `ops/`.
- **Корень** — `.env` / `.env.example`, `Makefile`-оркестратор, `CHANGELOG.md`, `docs/`.

## Commands

Из корня репозитория:

```bash
docker network create myjourney-network   # один раз, перед первым up
make run                                  # dev-стек: сборка + миграции и газеттир one-shot'ами + app, worker, events (Kafka), logging
make fe-dev                               # Vite на хосте; стек = run + fe-dev фоном
make migrate-upgrade | migrate-create msg="…" | geo-load   # дев-база; подробности — skill dev-database
make be-<target>                          # любой backend-таргет (make be-lint, be-format)
make fe-<target>                          # любой frontend-таргет (make fe-lint, fe-check)
make check                                # полный гейт (lint + typecheck + тесты + arch/audit + бюджет и дрейф правил Claude); ПРАВИТ backend-файлы (ruff --fix --unsafe-fixes)
make test                                 # быстрые тесты обеих сторон, без Docker
make test-infra                           # тяжёлые: backend integration + frontend e2e (нужен Docker-демон)
make test-e2e                             # frontend e2e на одноразовом стеке; дев-база не трогается
make test-e2e-dev                         # e2e по поднятому дев-стеку — быстро, но ПИШЕТ В ДЕВ-БАЗУ
```

Backend — из `backend/`:

```bash
uv sync                          # зависимости и сам проект (editable) в backend/.venv
POSTGRES_HOST=localhost POSTGRES_PORT=5439 uv run --env-file ../.env python -m app   # приложение на хосте, база — из дев-стека
make format | lint | typecheck   # ruff fix+format, ruff lint, ty
make test                        # unit + api, без Docker
make coverage                    # то же + покрытие
make test-integration            # нужен Docker (testcontainers)
uv run pytest tests/path/test_file.py          # один файл
uv run pytest -k "test_name"                   # один тест по имени
```

Frontend — из `frontend/`: `make lint | typecheck | test | coverage | check | budget | mantine-styles`.
Полный список таргетов — `make help` в соответствующем каталоге.

## UI

Проектирование нового экрана или компонента и любая переделка внешнего вида фронта — сначала skill
**`frontend-design:frontend-design`**, сразу, до разметки и без напоминания.

## Агенты и бэклог

- `architecture-reviewer` (глобальный, read-only) судит проект по политике из раздела «Архитектурная политика».
- Планы, задачи, идеи, заметки и технологии на будущее — `.plan/` в корне (сам себя исключает из git),
  файл на пункт; раскладка и формат — skill `backlog`.
