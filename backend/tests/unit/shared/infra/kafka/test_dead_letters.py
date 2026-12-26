import pytest
from sqlalchemy.exc import OperationalError
from structlog.testing import capture_logs

from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka import KafkaSubscription
from app.shared.infra.kafka.dead_letters import park_message, redrive_parked_messages, report_parked_messages
from app.shared.settings import KafkaSettings
from tests.builders import (
    KAFKA_DEAD_LETTERS,
    KAFKA_GROUP,
    KAFKA_TOPIC,
    make_consumer_record,
    make_database_unavailable_error,
)
from tests.fakes import FakeKafkaBroker, FakeKafkaProducer


async def test_park_message_keeps_message_with_its_source_and_error(
    fake_kafka_broker: FakeKafkaBroker,
    fake_kafka_producer: FakeKafkaProducer,
) -> None:
    """Отложенное сообщение хранит ключ и содержимое как есть, а откуда оно и почему здесь — в заголовках."""
    error = RuntimeError("boom")

    with capture_logs() as logs:
        await park_message(
            producer=fake_kafka_producer,
            group=KAFKA_GROUP,
            record=make_consumer_record(value=b"\xff", key=b"user-1", partition=2, offset=7),
            error=error,
        )

    [parked] = fake_kafka_broker.stored(KAFKA_DEAD_LETTERS)
    assert (parked.key, parked.value) == (b"user-1", b"\xff")
    assert dict(parked.headers) == {
        "source_topic": KAFKA_TOPIC.encode(),
        "source_partition": b"2",
        "source_offset": b"7",
        "error": b"RuntimeError('boom')",
    }
    assert logs == [
        {
            "event": "kafka.message.parked",
            "group": KAFKA_GROUP,
            "topic": KAFKA_TOPIC,
            "partition": 2,
            "offset": 7,
            "exc_info": error,
            "log_level": "error",
        }
    ]


@pytest.mark.parametrize(("parked_count", "log_level"), [(0, "info"), (2, "warning")])
async def test_report_parked_messages_logs_count(
    kafka_settings: KafkaSettings,
    fake_kafka_broker: FakeKafkaBroker,
    parked_count: int,
    log_level: str,
) -> None:
    """Число отложенных сообщений пишется в лог, ненулевое — предупреждением."""
    for _ in range(parked_count):
        await fake_kafka_broker.append(topic=KAFKA_DEAD_LETTERS, value=b"parked")

    with capture_logs() as logs:
        await report_parked_messages(settings=kafka_settings, group=KAFKA_GROUP)

    assert logs == [
        {
            "event": "kafka.dead_letters.counted",
            "group": KAFKA_GROUP,
            "count": parked_count,
            "log_level": log_level,
        }
    ]


async def test_redrive_parked_messages_handles_and_removes_them(
    kafka_settings: KafkaSettings,
    fake_kafka_broker: FakeKafkaBroker,
    fake_kafka_producer: FakeKafkaProducer,
) -> None:
    """Сообщение получает обработчик своего исходного топика, после чего его в отложенных нет."""
    handled: list[tuple[str, str]] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.append((KAFKA_TOPIC, message))

    async def _handle_other(message: str, _registry: ComponentRegistry) -> None:
        handled.append(("test.other", message))

    for topic, value in ((KAFKA_TOPIC, b"first"), ("test.other", b"second")):
        await park_message(
            producer=fake_kafka_producer,
            group=KAFKA_GROUP,
            record=make_consumer_record(topic=topic, value=value),
            error=RuntimeError("boom"),
        )

    await redrive_parked_messages(
        settings=kafka_settings,
        producer=fake_kafka_producer,
        group=KAFKA_GROUP,
        subscriptions=(
            KafkaSubscription(topic=KAFKA_TOPIC, parse=bytes.decode, handle=_handle),
            KafkaSubscription(topic="test.other", parse=bytes.decode, handle=_handle_other),
        ),
        registry=ComponentRegistry(),
    )

    assert handled == [(KAFKA_TOPIC, "first"), ("test.other", "second")]
    assert fake_kafka_broker.stored(KAFKA_DEAD_LETTERS) == ()
    assert fake_kafka_broker.stored(KAFKA_TOPIC) == ()


