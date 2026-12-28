"""Фейки ``SessionMaker``: база, которая отвечает ошибкой, и соединение, которое замолчало."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator, Iterator
from typing import NoReturn

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infra.db.postgres.component import SessionMaker


class FakeFailingSessionMaker(SessionMaker):
    """Каждая транзакция падает следующей ошибкой из списка."""

    def __init__(self, errors: Iterator[Exception]) -> None:
        self._errors = errors

    def begin(self) -> NoReturn:
        raise next(self._errors)


class FakeSilentSessionMaker(SessionMaker):
    """Первая транзакция не начинается никогда, вторая падает с ``error``."""

    def __init__(self, error: Exception) -> None:
        self._error = error
        self._begin_count = 0

    @contextlib.asynccontextmanager
    async def begin(self) -> AsyncGenerator[AsyncSession]:
        self._begin_count += 1
        if self._begin_count > 1:
            raise self._error

        await asyncio.Event().wait()
        yield AsyncSession()
