"""
Entrypoint процесса сообщений браузеру: отправляет сообщения из outbox доменов в Centrifugo.

Одна корутина на таблицу outbox. Сбой любой из них останавливает процесс целиком, перезапускает его Docker:
оставшись без одной корутины, процесс выглядел бы живым, а сообщения молча копились бы.
"""

import asyncio
import signal
import sys

from app.composition.browser_messages import OUTBOX_BROWSER_MESSAGE_MODELS
from app.shared.enums import AppEnvEnum
from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.component import CentrifugoComponent
from app.shared.infra.centrifugo.outbox_browser_message_sender import OutboxBrowserMessageSender
from app.shared.infra.db.postgres.component import SessionMaker, SqlAlchemyComponent
from app.shared.infra.di.base import BaseComponent
from app.shared.infra.di.lifecycle import run_components
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.logging import configure_logging, get_logger
from app.shared.settings import settings

logger = get_logger(__name__)


async def run_browser_message_worker() -> None:  # pragma: no cover — entry-point обвязка, не unit-тестируется
    """
    Отправляет сообщения браузеру, пока процесс не остановят.

    Scenarios:
        - запуск процесса сообщений браузеру
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))

    # Процесс — PID 1 контейнера: без своего обработчика он игнорирует SIGTERM, и через 10 секунд Docker его убивает.
    stop_requested = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop_requested.set)

    try:
        registry = ComponentRegistry()
        components: list[BaseComponent] = [SqlAlchemyComponent(settings), CentrifugoComponent(settings)]
        async with run_components(components=components, registry=registry), asyncio.TaskGroup() as task_group:
            outbox_senders = [
                OutboxBrowserMessageSender(
                    session_maker=registry.get(SessionMaker),
                    transport=registry.get(BrowserChannelTransportPort),
                    outbox_model=outbox_model,
                )
                for outbox_model in OUTBOX_BROWSER_MESSAGE_MODELS
            ]
            tasks = [task_group.create_task(outbox_sender.run()) for outbox_sender in outbox_senders]
            logger.info("browser_message_worker.started", outbox_count=len(outbox_senders))

            await stop_requested.wait()
            for task in tasks:
                task.cancel()
    except Exception:
        logger.exception("browser_message_worker.failed")
        sys.exit(1)

    logger.info("browser_message_worker.stopped")


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(run_browser_message_worker())
