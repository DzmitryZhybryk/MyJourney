import asyncio
from collections.abc import Awaitable, Callable

import pytest


@pytest.fixture
def run_until_pause(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Awaitable[None]]:
    """
    ``await run_until_pause(run=sender.run)`` — бесконечный цикл работает до первой паузы, с ``pause_count`` — дольше.

    Пауза значит, что делать больше нечего или проход не удался. Ошибка самого цикла выходит наружу.
    """

    class _PauseReachedError(Exception):
        pass

    async def _run_until_pause(*, run: Callable[[], Awaitable[None]], pause_count: int = 1) -> None:
        pauses: list[float] = []

        async def _pause(delay: float) -> None:
            pauses.append(delay)
            if len(pauses) == pause_count:
                raise _PauseReachedError

        with monkeypatch.context() as patch:
            patch.setattr(asyncio, "sleep", _pause)
            with pytest.raises(_PauseReachedError):
                await run()

    return _run_until_pause
