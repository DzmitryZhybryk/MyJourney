"""
Whitelist для vulture: имена, используемые неявно и не видимые статическому анализу.

Сюда добавляются ТОЛЬКО honest false positives -- имена, которые читает фреймворк,
протокол или сериализатор, но vulture их не видит. Реальный мёртвый код в whitelist
добавлять не нужно: смысл vulture в том, чтобы он его подсвечивал.

Любое упоминание имени здесь делает его "использованным" с точки зрения vulture.
Декораторы (FastAPI-роуты, Pydantic-валидаторы) уже покрыты ignore_decorators
в pyproject.toml -- сюда они не попадают.
"""


class _Whitelist:
    pass


_ = _Whitelist()

# uvicorn --factory: точка входа, ищется по имени из shell-команды.
_.create_app

# Pydantic Settings / BaseModel: атрибуты, читаемые библиотекой через метаклассы.
_.model_config
_.Config
_.json_schema_extra

# Pydantic-поля схем: используются при сериализации в JSON-ответах.
_.token_type
# Курсор страницы: заполняется конструктором, наружу уходит сериализацией ответа.
_.next_cursor
# Карта перемещений: годы шкалы заполняются конструктором, наружу уходят сериализацией ответа.
_.first_year
_.last_year
# Учётные записи по id: список заполняется конструктором, наружу уходит сериализацией ответа.
_.accounts
# Варианты учётной записи для админки: заполняются конструктором, наружу уходят сериализацией ответа.
_.roles
_.plans
_.role_transitions
# Пауза до повторной отправки кода: заполняется конструктором, наружу уходит сериализацией ответа.
_.resend_after_seconds
# MovePlacement: значение приходит из тела запроса, сервис ветвится по AFTER, BEFORE — ветка else.
_.BEFORE

# AsyncContextManager (BaseUnitOfWork.__aexit__):
# имена параметров -- часть протокола, фреймворк передаёт их позиционно.
_.exc_val
_.exc_tb

# Starlette BaseHTTPMiddleware: вызывается фреймворком по имени метода.
_.dispatch

# aiokafka ConsumerRebalanceListener: библиотека вызывает эти методы, когда Kafka перераспределяет партиции.
_.on_partitions_assigned
_.on_partitions_revoked

# request.state -- динамические атрибуты, ставятся в одном месте, читаются в другом
# (фильтр uvicorn-логгера).
_.exception_handled
_.exception_type

# Enum-варианты, выбираемые из значений .env / БД во время выполнения.
_.PRODUCTION
_.PREMIUM
_.ADMIN
# Форматы файлов: их выбирают по строке — репозиторий из конфига в БД, pydantic из тела запроса.
_.JPEG
_.PNG
_.WEBP
_.HEIC
_.HEIF
_.MP4
_.QUICKTIME

# SQLAlchemy DeclarativeBase: ``metadata`` базовой модели домена задаёт схему домена всем его моделям.
_.metadata

# Метадаты доменов для autogenerate: вызывает alembic ``migrations/env.py``, он вне путей vulture.
_.collect_domain_metadata

# Приватные атрибуты, читаемые внутри методов того же класса
# (vulture не всегда отслеживает self.* через цепочку вызовов).
_._model

# geo_dataset_loads, geo_places: загрузчик пишет колонки сырым SQL, поля моделей нужны только метадате.
_.loaded_at
_.kind
_.country_codes
_.notability

# TransportType: варианты выбираются из значений тела запроса/БД во время выполнения.
_.LAND
_.AIR
_.WATER

# DTO карты путешествий: поле читает pydantic через from_attributes при сборке ответа.
_.cities

# Payload access-токена: поля читает model_dump при выпуске и PyJWT при проверке срока, издателя и аудитории.
_.iss
_.aud
_.iat
_.exp

# ВРЕМЕННО, не false positive: порт хранилища media появился раньше потока загрузки, который его вызывает.
# Удалить вместе с появлением вызывающего.
_.sign_upload
