"""
Entrypoint процесса сообщений браузеру: отправляет сообщения из outbox доменов в Centrifugo.

Одна корутина на таблицу outbox. Сбой любой из них останавливает процесс целиком, перезапускает его Docker:
оставшись без одной корутины, процесс выглядел бы живым, а сообщения молча копились бы.
"""

import asyncio

from app.composition.browser_messages import OUTBOX_BROWSER_MESSAGE_MODELS
from app.shared.enums import AppEnvEnum
from app.shared.heartbeat import Heartbeat
from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.component import CentrifugoComponent
from app.shared.infra.db.postgres.component import SessionMaker, SqlAlchemyComponent
from app.shared.infra.di.base import BaseComponent
from app.shared.infra.di.lifecycle import run_components, run_worker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.logging import configure_logging, get_logger
from app.shared.outbox.browser_messages.sender import OutboxBrowserMessageSender
from app.shared.settings import settings

logger = get_logger(__name__)


async def run_browser_message_worker() -> None:  # pragma: no cover — entry-point обвязка, не unit-тестируется
    """
    Отправляет сообщения браузеру, пока процесс не остановят.

    Scenarios:
        - запуск процесса сообщений браузеру
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))
    await run_worker(name="browser_message_worker", work=_send_browser_messages)


async def _send_browser_messages() -> None:  # pragma: no cover — entry-point обвязка, не unit-тестируется
    """
    Держит запущенными все корутины отправки.

    Scenarios:
        - работа процесса сообщений браузеру до остановки
    """
    registry = ComponentRegistry()
    components: list[BaseComponent] = [SqlAlchemyComponent(settings), CentrifugoComponent(settings)]
    async with run_components(components=components, registry=registry), asyncio.TaskGroup() as task_group:
        outbox_senders = [
            OutboxBrowserMessageSender(
                session_maker=registry.get(SessionMaker),
                transport=registry.get(BrowserChannelTransportPort),
                outbox_model=outbox_model,
                heartbeat=Heartbeat(name=f"outbox-{outbox_model.metadata.schema}"),
            )
            for outbox_model in OUTBOX_BROWSER_MESSAGE_MODELS
        ]
        for outbox_sender in outbox_senders:
            task_group.create_task(outbox_sender.run())

        logger.info("browser_message_worker.started", outbox_count=len(outbox_senders))


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(run_browser_message_worker())
