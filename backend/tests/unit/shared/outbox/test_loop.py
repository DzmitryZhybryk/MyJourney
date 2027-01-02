import asyncio
import itertools
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import NoReturn

import pytest

from app.shared.heartbeat import Heartbeat, is_process_healthy
from app.shared.outbox.loop import run_outbox_loop


class _TransientError(Exception):
    pass


def _return_in_turn(*results: int | Exception) -> Callable[[], Awaitable[int]]:
    """Проход, который по очереди возвращает числа из ``results`` и бросает ошибки оттуда же."""
    remaining = iter(results)

    async def _run_pass() -> int:
        result = next(remaining)
        if isinstance(result, Exception):
            raise result

        return result

    return _run_pass


async def test_run_outbox_loop_transient_error_is_retried_with_growing_pause(
    heartbeat: Heartbeat,
    recorded_pauses: list[float],
) -> None:
    """Временный сбой пережидается: пауза растёт до 30 секунд. Любой другой сбой сразу выходит наружу."""
    errors = [_TransientError() for _ in range(7)]

    with pytest.raises(RuntimeError, match="bug"):
        await run_outbox_loop(
            run_pass=_return_in_turn(*errors, RuntimeError("bug")),
            transient_errors=(_TransientError,),
            failure_event="test.pass_failed",
            domain="test",
            heartbeat=heartbeat,
        )

    assert recorded_pauses == [1, 2, 4, 8, 16, 30, 30]


async def test_run_outbox_loop_successful_pass_resets_retry_pause(
    heartbeat: Heartbeat,
    recorded_pauses: list[float],
) -> None:
    """Сбой после удачного прохода снова ждёт секунду, а не столько, до скольких пауза выросла раньше."""
    with pytest.raises(RuntimeError, match="bug"):
        await run_outbox_loop(
            run_pass=_return_in_turn(_TransientError(), _TransientError(), 0, _TransientError(), RuntimeError("bug")),
            transient_errors=(_TransientError,),
            failure_event="test.pass_failed",
            domain="test",
            heartbeat=heartbeat,
        )

    # Два сбоя, пустой outbox, снова сбой.
    assert recorded_pauses == [1, 2, 1, 1]


async def test_run_outbox_loop_non_empty_pass_continues_without_pause(
    heartbeat: Heartbeat,
    recorded_pauses: list[float],
) -> None:
    """Проход взял строки — следующий начинается сразу; пауза в секунду только после пустого."""
    with pytest.raises(RuntimeError, match="bug"):
        await run_outbox_loop(
            run_pass=_return_in_turn(100, 1, 0, RuntimeError("bug")),
            transient_errors=(_TransientError,),
            failure_event="test.pass_failed",
            domain="test",
            heartbeat=heartbeat,
        )

    assert recorded_pauses == [1]


@pytest.mark.usefixtures("recorded_pauses")
@pytest.mark.parametrize(
    ("result", "is_healthy"),
    [
        pytest.param(0, True, id="empty"),
        pytest.param(100, True, id="non-empty"),
        pytest.param(_TransientError(), False, id="failed"),
    ],
)
async def test_run_outbox_loop_only_successful_pass_updates_heartbeat(
    result: int | Exception,
    is_healthy: bool,
    heartbeat: Heartbeat,
    tmp_path: Path,
) -> None:
    """Процесс здоров, пока проходы удаются, даже если отправлять нечего; неудачный проход отметку не обновляет."""
    with pytest.raises(RuntimeError, match="bug"):
        await run_outbox_loop(
            run_pass=_return_in_turn(result, RuntimeError("bug")),
            transient_errors=(_TransientError,),
            failure_event="test.pass_failed",
            domain="test",
            heartbeat=heartbeat,
        )

    assert is_process_healthy(tmp_path) is is_healthy


async def test_run_outbox_loop_silent_pass_is_interrupted_and_retried(
    heartbeat: Heartbeat,
    recorded_pauses: list[float],
    shortened_timeouts: list[float],
) -> None:
    """Проход замолчал без ошибки — через минуту он прерывается и повторяется, а не висит вечно."""
    pass_numbers = itertools.count(1)

    async def _run_pass() -> NoReturn:
        if next(pass_numbers) == 1:
            await asyncio.Event().wait()

        raise RuntimeError("bug")

    with pytest.raises(RuntimeError, match="bug"):
        await run_outbox_loop(
            run_pass=_run_pass,
            transient_errors=(),
            failure_event="test.pass_failed",
            domain="test",
            heartbeat=heartbeat,
        )

    assert shortened_timeouts == [60, 60]
    assert recorded_pauses == [1]


@pytest.mark.usefixtures("recorded_pauses")
async def test_run_outbox_loop_long_failure_raises(heartbeat: Heartbeat) -> None:
    """Ни одного удачного прохода дольше отведённого времени — сбой выходит наружу, и процесс перезапускается."""

    async def _run_pass() -> NoReturn:
        raise _TransientError

    with pytest.raises(_TransientError):
        await run_outbox_loop(
            run_pass=_run_pass,
            transient_errors=(_TransientError,),
            failure_event="test.pass_failed",
            domain="test",
            heartbeat=heartbeat,
            stalled_after_seconds=0.01,
        )


async def test_run_outbox_loop_failure_after_long_healthy_work_is_retried(
    heartbeat: Heartbeat,
    recorded_pauses: list[float],
) -> None:
    """Время без удачи считается от последнего удачного прохода, а не от старта: первый же сбой процесс не роняет."""
    pass_numbers = itertools.count(1)

    def _work_past_limit() -> None:
        # Не ``asyncio.sleep``: он подменён и не ждёт, а без настоящего ожидания тест зелёный при любом отсчёте.
        time.sleep(0.35)

    async def _run_pass() -> int:
        pass_number = next(pass_numbers)
        if pass_number == 1:
            _work_past_limit()
            return 0

        if pass_number == 2:
            raise _TransientError

        raise RuntimeError("bug")

    with pytest.raises(RuntimeError, match="bug"):
        await run_outbox_loop(
            run_pass=_run_pass,
            transient_errors=(_TransientError,),
            failure_event="test.pass_failed",
            domain="test",
            heartbeat=heartbeat,
            stalled_after_seconds=0.3,
        )

    # Пустой outbox, затем сбой.
    assert recorded_pauses == [1, 1]
