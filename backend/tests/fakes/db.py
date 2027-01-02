"""Фейк ``SessionMaker``: база, которая отвечает ошибкой."""

from collections.abc import Iterator
from typing import Any, NoReturn

from app.shared.infra.db.postgres.component import SessionMaker


class FakeFailingSessionMaker(SessionMaker):
    """Каждая сессия падает следующей ошибкой из списка."""

    def __init__(self, errors: Iterator[Exception]) -> None:
        self._errors = errors

    def __call__(self, **_local_kw: Any) -> NoReturn:
        raise next(self._errors)
