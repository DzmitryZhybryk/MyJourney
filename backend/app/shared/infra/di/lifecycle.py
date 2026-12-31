import asyncio
import signal
import sys
from collections.abc import AsyncGenerator, Callable, Coroutine, Sequence
from contextlib import asynccontextmanager
from typing import Any

from app.shared.infra.di.base import BaseComponent
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.logging import get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def run_components(
    *,
    components: Sequence[BaseComponent],
    registry: ComponentRegistry,
) -> AsyncGenerator[None]:
    """
    Поднимает компоненты по порядку и гарантированно останавливает поднятые — в обратном.

    Обратный порядок — потому что компонент читает нужное ему из реестра в своём ``startup``:
    остановка в прямом порядке отняла бы ресурс у того, кто им ещё пользуется. Если ``startup``
    очередного компонента падает (или старт отменён), останавливаются только уже поднятые, а
    исходная ошибка летит дальше. Упавший компонент сам освобождает то, что успел открыть.
    Сбой старта пишется в лог с именем компонента — трейсбек сам по себе его не называет.

    Scenarios:
        - старт и остановка API-процесса
        - старт и остановка воркера фоновых задач
        - разовый CLI-шаг, которому нужен компонент на время работы

    Args:
        components: Компоненты в порядке зависимостей: тот, кого читают из реестра, раньше читающего
        registry: Реестр, в который компоненты публикуют свои ресурсы

    Raises:
        Exception: Первая ошибка ``shutdown``, если тело и старт завершились без ошибки
    """
    started: list[BaseComponent] = []
    try:
        for component in components:
            try:
                await component.startup(registry)
            except Exception:
                logger.exception("component.startup_failed", component=type(component).__name__)
                raise

            started.append(component)

        yield
    except BaseException:
        # Исходная ошибка важнее ошибок остановки: они только логируются.
        await _shutdown_in_reverse(started)
        raise

    shutdown_errors = await _shutdown_in_reverse(started)
    if shutdown_errors:
        raise shutdown_errors[0]


async def _shutdown_in_reverse(started: Sequence[BaseComponent]) -> tuple[Exception, ...]:
    """
    Останавливает компоненты в обратном порядке; сбой одного не отменяет остановку остальных.

    Каждый сбой логируется здесь с именем компонента — трейсбек сам по себе его не называет.

    Scenarios:
        - остановка процесса: штатная и после упавшего старта

    Args:
        started: Успешно поднятые компоненты в порядке старта

    Returns:
        Ошибки ``shutdown`` в порядке, в котором они случились
    """
    errors: list[Exception] = []
    for component in reversed(started):
        try:
            await component.shutdown()
        except Exception as exc:
            logger.exception("component.shutdown_failed", component=type(component).__name__)
            errors.append(exc)

    return tuple(errors)


async def run_worker(*, name: str, work: Callable[[], Coroutine[Any, Any, None]]) -> None:
    """
    Выполняет работу процесса до SIGTERM; если она закончилась иначе, завершает процесс с кодом 1.

    По SIGTERM работа отменяется целиком, на каком бы шаге ни была, и успевает освободить свои ресурсы.
    Итог — строка лога ``<name>.stopped`` или ``<name>.failed``.

    Scenarios:
        - работа процесса, который отправляет или читает сообщения, пока его не остановят

    Args:
        name: Имя процесса для лога
        work: Вся работа процесса вместе с подготовкой: сбой подготовки тоже должен попасть в лог

    Raises:
        SystemExit: Работа упала или закончилась без SIGTERM
    """
    stop_requested = asyncio.Event()
    work_task = asyncio.create_task(work())

    def stop() -> None:
        stop_requested.set()
        work_task.cancel()

    # Процесс — PID 1 контейнера: без своего обработчика он игнорирует SIGTERM, и через 10 секунд Docker его убивает.
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop)
    await asyncio.wait({work_task})

    error = None if work_task.cancelled() else work_task.exception()
    # Отменённая задача — ещё не остановка: библиотека может выпустить наружу CancelledError своей внутренней задачи.
    if error is None and stop_requested.is_set():
        logger.info(f"{name}.stopped")
        return

    logger.error(f"{name}.failed", exc_info=error)
    sys.exit(1)
