"""
Читатель и возврат отложенных сами создают клиентов aiokafka и не дают их подставить, поэтому подменяются имена
классов в их модулях.
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

import pytest
from pydantic import SecretStr

from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka import KafkaSubscription, consumer, dead_letters
from app.shared.infra.kafka.consumer import KafkaGroupConsumer
from app.shared.settings import KafkaSettings
from tests.builders import KAFKA_GROUP, KAFKA_TOPIC
from tests.fakes import FakeKafkaAdminClient, FakeKafkaBroker, FakeKafkaConsumer, FakeKafkaProducer


@pytest.fixture
def kafka_settings() -> KafkaSettings:
    return KafkaSettings(KAFKA_PASSWORD=SecretStr("test-password"))


@pytest.fixture
def fake_kafka_broker(monkeypatch: pytest.MonkeyPatch) -> FakeKafkaBroker:
    broker = FakeKafkaBroker()
    monkeypatch.setattr(consumer, "AIOKafkaConsumer", partial(FakeKafkaConsumer, broker))
    monkeypatch.setattr(dead_letters, "AIOKafkaConsumer", partial(FakeKafkaConsumer, broker))
    monkeypatch.setattr(dead_letters, "AIOKafkaAdminClient", partial(FakeKafkaAdminClient, broker))
    return broker


@pytest.fixture
def fake_kafka_producer(fake_kafka_broker: FakeKafkaBroker) -> FakeKafkaProducer:
    return FakeKafkaProducer(fake_kafka_broker)


@pytest.fixture
def recorded_pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Длины пауз, которые выдержал код; сами паузы не ждём."""
    pauses: list[float] = []
    original_sleep = asyncio.sleep

    async def _sleep(delay: float) -> None:
        pauses.append(delay)
        await original_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", _sleep)
    return pauses


@pytest.fixture
def make_group_consumer(
    kafka_settings: KafkaSettings,
    fake_kafka_producer: FakeKafkaProducer,
) -> Callable[..., KafkaGroupConsumer]:
    """``make_group_consumer(handle=..., ...)`` — читатель группы ``KAFKA_GROUP`` с одним топиком строк."""

    def _make(*, handle: Callable[[str, ComponentRegistry], Awaitable[None]], **options: Any) -> KafkaGroupConsumer:
        return KafkaGroupConsumer(
            settings=kafka_settings,
            group=KAFKA_GROUP,
            subscriptions=(KafkaSubscription(topic=KAFKA_TOPIC, parse=bytes.decode, handle=handle),),
            registry=ComponentRegistry(),
            producer=fake_kafka_producer,
            **options,
        )

    return _make


@pytest.fixture
def run_until_read(fake_kafka_broker: FakeKafkaBroker) -> Callable[[KafkaGroupConsumer], Awaitable[None]]:
    """
    Держит читателя запущенным, пока все сообщения ``KAFKA_TOPIC`` не отмечены прочитанными.

    Упавший раньше читатель поднимает свою ошибку.
    """

    async def _run(group_consumer: KafkaGroupConsumer) -> None:
        run_task = asyncio.create_task(group_consumer.run())
        read_task = asyncio.create_task(fake_kafka_broker.wait_until_read(KAFKA_TOPIC))
        await asyncio.wait((run_task, read_task), return_when=asyncio.FIRST_COMPLETED)
        if run_task.done():
            read_task.cancel()
            await run_task

        run_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await run_task

    return _run
