from typing import Final

import psycopg
from sqlalchemy.exc import DBAPIError, OperationalError

TRANSIENT_DATABASE_ERRORS: Final[tuple[type[Exception], ...]] = (OperationalError,)


def is_database_unavailable(error: Exception) -> bool:
    """
    Отличает недоступность базы от ошибки запроса: соединение не установлено или оборвалось.

    Scenarios:
        - сбой обработки сообщения: недоступность базы пережидают, ошибку запроса повторяют ограниченное число раз

    Args:
        error: Сбой кода, который обращался к базе

    Returns:
        True, если до базы не достучались; False при ошибке запроса и любом другом сбое
    """
    if not isinstance(error, DBAPIError):
        return False

    # У ошибки запроса SQLSTATE есть всегда, а при неудачном подключении psycopg его не отдаёт.
    is_connection_failed = isinstance(error.orig, psycopg.OperationalError) and error.orig.sqlstate is None
    return error.connection_invalidated or is_connection_failed
