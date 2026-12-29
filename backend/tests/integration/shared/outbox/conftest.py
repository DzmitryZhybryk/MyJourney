import asyncio
from collections.abc import Awaitable, Callable

import psycopg
import pytest


@pytest.fixture
def run_until_pause(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Awaitable[list[float]]]:
    """
    ``await run_until_pause(run=sender.run)`` — бесконечный цикл работает до первой паузы, с ``pause_count`` — дольше.

    Пауза значит, что делать больше нечего или проход не удался. Возвращает длины пауз; ошибка самого цикла выходит
    наружу.
    """

    class _PauseReachedError(Exception):
        pass

    async def _run_until_pause(*, run: Callable[[], Awaitable[None]], pause_count: int = 1) -> list[float]:
        pauses: list[float] = []

        async def _pause(delay: float) -> None:
            pauses.append(delay)
            if len(pauses) == pause_count:
                raise _PauseReachedError

        with monkeypatch.context() as patch:
            patch.setattr(asyncio, "sleep", _pause)
            with pytest.raises(_PauseReachedError):
                await run()

        return pauses

    return _run_until_pause


@pytest.fixture
def cancel_on_silent_database(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Awaitable[bool]]:
    """
    ``await cancel_on_silent_database(run=sender.run, command="commit")`` — база замолкает на команде, работу отменяют.

    Возвращает, прервалась ли работа. Предел времени на проход — та же отмена.
    """

    async def _cancel(*, run: Callable[[], Awaitable[None]], command: str) -> bool:
        is_silent = asyncio.Event()

        async def _never_answer(_connection: psycopg.AsyncConnection) -> None:
            is_silent.set()
            await asyncio.Event().wait()

        with monkeypatch.context() as patch:
            patch.setattr(psycopg.AsyncConnection, command, _never_answer)
            run_task = asyncio.ensure_future(run())
            async with asyncio.timeout(5):
                await is_silent.wait()

            run_task.cancel()
            await asyncio.wait({run_task}, timeout=5)

        return run_task.cancelled()

    return _cancel
