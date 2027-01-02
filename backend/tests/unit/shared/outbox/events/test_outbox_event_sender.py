"""
Отправку и отметку событий проверяет ``integration/shared/outbox/events/test_outbox_event_sender.py`` на настоящей
базе, паузы и повторы — ``unit/shared/outbox/test_loop.py``; здесь — какие сбои отправитель пережидает.
"""

import pytest
from aiokafka.errors import KafkaError
from structlog.testing import capture_logs

from app.auth.infra.models import AuthOutboxEvent
from app.shared.heartbeat import Heartbeat
from app.shared.outbox.events.sender import OutboxEventSender
from tests.builders import make_database_unavailable_error
from tests.fakes import FakeFailingSessionMaker, FakeKafkaProducer


@pytest.mark.usefixtures("recorded_pauses")
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(KafkaError(), id="kafka"),
        pytest.param(make_database_unavailable_error(), id="database"),
    ],
)
async def test_run_unavailable_dependency_is_logged_and_retried(
    error: Exception,
    fake_kafka_producer: FakeKafkaProducer,
    heartbeat: Heartbeat,
) -> None:
    """Недоступность Kafka и базы пережидается, в логе — домен и пауза. Любой другой сбой останавливает отправку."""
    outbox_event_sender = OutboxEventSender(
        session_maker=FakeFailingSessionMaker(iter([error, RuntimeError("bug")])),
        producer=fake_kafka_producer,
        outbox_model=AuthOutboxEvent,
        heartbeat=heartbeat,
    )

    with capture_logs() as logs, pytest.raises(RuntimeError, match="bug"):
        await outbox_event_sender.run()

    assert logs == [
        {
            "event": "outbox.events_send_failed",
            "domain": "auth",
            "error": repr(error),
            "retry_in_seconds": 1,
            "log_level": "warning",
        }
    ]
