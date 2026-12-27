import asyncio
import time
from collections.abc import Awaitable, Callable

import pytest
from aiokafka import TopicPartition
from aiokafka.errors import CommitFailedError, GroupAuthorizationFailedError, KafkaTimeoutError
from structlog.testing import capture_logs

from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.consumer import KafkaGroupConsumer
from app.shared.infra.kafka.exceptions import KafkaPollingStoppedError
from tests.builders import KAFKA_DEAD_LETTERS, KAFKA_TOPIC, make_database_unavailable_error
from tests.fakes import FakeKafkaBroker

type MakeGroupConsumer = Callable[..., KafkaGroupConsumer]
type RunUntilRead = Callable[[KafkaGroupConsumer], Awaitable[None]]


async def test_run_handles_partition_messages_in_order_and_commits_them(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
) -> None:
    """Обработчик получает разобранные сообщения по порядку; отмечено место после последнего."""
    handled: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.append(message)

    for value in (b"first", b"second", b"third"):
        await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=value)

    await run_until_read(make_group_consumer(handle=_handle))

    assert handled == ["first", "second", "third"]
    assert fake_kafka_broker.committed_offsets == {TopicPartition(KAFKA_TOPIC, 0): 3}


async def test_run_stuck_partition_does_not_hold_others(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
) -> None:
    """Пока одна партиция ждёт свой обработчик, сообщения другой обрабатываются."""
    is_next_handled = asyncio.Event()

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        if message == "stuck":
            await asyncio.Event().wait()

        is_next_handled.set()

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"stuck", partition=0)
    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"next", partition=1)

    run_task = asyncio.create_task(make_group_consumer(handle=_handle).run())
    await is_next_handled.wait()
    run_task.cancel()
    await asyncio.wait((run_task,))

    assert TopicPartition(KAFKA_TOPIC, 0) not in fake_kafka_broker.committed_offsets


async def test_run_empty_message_is_committed_without_handling(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
) -> None:
    """Пустое сообщение значит «данных по ключу больше нет»: его не разбирают и не откладывают."""
    handled: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.append(message)

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=None)

    await run_until_read(make_group_consumer(handle=_handle))

    assert handled == []
    assert fake_kafka_broker.stored(KAFKA_DEAD_LETTERS) == ()


async def test_run_unparsable_message_is_parked_without_retries(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
    recorded_pauses: list[float],
) -> None:
    """Сообщение, которое не разбирается, откладывается сразу, а следующее обрабатывается."""
    handled: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.append(message)

    for value in (b"\xff", b"next"):
        await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=value)

    await run_until_read(make_group_consumer(handle=_handle))

    assert [record.value for record in fake_kafka_broker.stored(KAFKA_DEAD_LETTERS)] == [b"\xff"]
    assert handled == ["next"]
    assert recorded_pauses == []


async def test_run_failing_handler_is_retried_then_message_is_parked(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
    recorded_pauses: list[float],
) -> None:
    """Сбой обработчика: пять попыток с растущей паузой, потом сообщение отложено, а следующее обработано."""
    attempts: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        attempts.append(message)
        if message == "bad":
            raise RuntimeError("boom")

    for value in (b"bad", b"next"):
        await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=value)

    await run_until_read(make_group_consumer(handle=_handle))

    assert attempts == ["bad"] * 5 + ["next"]
    assert recorded_pauses == [4, 8, 16, 32]
    [parked] = fake_kafka_broker.stored(KAFKA_DEAD_LETTERS)
    assert parked.value == b"bad"
    assert dict(parked.headers)["error"] == b"RuntimeError('boom')"


async def test_run_handler_recovers_message_is_not_parked(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
    recorded_pauses: list[float],
) -> None:
    """Повтор удался — сообщение прочитано и не отложено."""
    attempts: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        attempts.append(message)
        if len(attempts) == 1:
            raise RuntimeError("boom")

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"flaky")

    await run_until_read(make_group_consumer(handle=_handle))

    assert attempts == ["flaky", "flaky"]
    assert recorded_pauses == [4]
    assert fake_kafka_broker.stored(KAFKA_DEAD_LETTERS) == ()


async def test_run_unavailable_database_is_waited_for_without_limit(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
    recorded_pauses: list[float],
) -> None:
    """Недоступность базы попыток не тратит: пауза растёт до 30 секунд, сообщение не откладывается."""
    attempt_count = 0

    async def _handle(_message: str, _registry: ComponentRegistry) -> None:
        nonlocal attempt_count
        attempt_count += 1
        if attempt_count <= 7:
            raise make_database_unavailable_error()

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"waiting")

    await run_until_read(make_group_consumer(handle=_handle))

    assert attempt_count == 8
    assert recorded_pauses == [1, 2, 4, 8, 16, 30, 30]
    assert fake_kafka_broker.stored(KAFKA_DEAD_LETTERS) == ()


