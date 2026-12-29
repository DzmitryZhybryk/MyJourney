"""Фейки ``SessionMaker``: база, которая отвечает ошибкой, и соединение, которое замолчало."""

import asyncio
from collections.abc import Iterator
from typing import Any, NoReturn, Self

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infra.db.postgres.component import SessionMaker


class _SilentSession(AsyncSession):
    async def __aenter__(self) -> Self:
        await asyncio.Event().wait()
        return self


class FakeFailingSessionMaker(SessionMaker):
    """Каждая сессия падает следующей ошибкой из списка."""

    def __init__(self, errors: Iterator[Exception]) -> None:
        self._errors = errors

    def __call__(self, **_local_kw: Any) -> NoReturn:
        raise next(self._errors)


class FakeSilentSessionMaker(SessionMaker):
    """Первая сессия не открывается никогда, вторая падает с ``error``."""

    def __init__(self, error: Exception) -> None:
        self._error = error
        self._session_count = 0

    def __call__(self, **_local_kw: Any) -> AsyncSession:
        self._session_count += 1
        if self._session_count > 1:
            raise self._error

        return _SilentSession()
