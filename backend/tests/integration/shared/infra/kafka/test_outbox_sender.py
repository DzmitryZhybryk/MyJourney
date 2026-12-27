"""
База настоящая, Kafka — фейк: здесь проверяется, какие строки outbox отправлены, помечены и удалены, в том числе при
сбое.
"""

import datetime as dt
import itertools
import json
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager

import pytest
import sqlalchemy as sa
from aiokafka.errors import KafkaTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from structlog.testing import capture_logs

from app.auth.infra.models import AuthOutboxEvent
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from tests.builders import (
    DELETED_AT,
    KAFKA_TOPIC,
    THRESHOLD_MARGIN,
    make_database_unavailable_error,
    make_outbox_event,
)
from tests.fakes import FakeKafkaBroker


async def _find_event_keys(session_factory: async_sessionmaker[AsyncSession]) -> set[str]:
    async with session_factory() as reader:
        return set(await reader.scalars(sa.select(AuthOutboxEvent.event_key)))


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


async def test_run_deletes_only_events_sent_before_retention(
    session_factory: async_sessionmaker[AsyncSession],
    send_until_pause: Callable[..., Awaitable[None]],
) -> None:
    """Удалено отправленное больше недели назад; отправленное позже и только что ушедшее остались, число — в логе."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=7)
    async with session_factory() as writer:
        for event_key, sent_at in (
            ("past-retention", threshold - THRESHOLD_MARGIN),
            ("within-retention", threshold + THRESHOLD_MARGIN),
            ("unsent", None),
        ):
            writer.add(make_outbox_event(model=AuthOutboxEvent, event_key=event_key, sent_at=sent_at))

        await writer.commit()

    with capture_logs() as logs:
        await send_until_pause()

    assert await _find_event_keys(session_factory) == {"within-retention", "unsent"}
    assert [entry for entry in logs if entry["event"] == "outbox.sent_events_deleted"] == [
        {"event": "outbox.sent_events_deleted", "domain": "auth", "count": 1, "log_level": "info"}
    ]


async def test_run_failed_cleanup_is_not_repeated_on_next_pass(
    session_factory: async_sessionmaker[AsyncSession],
    component_registry: ComponentRegistry,
    send_until_pause: Callable[..., Awaitable[None]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Чистка не удалась — она ждёт следующего дня, а не тормозит отправку на каждом проходе."""
    async with session_factory() as writer:
        writer.add(make_outbox_event(model=AuthOutboxEvent, event_key="past-retention", sent_at=DELETED_AT))
        await writer.commit()

    session_maker = component_registry.get(SessionMaker)
    original_begin = session_maker.begin
    transaction_numbers = itertools.count(1)

    def _begin() -> AbstractAsyncContextManager[AsyncSession]:
        # Первая транзакция — отправка, вторая — чистка.
        if next(transaction_numbers) == 2:
            raise make_database_unavailable_error()

        return original_begin()

    monkeypatch.setattr(session_maker, "begin", _begin)

    await send_until_pause(pause_count=2)

    assert next(transaction_numbers) > 3
    assert await _find_event_keys(session_factory) == {"past-retention"}
