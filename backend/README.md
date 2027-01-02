# MyJourney — backend

FastAPI-сервис (Python 3.14, async, Domain-Driven Design) — бэкенд монорепозитория MyJourney.

Общая документация лежит в корне репозитория:

- [README проекта](../README.md)
- [Архитектура](../docs/architecture.md)

## Локальная разработка

Бэкенд — самодостаточный uv-проект; все команды ниже запускаются из этой директории (`backend/`):

```bash
uv sync                 # установить зависимости в backend/.venv
# API на хосте: настройки — из .env в корне репозитория, база — из дев-стека
POSTGRES_HOST=localhost POSTGRES_PORT=5439 uv run --env-file ../.env python -m app
make format             # ruff: автофиксы + формат
make lint               # ruff: lint
make typecheck          # ty: тайпчек
uv run pytest           # тесты (asyncio_mode=auto)
```

Дев-стек (API, процессы фоновых задач, событий и сообщений браузеру, postgres, kafka, centrifugo, логирование) поднимается из **корня** репозитория командой `make run`; фронт к нему — `make fe-dev` на хосте.
