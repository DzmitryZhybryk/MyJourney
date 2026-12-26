from collections.abc import AsyncIterator

import pytest
from procrastinate import PsycopgConnector
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.shared.infra.procrastinate.component import ProcrastinateApp
from app.shared.settings import PostgresSettings


@pytest.fixture
async def procrastinate_app(empty_database_settings: PostgresSettings) -> AsyncIterator[ProcrastinateApp]:
    """Открытый ``ProcrastinateApp`` на пустой базе: схему очереди ставит сам тест."""
    app = ProcrastinateApp(connector=PsycopgConnector(conninfo=empty_database_settings.postgres_libpq_dsn))
    async with app.open_async():
        yield app


@pytest.fixture
async def queue_session_factory(
    empty_database_settings: PostgresSettings,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Фабрика сессий на ту же базу, что у ``procrastinate_app``."""
    engine = create_async_engine(empty_database_settings.postgres_dsn)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()
