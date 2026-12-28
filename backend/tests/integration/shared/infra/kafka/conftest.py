"""
Integration-харнес Kafka: один брокер на сессию, образ — тот же, что в стеке.

Топик и группа у каждого теста свои: брокер помнит сообщения и отметки о прочтении прошлых тестов.
"""

import asyncio
import contextlib
import socket
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Iterator
from contextlib import AbstractAsyncContextManager
from typing import Any, Final
from uuid import uuid4

import pytest
from aiokafka import AIOKafkaProducer
from aiokafka.admin import AIOKafkaAdminClient
from pydantic import SecretStr
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

from app.auth.infra.models import AuthOutboxEvent
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka import KafkaSubscription, KafkaTopic
from app.shared.infra.kafka.admin import ensure_topics
from app.shared.infra.kafka.component import KafkaProducerComponent
from app.shared.infra.kafka.consumer import KafkaGroupConsumer
from app.shared.infra.kafka.outbox_event_sender import OutboxEventSender
from app.shared.settings import KafkaSettings
from tests.fakes import FakeKafkaBroker, FakeKafkaProducer

_KAFKA_PASSWORD: Final[str] = "integration-password"


@pytest.fixture(scope="session")
def _kafka_settings(stack_image: Callable[[str], str]) -> Iterator[KafkaSettings]:
    # Клиент подключается по адресу, который объявил сам брокер, поэтому порт на хосте нужен до старта контейнера.
    with socket.socket() as free_socket:
        free_socket.bind(("127.0.0.1", 0))
        port = free_socket.getsockname()[1]

    container = (
        DockerContainer(image=stack_image("apache/kafka"))
        .with_envs(
            KAFKA_NODE_ID="1",
            KAFKA_PROCESS_ROLES="broker,controller",
            KAFKA_CONTROLLER_QUORUM_VOTERS="1@localhost:9093",
            KAFKA_CONTROLLER_LISTENER_NAMES="CONTROLLER",
            KAFKA_LISTENERS=f"CLIENT://:{port},CONTROLLER://localhost:9093",
            KAFKA_ADVERTISED_LISTENERS=f"CLIENT://localhost:{port}",
            KAFKA_LISTENER_SECURITY_PROTOCOL_MAP="CLIENT:SASL_PLAINTEXT,CONTROLLER:PLAINTEXT",
            KAFKA_INTER_BROKER_LISTENER_NAME="CLIENT",
            KAFKA_SASL_ENABLED_MECHANISMS="PLAIN",
            KAFKA_SASL_MECHANISM_INTER_BROKER_PROTOCOL="PLAIN",
            KAFKA_LISTENER_NAME_CLIENT_PLAIN_SASL_JAAS_CONFIG=(
                "org.apache.kafka.common.security.plain.PlainLoginModule required "
                f'username="myjourney" password="{_KAFKA_PASSWORD}" user_myjourney="{_KAFKA_PASSWORD}";'
            ),
            KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR="1",
            KAFKA_AUTO_CREATE_TOPICS_ENABLE="false",
            # По умолчанию брокер 3 секунды ждёт других участников новой группы.
            KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS="0",
        )
        .with_bind_ports(port, port)
        .waiting_for(LogMessageWaitStrategy("Kafka Server started"))
    )
    with container:
        yield KafkaSettings(KAFKA_PASSWORD=SecretStr(_KAFKA_PASSWORD), KAFKA_BOOTSTRAP_SERVERS=f"localhost:{port}")


@pytest.fixture
def kafka_settings(_kafka_settings: KafkaSettings) -> KafkaSettings:
    return _kafka_settings


@pytest.fixture
async def kafka_admin_client(kafka_settings: KafkaSettings) -> AsyncIterator[AIOKafkaAdminClient]:
    admin_client = AIOKafkaAdminClient(**kafka_settings.kafka_connection_kwargs)
    await admin_client.start()
    yield admin_client
    await admin_client.close()