async def test_run_hung_handler_is_interrupted_and_message_is_parked(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Зависший обработчик не держит партицию вечно: его обрывает потолок времени."""
    original_timeout = asyncio.timeout
    # Секунды кода — миллисекунды теста.
    monkeypatch.setattr(asyncio, "timeout", lambda seconds: original_timeout(seconds / 1000))

    async def _handle(_message: str, _registry: ComponentRegistry) -> None:
        await asyncio.Event().wait()

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"stuck")

    await run_until_read(make_group_consumer(handle=_handle, retry_pauses_seconds=()))

    [parked] = fake_kafka_broker.stored(KAFKA_DEAD_LETTERS)
    assert dict(parked.headers)["error"] == b"TimeoutError()"


async def test_run_rejected_parking_fails_without_commit(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
) -> None:
    """Отложить не удалось — сообщение не отмечено прочитанным и придёт снова."""
    fake_kafka_broker.send_error = KafkaTimeoutError()

    async def _handle(_message: str, _registry: ComponentRegistry) -> None:
        raise RuntimeError("boom")

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"bad")

    with pytest.RaisesGroup(KafkaTimeoutError):
        await run_until_read(make_group_consumer(handle=_handle, retry_pauses_seconds=()))

    assert fake_kafka_broker.committed_offsets == {}


async def test_run_cancelled_stop_does_not_hide_failure(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
) -> None:
    """``stop()`` лежащей Kafka бросает ``CancelledError``, но наружу выходит исходный сбой."""
    fake_kafka_broker.commit_error = KafkaTimeoutError()
    fake_kafka_broker.stop_error = asyncio.CancelledError()

    async def _handle(_message: str, _registry: ComponentRegistry) -> None: ...

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"message")

    with pytest.RaisesGroup(KafkaTimeoutError):
        await run_until_read(make_group_consumer(handle=_handle))


@pytest.mark.parametrize("last_response_at_ms", [None, 1])
async def test_run_silent_broker_raises_polling_stopped(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    last_response_at_ms: int | None,
) -> None:
    """Брокер давно или ни разу не ответил — читатель падает, а не ждёт вечно."""
    fake_kafka_broker.last_response_at_ms = last_response_at_ms

    async def _handle(_message: str, _registry: ComponentRegistry) -> None: ...

    with pytest.RaisesGroup(KafkaPollingStoppedError):
        await make_group_consumer(handle=_handle, stalled_after_seconds=0.01).run()


async def test_run_idle_topic_keeps_waiting(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
) -> None:
    """Новых сообщений нет, но брокер отвечает — читатель ждёт дальше и обрабатывает пришедшее позже."""
    # Ответ «из будущего» не устаревает, сколько бы ни длился тест.
    fake_kafka_broker.last_response_at_ms = int((time.time() + 60) * 1000)
    handled: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.append(message)

    async def _append_after_silence() -> None:
        await fake_kafka_broker.wait_until_polled(3)
        await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"late")

    await asyncio.gather(
        run_until_read(make_group_consumer(handle=_handle, stalled_after_seconds=0.01)),
        _append_after_silence(),
    )

    assert handled == ["late"]


async def test_run_revoked_partition_interrupts_handler_and_message_comes_again(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
) -> None:
    """Партицию забрали посреди обработки: обработчик прерван без отметки. Вернули — сообщение пришло снова."""
    is_handling = asyncio.Event()
    attempts: list[str] = []
    interrupted: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        attempts.append(message)
        if len(attempts) > 1:
            return

        is_handling.set()
        try:
            await asyncio.Event().wait()
        finally:
            interrupted.append(message)

    await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=b"message")
    read_task = asyncio.ensure_future(run_until_read(make_group_consumer(handle=_handle)))
    await is_handling.wait()

    await fake_kafka_broker.rebalance([])

    assert interrupted == ["message"]
    assert fake_kafka_broker.committed_offsets == {}

    await fake_kafka_broker.rebalance([TopicPartition(KAFKA_TOPIC, 0)])
    await read_task

    assert attempts == ["message", "message"]


async def test_run_rejected_commit_is_logged_and_reading_goes_on(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
    run_until_read: RunUntilRead,
) -> None:
    """Kafka исключила процесс из группы и не приняла отметку: в логе предупреждение, чтение продолжается."""

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        fake_kafka_broker.commit_error = CommitFailedError() if message == "rejected" else None

    for value in (b"rejected", b"next"):
        await fake_kafka_broker.append(topic=KAFKA_TOPIC, value=value)

    with capture_logs() as logs:
        await run_until_read(make_group_consumer(handle=_handle))

    assert [(entry["event"], entry["log_level"], entry["offset"]) for entry in logs] == [
        ("kafka.message.commit_rejected", "warning", 0),
        ("kafka.message.read", "info", 1),
    ]


async def test_run_failed_group_without_partitions_raises(
    fake_kafka_broker: FakeKafkaBroker,
    make_group_consumer: MakeGroupConsumer,
) -> None:
    """Группа сломалась, когда партиций у процесса нет и сообщений никто не ждёт: читатель падает, а не виснет."""

    async def _handle(_message: str, _registry: ComponentRegistry) -> None: ...

    run_task = asyncio.create_task(make_group_consumer(handle=_handle).run())
    await fake_kafka_broker.wait_until_polled(1)
    await fake_kafka_broker.rebalance([])

    await fake_kafka_broker.fail_group(GroupAuthorizationFailedError())

    with pytest.RaisesGroup(GroupAuthorizationFailedError):
        await run_task
