import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Final, NoReturn

from app.shared.heartbeat import Heartbeat
from app.shared.logging import get_logger

OUTBOX_PASS_TIMEOUT_SECONDS: Final[int] = 60

logger = get_logger(__name__)


async def run_outbox_loop(
    *,
    run_pass: Callable[[], Awaitable[int]],
    transient_errors: tuple[type[Exception], ...],
    failure_event: str,
    domain: str | None,
    heartbeat: Heartbeat,
    stalled_after_seconds: float = 300,
) -> NoReturn:
    """
    Повторяет проход отправки, пока процесс не остановят; временный сбой пережидает с растущей паузой.

    Scenarios:
        - отправка строк outbox одного домена наружу

    Args:
        run_pass: Один проход; возвращает, сколько строк взял из outbox
        transient_errors: Сбои прохода, которые пройдут сами; любой другой сразу выходит наружу
        failure_event: Имя события лога о неудачном проходе
        domain: Домен, чей outbox отправляется, — для лога
        heartbeat: Отметка, которую обновляет каждый удачный проход, в том числе пустой
        stalled_after_seconds: Сколько ждать удачного прохода, прежде чем отдать сбой наружу

    Raises:
        TimeoutError: Проходы давно не укладываются в отведённое время
    """
    retry_pause_seconds = 1
    last_success_at = time.monotonic()
    while True:
        try:
            # Замолчавшее соединение с базой ошибки не даёт: без предела отправка встала бы без строки в логе.
            async with asyncio.timeout(OUTBOX_PASS_TIMEOUT_SECONDS):
                taken_count = await run_pass()
                last_success_at = time.monotonic()
                heartbeat.beat()
        except (*transient_errors, TimeoutError) as exc:
            if time.monotonic() - last_success_at > stalled_after_seconds:
                raise

            logger.warning(
                failure_event,
                domain=domain,
                error=repr(exc),
                retry_in_seconds=retry_pause_seconds,
            )
            await asyncio.sleep(retry_pause_seconds)
            retry_pause_seconds = min(retry_pause_seconds * 2, 30)
            continue

        retry_pause_seconds = 1
        if taken_count == 0:
            await asyncio.sleep(1)
