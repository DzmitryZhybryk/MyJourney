from collections.abc import Awaitable, Callable

import pytest

from app.auth.infra.models import AuthOutboxEvent
from app.shared.heartbeat import Heartbeat
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.outbox.events.sender import OutboxEventSender
from tests.fakes import FakeKafkaBroker, FakeKafkaProducer


@pytest.fixture
def fake_kafka_broker() -> FakeKafkaBroker:
    return FakeKafkaBroker()


@pytest.fixture
def send_until_pause(
    component_registry: ComponentRegistry,
    fake_kafka_broker: FakeKafkaBroker,
    heartbeat: Heartbeat,
    run_until_pause: Callable[..., Awaitable[None]],
) -> Callable[[], Awaitable[None]]:
    """``await send_until_pause()`` — отправитель событий домена auth работает до паузы (``run_until_pause``)."""

    async def _send() -> None:
        outbox_event_sender = OutboxEventSender(
            session_maker=component_registry.get(SessionMaker),
            producer=FakeKafkaProducer(fake_kafka_broker),
            outbox_model=AuthOutboxEvent,
            heartbeat=heartbeat,
        )
        await run_until_pause(outbox_event_sender.run)

    return _send
