from collections.abc import Iterator
from typing import Final

import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine
from testcontainers.community.postgres import PostgresContainer

from app.shared.settings import PostgresSettings

_EMPTY_DATABASE: Final[str] = "empty_database"


@pytest.fixture
def empty_database_settings(
    _postgres_container: PostgresContainer,
    postgres_settings: PostgresSettings,
) -> Iterator[PostgresSettings]:
    """
    ``PostgresSettings`` на пустую базу в том же контейнере, свою на каждый тест.

    На общей базе миграции уже накатаны, а схеме procrastinate там не место: её таблицы не входят в TRUNCATE
    между тестами и пережили бы тест, который их создал.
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
