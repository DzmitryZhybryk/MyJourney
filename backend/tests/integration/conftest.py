"""
Интеграционный харнесс: реальный Postgres в testcontainers.

**Схема** создаётся миграциями (``alembic upgrade head``), как в проде: вместе с таблицами приходят
расширения, схемы доменов и функции, которых в моделях нет. Отдельный процесс на старте сессии —
без event loop, чтобы не упираться в loop-scope ``pytest-asyncio`` (главная боль session-scoped
async-фикстур: psycopg3-async соединение привязано к loop'у, в котором создано).

**Изоляция** между тестами — очистка всех таблиц на входе в ``db_engine``:
чистый старт независимо от того, коммитил ли прошлый тест. Движок и сессии —
function-scoped: создаются и закрываются в одном function-loop'е, поэтому
async-соединения не «утекают» между event loop'ами.

**FK-цепочка**: ``refresh_tokens`` → ``auth_sessions`` → ``user_credentials.user_id``,
``challenges`` → ``user_credentials.user_id``. Перед вставкой challenge'а сидируй учётку через
``seed_user_credentials``, перед вставкой токена — ещё и сессию через ``seed_auth_session``.
"""

import datetime as dt
import os
import re
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Final
from uuid import UUID

import pytest
import sqlalchemy as sa
from procrastinate import JobContext
from pydantic import SecretStr
from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from testcontainers.community.postgres import PostgresContainer

from app.auth.domain.entities import AuthSessionEntity

# Импорт моделей регистрирует таблицы в метадатах их доменов (нужно для очистки таблиц).
from app.auth.infra import models as _auth_models  # noqa: F401
from app.auth.infra.repositories import AuthSessionRepository, UserCredentialsRepository
from app.backoffice.infra import models as _backoffice_models  # noqa: F401
from app.geo.infra import models as _geo_models  # noqa: F401
from app.journeys.infra import models as _journey_models  # noqa: F401
from app.media.infra import models as _media_models  # noqa: F401
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.db.postgres.metadata import collect_domain_metadata
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import PostgresSettings
from app.users.domain.entities import UserEntity  # noqa: F401 — гарантирует регистрацию users-модели
from app.users.infra import models as _users_models  # noqa: F401
from tests.builders import make_auth_session, make_job_context, make_user_credentials

_BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[2]
_OPS_DIR: Final[Path] = _BACKEND_DIR.parent / "ops"
_CONTENDER_LOCK_TIMEOUT: Final[str] = "200ms"
_DOMAIN_METADATA: Final[tuple[MetaData, ...]] = collect_domain_metadata()
_ALL_TABLES: Final[tuple[str, ...]] = tuple(
    table.fullname for metadata in _DOMAIN_METADATA for table in metadata.sorted_tables
)
# DELETE, а не TRUNCATE: тот пересоздаёт файлы каждой таблицы, даже пустой. Роль replica выключает
# внешние ключи на эту транзакцию, поэтому порядок таблиц не важен.
_CLEAR_TABLES: Final[str] = "; ".join(
    (
        "SET LOCAL session_replication_role = replica",
        *(f"DELETE FROM {table}" for table in _ALL_TABLES),  # noqa: S608 — имена таблиц из моделей
    )
)


def _container_settings(container: PostgresContainer) -> PostgresSettings:
    """``PostgresSettings`` на параметры контейнера."""
    return PostgresSettings(
        POSTGRES_USER=container.username,
        POSTGRES_PASSWORD=SecretStr(container.password),
        POSTGRES_DB=container.dbname,
        POSTGRES_HOST=container.get_container_host_ip(),
        POSTGRES_PORT=int(container.get_exposed_port(5432)),
    )


