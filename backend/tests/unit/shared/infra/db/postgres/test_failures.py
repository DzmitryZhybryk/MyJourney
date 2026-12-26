import psycopg
import pytest
from psycopg import errors
from sqlalchemy.exc import DBAPIError

from app.shared.infra.db.postgres.failures import is_database_unavailable
from tests.builders import make_database_unavailable_error


@pytest.mark.parametrize(
    "error",
    [
        make_database_unavailable_error(),
        DBAPIError(
            statement="SELECT 1", params=None, orig=errors.AdminShutdown("terminating"), connection_invalidated=True
        ),
    ],
    ids=["connection_failed", "connection_lost"],
)
def test_is_database_unavailable_no_connection_returns_true(error: Exception) -> None:
    """Подключиться не вышло или соединение оборвалось посреди запроса — база недоступна."""
    assert is_database_unavailable(error)


@pytest.mark.parametrize(
    "error",
    [
        DBAPIError(statement="SELECT 1", params=None, orig=errors.UniqueViolation("duplicate key")),
        DBAPIError(statement="SELECT 1", params=None, orig=errors.QueryCanceled("statement timeout")),
        psycopg.OperationalError("connection failed"),
        ValueError("bug"),
    ],
    ids=["constraint", "query_canceled", "not_from_sqlalchemy", "own_code"],
)
def test_is_database_unavailable_other_failure_returns_false(error: Exception) -> None:
    """Ошибка запроса или своего кода сама не пройдёт: пережидать её без ограничения нельзя."""
    assert not is_database_unavailable(error)
