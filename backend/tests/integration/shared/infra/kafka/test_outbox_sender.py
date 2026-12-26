"""База настоящая, Kafka — фейк: здесь проверяется, какие строки outbox отправлены и помечены, в том числе при сбое."""

import json
from collections.abc import Awaitable, Callable

import sqlalchemy as sa
from aiokafka.errors import KafkaTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.infra.models import AuthOutboxEvent
from tests.builders import DELETED_AT, KAFKA_TOPIC, make_outbox_event
from tests.fakes import FakeKafkaBroker


async def test_run_sends_unsent_events_once_in_order(
    session_factory: async_sessionmaker[AsyncSession],
    fake_kafka_broker: FakeKafkaBroker,
    send_until_pause: Callable[[], Awaitable[None]],
) -> None:
    """Все неотправленные события уходят в порядке записи и помечаются; отправленное раньше не уходит повторно."""
    # Больше, чем отправитель берёт за один проход.
    keys = [str(number) for number in range(101)]
    async with session_factory() as writer:
        writer.add(make_outbox_event(model=AuthOutboxEvent, event_key="already-sent", sent_at=DELETED_AT))
        for key in keys:
            writer.add(make_outbox_event(model=AuthOutboxEvent, event_key=key))
            await writer.flush()

        await writer.commit()

    await send_until_pause()
    sent = fake_kafka_broker.stored(KAFKA_TOPIC)
    await send_until_pause()

    assert [record.key for record in sent] == [key.encode() for key in keys]
    assert {record.value for record in sent} == {json.dumps({"city": "Минск"}, ensure_ascii=False).encode()}
    assert fake_kafka_broker.stored(KAFKA_TOPIC) == sent
    async with session_factory() as reader:
        assert await reader.scalar(sa.select(sa.func.count()).where(AuthOutboxEvent.sent_at.is_(None))) == 0


async def test_run_unavailable_kafka_keeps_events_unsent(
    session_factory: async_sessionmaker[AsyncSession],
    fake_kafka_broker: FakeKafkaBroker,
    send_until_pause: Callable[[], Awaitable[None]],
) -> None:
    """Kafka не приняла событие — оно не помечено отправленным и уходит, когда Kafka вернулась."""
    async with session_factory() as writer:
        writer.add(make_outbox_event(model=AuthOutboxEvent, event_key="waiting"))
        await writer.commit()

    fake_kafka_broker.send_error = KafkaTimeoutError()
    await send_until_pause()

    async with session_factory() as reader:
        assert await reader.scalar(sa.select(AuthOutboxEvent.sent_at)) is None

    fake_kafka_broker.send_error = None
    await send_until_pause()

    assert [record.key for record in fake_kafka_broker.stored(KAFKA_TOPIC)] == [b"waiting"]
