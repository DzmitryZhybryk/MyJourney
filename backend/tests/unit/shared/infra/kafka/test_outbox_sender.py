"""
Отправку и отметку событий проверяет ``integration/shared/infra/kafka/test_outbox_sender.py`` на настоящей базе;
здесь — чем заканчивается каждый сбой прохода.
"""

from collections.abc import Iterator
from typing import NoReturn

import pytest
from sqlalchemy.exc import OperationalError

from app.auth.infra.models import AuthOutboxEvent
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.kafka.outbox_sender import OutboxSender
from tests.builders import make_database_unavailable_error
from tests.fakes import FakeKafkaProducer


class _FailingSessionMaker(SessionMaker):
    """Каждая транзакция падает следующей ошибкой из списка."""

    def __init__(self, errors: Iterator[Exception]) -> None:
        self._errors = errors

    def begin(self) -> NoReturn:
        raise next(self._errors)


async def test_run_unavailable_database_is_retried_with_growing_pause(
    fake_kafka_producer: FakeKafkaProducer,
    recorded_pauses: list[float],
) -> None:
    """Недоступность базы пережидается: пауза растёт до 30 секунд. Любой другой сбой останавливает отправку."""
    errors = iter([*(make_database_unavailable_error() for _ in range(7)), RuntimeError("bug")])
    outbox_sender = OutboxSender(
        session_maker=_FailingSessionMaker(errors),
        producer=fake_kafka_producer,
        outbox_model=AuthOutboxEvent,
    )

    with pytest.raises(RuntimeError, match="bug"):
        await outbox_sender.run()

    assert recorded_pauses == [1, 2, 4, 8, 16, 30, 30]


@pytest.mark.usefixtures("recorded_pauses")
async def test_run_long_unavailable_database_raises(fake_kafka_producer: FakeKafkaProducer) -> None:
    """Ни одного удачного прохода дольше отведённого времени — сбой выходит наружу, и процесс перезапускается."""
    errors = iter(make_database_unavailable_error, None)
    outbox_sender = OutboxSender(
        session_maker=_FailingSessionMaker(errors),
        producer=fake_kafka_producer,
        outbox_model=AuthOutboxEvent,
        stalled_after_seconds=0.01,
    )

    with pytest.raises(OperationalError):
        await outbox_sender.run()