@pytest.fixture
async def kafka_producer(kafka_settings: KafkaSettings) -> AsyncIterator[AIOKafkaProducer]:
    """Отправитель из боевого компонента."""
    component = KafkaProducerComponent(kafka_settings)
    registry = ComponentRegistry()
    await component.startup(registry)
    yield registry.get(AIOKafkaProducer)
    await component.shutdown()


@pytest.fixture
def kafka_group() -> str:
    return f"group-{uuid4()}"


@pytest.fixture
async def kafka_topic(kafka_settings: KafkaSettings, kafka_group: str) -> str:
    """Созданный топик снимков; вместе с ним создан топик отложенных группы ``kafka_group``."""
    topic = f"topic-{uuid4()}"
    await ensure_topics(
        settings=kafka_settings, topics=(KafkaTopic.compacted(topic), KafkaTopic.dead_letters(kafka_group))
    )
    return topic


@pytest.fixture
def make_group_consumer(
    kafka_settings: KafkaSettings,
    kafka_producer: AIOKafkaProducer,
    kafka_group: str,
    kafka_topic: str,
) -> Callable[..., KafkaGroupConsumer]:
    """``make_group_consumer(handle=..., ...)`` — новый участник группы ``kafka_group``, читает ``kafka_topic``."""

    def _make(*, handle: Callable[[str, ComponentRegistry], Awaitable[None]], **options: Any) -> KafkaGroupConsumer:
        return KafkaGroupConsumer(
            settings=kafka_settings,
            group=kafka_group,
            subscriptions=(KafkaSubscription(topic=kafka_topic, parse=bytes.decode, handle=handle),),
            registry=ComponentRegistry(),
            producer=kafka_producer,
            **options,
        )

    return _make


@pytest.fixture
def running() -> Callable[[KafkaGroupConsumer], AbstractAsyncContextManager[None]]:
    """``async with running(group_consumer):`` — читатель работает фоном; его сбой поднимается на выходе из блока."""

    @contextlib.asynccontextmanager
    async def _running(group_consumer: KafkaGroupConsumer) -> AsyncGenerator[None]:
        run_task = asyncio.create_task(group_consumer.run())
        try:
            yield
        finally:
            run_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await run_task

    return _running


@pytest.fixture
def fake_kafka_broker() -> FakeKafkaBroker:
    return FakeKafkaBroker()


@pytest.fixture
def send_until_pause(
    component_registry: ComponentRegistry,
    fake_kafka_broker: FakeKafkaBroker,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., Awaitable[None]]:
    """
    ``await send_until_pause()`` — отправитель outbox домена auth работает до первой паузы, с ``pause_count`` — дольше.

    Пауза значит, что отправлять больше нечего или проход не удался.
    """

    class _PauseReachedError(Exception):
        pass

    async def _send(*, pause_count: int = 1) -> None:
        pauses: list[float] = []

        async def _pause(delay: float) -> None:
            pauses.append(delay)
            if len(pauses) == pause_count:
                raise _PauseReachedError

        outbox_event_sender = OutboxEventSender(
            session_maker=component_registry.get(SessionMaker),
            producer=FakeKafkaProducer(fake_kafka_broker),
            outbox_model=AuthOutboxEvent,
        )
        with monkeypatch.context() as patch:
            patch.setattr(asyncio, "sleep", _pause)
            with pytest.raises(_PauseReachedError):
                await outbox_event_sender.run()

    return _send


@pytest.fixture
def wait_until_committed(
    kafka_admin_client: AIOKafkaAdminClient,
    kafka_group: str,
) -> Callable[[int], Awaitable[None]]:
    """``await wait_until_committed(3)`` — ждёт, пока группа не отметит прочитанными столько сообщений."""

    async def _wait(count: int) -> None:
        while True:
            offsets = await kafka_admin_client.list_consumer_group_offsets(kafka_group)
            if sum(committed.offset for committed in offsets.values()) >= count:
                return

            await asyncio.sleep(0.05)

    return _wait
