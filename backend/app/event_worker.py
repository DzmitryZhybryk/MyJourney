"""
Entrypoint процесса событий: отправляет события из outbox доменов в Kafka и читает их группами подписчиков.

Одна корутина на таблицу outbox и одна на группу. Сбой любой из них останавливает процесс целиком, перезапускает
его Docker: оставшись без одной корутины, процесс выглядел бы живым, а события молча копились бы.
"""

import asyncio
import logging
import signal
import sys

from aiokafka import AIOKafkaProducer

from app.composition.events import CONSUMER_GROUPS, EVENT_TOPICS, OUTBOX_EVENT_MODELS
from app.shared.enums import AppEnvEnum
from app.shared.infra.db.postgres.component import SessionMaker, SqlAlchemyComponent
from app.shared.infra.di.base import BaseComponent
from app.shared.infra.di.lifecycle import run_components
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.admin import ensure_topics
from app.shared.infra.kafka.component import KafkaProducerComponent
from app.shared.infra.kafka.consumer import KafkaGroupConsumer
from app.shared.infra.kafka.dead_letters import report_parked_messages
from app.shared.infra.kafka.outbox_event_sender import OutboxEventSender
from app.shared.logging import configure_logging, get_logger
from app.shared.settings import settings

logger = get_logger(__name__)


async def run_event_worker() -> None:  # pragma: no cover — entry-point обвязка (компоненты+run), не unit-тестируется
    """
    Создаёт топики, отправляет и читает события, пока процесс не остановят.

    Scenarios:
        - запуск процесса событий
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))
    # На DEBUG aiokafka пишет строку на каждый запрос к брокеру, даже когда событий нет.
    logging.getLogger("aiokafka").setLevel(logging.INFO)
    # Иначе при каждом подключении — WARNING о пароле без шифрования: брокер доступен только внутри docker-сети.
    logging.getLogger("aiokafka.conn").setLevel(logging.ERROR)

    # Процесс — PID 1 контейнера: без своего обработчика он игнорирует SIGTERM, и через 10 секунд Docker его убивает.
    stop_requested = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop_requested.set)

    try:
        await ensure_topics(settings=settings, topics=EVENT_TOPICS)
        for group in CONSUMER_GROUPS:
            await report_parked_messages(settings=settings, group=group)

        registry = ComponentRegistry()
        components: list[BaseComponent] = [SqlAlchemyComponent(settings), KafkaProducerComponent(settings)]
        async with run_components(components=components, registry=registry), asyncio.TaskGroup() as task_group:
            outbox_senders = [
                OutboxEventSender(
                    session_maker=registry.get(SessionMaker),
                    producer=registry.get(AIOKafkaProducer),
                    outbox_model=outbox_model,
                )
                for outbox_model in OUTBOX_EVENT_MODELS
            ]
            group_consumers = [
                KafkaGroupConsumer(
                    settings=settings,
                    group=group,
                    subscriptions=subscriptions,
                    registry=registry,
                    producer=registry.get(AIOKafkaProducer),
                )
                for group, subscriptions in CONSUMER_GROUPS.items()
            ]
            tasks = [task_group.create_task(runner.run()) for runner in (*outbox_senders, *group_consumers)]
            logger.info("event_worker.started", outbox_count=len(outbox_senders), groups=tuple(CONSUMER_GROUPS))

            await stop_requested.wait()
            for task in tasks:
                task.cancel()
    except Exception:
        logger.exception("event_worker.failed")
        sys.exit(1)

    logger.info("event_worker.stopped")


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(run_event_worker())