def _run_module(*, command: tuple[str, ...], settings: PostgresSettings) -> subprocess.CompletedProcess[str]:
    """
    Запускает модуль Python отдельным процессом на базу из ``settings``.

    Отдельный процесс, как при развёртывании: ``env.py`` миграций регистрирует плагин сравнения при
    импорте и второй раз в том же процессе не загружается.

    Args:
        command: Модуль и его аргументы, как после ``python -m``
        settings: База, на которую смотрит процесс

    Returns:
        Завершённый процесс с ``stdout``/``stderr``
    """
    return subprocess.run(  # noqa: S603 — интерпретатор этого же процесса, аргументы — константы теста
        [sys.executable, "-m", *command],
        cwd=_BACKEND_DIR,
        env=os.environ
        | {
            "POSTGRES_HOST": settings.POSTGRES_HOST,
            "POSTGRES_PORT": str(settings.POSTGRES_PORT),
            "POSTGRES_USER": settings.POSTGRES_USER,
            "POSTGRES_PASSWORD": settings.POSTGRES_PASSWORD.get_secret_value(),
            "POSTGRES_DB": settings.POSTGRES_DB,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def _read_stack_image(name: str) -> str:
    pattern = re.compile(rf"^\s+image: ({re.escape(name)}:\S+)$", flags=re.MULTILINE)
    images = {
        image
        for compose_path in _OPS_DIR.glob("docker-compose*.yaml")
        for image in pattern.findall(compose_path.read_text(encoding="utf-8"))
    }
    if len(images) != 1:
        pytest.fail(f"в compose-файлах нужна ровно одна версия образа {name}, найдено: {sorted(images)}")

    return images.pop()


@pytest.fixture(scope="session")
def ops_dir() -> Path:
    """Каталог ``ops/`` с конфигами, с которыми сервисы работают в стеке."""
    return _OPS_DIR


@pytest.fixture(scope="session")
def stack_image() -> Callable[[str], str]:
    """``stack_image("postgres")`` — образ с той же версией и digest, что в compose-файлах стека."""
    return _read_stack_image


@pytest.fixture(scope="session")
def _postgres_container(stack_image: Callable[[str], str]) -> Iterator[PostgresContainer]:
    """Поднимает PG-контейнер на всю сессию и накатывает на него миграции."""
    with PostgresContainer(stack_image("postgres"), driver="psycopg") as container:
        upgrade = _run_module(command=("alembic", "upgrade", "head"), settings=_container_settings(container))
        if upgrade.returncode != 0:
            pytest.fail(f"alembic upgrade head:\n{upgrade.stderr}")

        yield container


@pytest.fixture
def run_module() -> Callable[..., subprocess.CompletedProcess[str]]:
    """``run_module(command=..., settings=...)`` — модуль Python отдельным процессом на заданную базу."""
    return _run_module


@pytest.fixture
async def db_engine(_postgres_container: PostgresContainer) -> AsyncIterator[AsyncEngine]:
    """
    Async-движок на контейнерный DSN, чистый на каждый тест.

    Function-scoped: создаётся и закрывается в том же loop'е, что и тест. Очистка таблиц на
    входе гарантирует пустую схему независимо от того, коммитил ли прошлый тест.
    ``NullPool`` — каждая сессия берёт собственное соединение (нужно для тестов с
    двумя конкурентными сессиями и row-локами).
    """
    engine = create_async_engine(_postgres_container.get_connection_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(sa.text(_CLEAR_TABLES))

    yield engine
    await engine.dispose()


@pytest.fixture
def postgres_settings(_postgres_container: PostgresContainer) -> PostgresSettings:
    """``PostgresSettings`` на параметры контейнера — для тестов lifecycle (``SqlAlchemyComponent``)."""
    return _container_settings(_postgres_container)


@pytest.fixture
def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Фабрика сессий поверх контейнерного движка (``expire_on_commit=False`` — как в проде)."""
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
def component_registry(db_engine: AsyncEngine) -> ComponentRegistry:
    """``SessionMaker`` в реестре процесса смотрит в тестовый Postgres."""
    registry = ComponentRegistry()
    registry.set(key=SessionMaker, value=SessionMaker(db_engine, expire_on_commit=False))
    return registry


@pytest.fixture
def job_context(component_registry: ComponentRegistry) -> JobContext:
    return make_job_context(registry=component_registry)


@pytest.fixture
async def db_session(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    """Одна async-сессия для одно-сессионных тестов (insert→find, update, констрейнты)."""
    async with session_factory() as session:
        yield session


@pytest.fixture
async def contender_session(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    """
    Второй участник теста блокировки: занятую строку ждёт недолго и падает с ``OperationalError``.

    Блокировку он берёт тем же методом репозитория, что и первый. Свой ``FOR UPDATE NOWAIT`` в тесте
    конфликтует с любой чужой блокировкой, поэтому ослабленную до ``FOR KEY SHARE`` не заметил бы.
    """
    async with session_factory() as session:
        await session.execute(sa.text(f"SET LOCAL lock_timeout = '{_CONTENDER_LOCK_TIMEOUT}'"))
        yield session


@pytest.fixture
def seed_user_credentials(
    session_factory: async_sessionmaker[AsyncSession],
) -> Callable[..., Awaitable[None]]:
    """
    Коммитит учётку — FK-родителя для ``refresh_tokens`` / ``challenges``.

    Возвращает async-callable: ``await seed_user_credentials(user_id=..., email=...)``.
    Дефолты — из ``make_user_credentials``; тест переопределяет нужное (для двух
    учёток дай разные ``email``/``username`` — оба поля уникальны).
    """

    async def _seed(
        *,
        user_id: UUID | None = None,
        email: str = "user@example.com",
        username: str = "user",
    ) -> None:
        user_credentials_entity = make_user_credentials(user_id=user_id, email=email, username=username)
        async with session_factory() as session:
            repository = UserCredentialsRepository(session)
            await repository.insert_user_credentials(user_credentials_entity)
            await session.commit()

    return _seed


@pytest.fixture
def seed_auth_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> Callable[..., Awaitable[AuthSessionEntity]]:
    """
    Коммитит сессию — FK-родителя для ``refresh_tokens``; её учётка уже сидирована.

    Возвращает async-callable: ``await seed_auth_session(user_id=..., expires_at=...)`` отдаёт записанную
    сессию. Дефолты — из ``make_auth_session``.
    """

    async def _seed(
        *,
        user_id: UUID,
        expires_at: dt.datetime | None = None,
        revoked_at: dt.datetime | None = None,
    ) -> AuthSessionEntity:
        auth_session_entity = make_auth_session(user_id=user_id, expires_at=expires_at, revoked_at=revoked_at)
        async with session_factory() as session:
            await AuthSessionRepository(session).insert_auth_session(auth_session_entity)
            await session.commit()

        return auth_session_entity

    return _seed