async def test_redrive_parked_messages_repeated_failure_parks_message_again(
    kafka_settings: KafkaSettings,
    fake_kafka_broker: FakeKafkaBroker,
    fake_kafka_producer: FakeKafkaProducer,
) -> None:
    """Снова не вышло — сообщение отложено с прежним источником и новой причиной; за один запуск берётся один раз."""
    attempts: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        attempts.append(message)
        if message == "bad":
            raise RuntimeError("second")

    for value, offset in ((b"bad", 7), (b"good", 8)):
        await park_message(
            producer=fake_kafka_producer,
            group=KAFKA_GROUP,
            record=make_consumer_record(value=value, partition=2, offset=offset),
            error=RuntimeError("first"),
        )

    await redrive_parked_messages(
        settings=kafka_settings,
        producer=fake_kafka_producer,
        group=KAFKA_GROUP,
        subscriptions=(KafkaSubscription(topic=KAFKA_TOPIC, parse=bytes.decode, handle=_handle),),
        registry=ComponentRegistry(),
    )

    assert attempts == ["bad", "good"]
    [parked] = fake_kafka_broker.stored(KAFKA_DEAD_LETTERS)
    assert parked.value == b"bad"
    assert dict(parked.headers) == {
        "source_topic": KAFKA_TOPIC.encode(),
        "source_partition": b"2",
        "source_offset": b"7",
        "error": b"RuntimeError('second')",
    }


async def test_redrive_parked_messages_unknown_topic_keeps_message_parked(
    kafka_settings: KafkaSettings,
    fake_kafka_broker: FakeKafkaBroker,
    fake_kafka_producer: FakeKafkaProducer,
) -> None:
    """Группа больше не читает исходный топик — сообщение остаётся отложенным, а не теряется."""
    await park_message(
        producer=fake_kafka_producer,
        group=KAFKA_GROUP,
        record=make_consumer_record(topic="test.gone", value=b"orphan"),
        error=RuntimeError("boom"),
    )

    await redrive_parked_messages(
        settings=kafka_settings,
        producer=fake_kafka_producer,
        group=KAFKA_GROUP,
        subscriptions=(),
        registry=ComponentRegistry(),
    )

    [parked] = fake_kafka_broker.stored(KAFKA_DEAD_LETTERS)
    assert parked.value == b"orphan"
    assert dict(parked.headers)["source_topic"] == b"test.gone"


async def test_redrive_parked_messages_unavailable_database_stops_and_keeps_the_rest(
    kafka_settings: KafkaSettings,
    fake_kafka_broker: FakeKafkaBroker,
    fake_kafka_producer: FakeKafkaProducer,
) -> None:
    """База недоступна — команда падает, а необработанные сообщения остаются отложенными без новой причины."""

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        if message == "second":
            raise make_database_unavailable_error()

    for value in (b"first", b"second", b"third"):
        await park_message(
            producer=fake_kafka_producer,
            group=KAFKA_GROUP,
            record=make_consumer_record(value=value),
            error=RuntimeError("boom"),
        )

    with pytest.raises(OperationalError):
        await redrive_parked_messages(
            settings=kafka_settings,
            producer=fake_kafka_producer,
            group=KAFKA_GROUP,
            subscriptions=(KafkaSubscription(topic=KAFKA_TOPIC, parse=bytes.decode, handle=_handle),),
            registry=ComponentRegistry(),
        )

    parked = fake_kafka_broker.stored(KAFKA_DEAD_LETTERS)
    assert [record.value for record in parked] == [b"second", b"third"]
    assert {dict(record.headers)["error"] for record in parked} == {b"RuntimeError('boom')"}
