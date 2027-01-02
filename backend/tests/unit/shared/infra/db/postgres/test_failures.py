import psycopg
import pytest
from psycopg import errors
from sqlalchemy.exc import DBAPIError

from app.shared.infra.db.postgres.failures import TRANSIENT_DATABASE_ERRORS, is_database_unavailable
from tests.builders import make_database_unavailable_error


@pytest.mark.parametrize(
    ("driver_error", "is_transient"),
    [
        pytest.param(psycopg.OperationalError("connection failed"), True, id="connection_failed"),
        pytest.param(errors.QueryCanceled("statement timeout"), True, id="statement_timeout"),
        pytest.param(errors.DeadlockDetected("deadlock detected"), True, id="deadlock"),
        pytest.param(errors.UniqueViolation("duplicate key"), False, id="constraint"),
        pytest.param(errors.UndefinedTable("no such table"), False, id="undefined_table"),
    ],
)
def test_transient_database_errors_hold_only_failures_that_pass(
    driver_error: psycopg.Error,
    is_transient: bool,
) -> None:
    """Обрыв, ``statement_timeout`` и deadlock пройдут сами; ошибка в данных или в запросе — нет."""
    error = DBAPIError.instance("SELECT 1", None, driver_error, psycopg.Error)

    assert isinstance(error, TRANSIENT_DATABASE_ERRORS) is is_transient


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
