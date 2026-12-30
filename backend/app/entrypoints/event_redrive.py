"""Возврат отложенных сообщений группы в обработку: ``python -m app.entrypoints.event_redrive --group <group>``."""

import argparse
import asyncio
import logging

from aiokafka import AIOKafkaProducer

from app.composition.events import CONSUMER_GROUPS
from app.shared.enums import AppEnvEnum
from app.shared.infra.db.postgres.component import SqlAlchemyComponent
from app.shared.infra.di.base import BaseComponent
from app.shared.infra.di.lifecycle import run_components
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.component import KafkaProducerComponent
from app.shared.infra.kafka.dead_letters import redrive_parked_messages, report_parked_messages
from app.shared.logging import configure_logging
from app.shared.settings import settings


async def run_event_redrive(group: str) -> None:  # pragma: no cover — entry-point обвязка, не unit-тестируется
    """
    Поднимает компоненты и возвращает отложенные сообщения группы в обработку.

    Scenarios:
        - причина сбоя устранена, оператор возвращает отложенные сообщения в обработку

    Args:
        group: Имя группы
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))
    logging.getLogger("aiokafka").setLevel(logging.WARNING)
    # Иначе при каждом подключении — WARNING о пароле без шифрования: брокер доступен только внутри docker-сети.
    logging.getLogger("aiokafka.conn").setLevel(logging.ERROR)

    registry = ComponentRegistry()
    components: list[BaseComponent] = [SqlAlchemyComponent(settings), KafkaProducerComponent(settings)]
    async with run_components(components=components, registry=registry):
        await redrive_parked_messages(
            settings=settings,
            producer=registry.get(AIOKafkaProducer),
            group=group,
            subscriptions=CONSUMER_GROUPS[group],
            registry=registry,
        )
        await report_parked_messages(settings=settings, group=group)


if __name__ == "__main__":  # pragma: no cover
    parser = argparse.ArgumentParser(description="Вернуть отложенные сообщения группы в обработку")
    parser.add_argument("--group", required=True, choices=CONSUMER_GROUPS)
    asyncio.run(run_event_redrive(parser.parse_args().group))
