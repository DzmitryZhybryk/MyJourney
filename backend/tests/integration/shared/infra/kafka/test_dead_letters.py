from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager

from aiokafka import AIOKafkaProducer
from structlog.testing import capture_logs

from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka import KafkaSubscription
from app.shared.infra.kafka.consumer import KafkaGroupConsumer
from app.shared.infra.kafka.dead_letters import redrive_parked_messages, report_parked_messages
from app.shared.settings import KafkaSettings


async def test_redrive_parked_messages_returns_message_parked_by_consumer(
    kafka_settings: KafkaSettings,
    kafka_producer: AIOKafkaProducer,
    kafka_group: str,
    kafka_topic: str,
    make_group_consumer: Callable[..., KafkaGroupConsumer],
    running: Callable[[KafkaGroupConsumer], AbstractAsyncContextManager[None]],
    wait_until_committed: Callable[[int], Awaitable[None]],
) -> None:
    """Отложенное читателем сообщение возвращается в обработку один раз, и брокер его больше не хранит."""
    redriven: list[str] = []

    async def _fail(_message: str, _registry: ComponentRegistry) -> None:
        raise RuntimeError("boom")

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        redriven.append(message)

    async def _redrive() -> None:
        await redrive_parked_messages(
            settings=kafka_settings,
            producer=kafka_producer,
            group=kafka_group,
            subscriptions=(KafkaSubscription(topic=kafka_topic, parse=bytes.decode, handle=_handle),),
            registry=ComponentRegistry(),
        )

    async def _read_parked_count() -> int:
        with capture_logs() as logs:
            await report_parked_messages(settings=kafka_settings, group=kafka_group)

        [counted] = logs
        return counted["count"]

    await kafka_producer.send_and_wait(topic=kafka_topic, key=b"user-1", value=b"parked")
    async with running(make_group_consumer(handle=_fail, retry_pauses_seconds=())):
        await wait_until_committed(1)

    assert await _read_parked_count() == 1

    await _redrive()
    await _redrive()

    assert redriven == ["parked"]
    assert await _read_parked_count() == 0
