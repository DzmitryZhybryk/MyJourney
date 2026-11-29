from collections.abc import Iterator
from typing import Final

import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine
from testcontainers.community.postgres import PostgresContainer

from app.shared.settings import PostgresSettings

_EMPTY_DATABASE: Final[str] = "migrations_check"


@pytest.fixture
def empty_database_settings(
    _postgres_container: PostgresContainer,
    postgres_settings: PostgresSettings,
) -> Iterator[PostgresSettings]:
    """
    ``PostgresSettings`` на пустую базу в том же контейнере — для прогона миграций с нуля.

    Своя база, а не общая: та построена ``create_all`` из моделей, миграциям на ней не с чего начинать, а схема
    procrastinate, которую кладёт сюда тест, в общую базу попасть не должна.
    """
    admin_engine = create_engine(_postgres_container.get_connection_url(), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            connection.execute(sa.text(f"CREATE DATABASE {_EMPTY_DATABASE}"))

        yield postgres_settings.model_copy(update={"POSTGRES_DB": _EMPTY_DATABASE})

        with admin_engine.connect() as connection:
            connection.execute(sa.text(f"DROP DATABASE {_EMPTY_DATABASE} WITH (FORCE)"))
    finally:
        admin_engine.dispose()
