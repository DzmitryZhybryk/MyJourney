"""
Реакции на сбои проверяет ``unit/shared/infra/kafka/test_consumer.py``; здесь — то, что решает брокер: откуда группа
читает, что приходит снова и как партиции переходят между участниками.
"""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager

from aiokafka import AIOKafkaProducer

from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.consumer import KafkaGroupConsumer

type MakeGroupConsumer = Callable[..., KafkaGroupConsumer]
type Running = Callable[[KafkaGroupConsumer], AbstractAsyncContextManager[None]]


async def test_run_new_group_reads_earlier_messages_of_key_in_order(
    kafka_producer: AIOKafkaProducer,
    kafka_topic: str,
    make_group_consumer: MakeGroupConsumer,
    running: Running,
) -> None:
    """Новая группа читает топик с начала: события, отправленные до её первого старта, приходят по порядку."""
    handled: asyncio.Queue[str] = asyncio.Queue()

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.put_nowait(message)

    for value in (b"first", b"second", b"third"):
        await kafka_producer.send_and_wait(topic=kafka_topic, key=b"user-1", value=value)

    async with running(make_group_consumer(handle=_handle)):
        received = [await handled.get() for _ in range(3)]

    assert received == ["first", "second", "third"]


async def test_run_restarted_consumer_continues_after_committed_message(
    kafka_producer: AIOKafkaProducer,
    kafka_topic: str,
    make_group_consumer: MakeGroupConsumer,
    running: Running,
    wait_until_committed: Callable[[int], Awaitable[None]],
) -> None:
    """После перезапуска обработанное сообщение не приходит снова, чтение продолжается со следующего."""
    handled: list[str] = []

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.append(message)

    for committed_count, value in enumerate((b"before", b"after"), start=1):
        await kafka_producer.send_and_wait(topic=kafka_topic, key=b"user-1", value=value)
        async with running(make_group_consumer(handle=_handle)):
            await wait_until_committed(committed_count)

    assert handled == ["before", "after"]


async def test_run_stopped_while_handling_message_comes_again(
    kafka_producer: AIOKafkaProducer,
    kafka_topic: str,
    make_group_consumer: MakeGroupConsumer,
    running: Running,
) -> None:
    """Процесс остановлен посреди обработки — сообщение достаётся следующему запуску."""
    is_handling = asyncio.Event()
    handled: asyncio.Queue[str] = asyncio.Queue()

    async def _handle_forever(_message: str, _registry: ComponentRegistry) -> None:
        is_handling.set()
        await asyncio.Event().wait()

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.put_nowait(message)

    await kafka_producer.send_and_wait(topic=kafka_topic, key=b"user-1", value=b"interrupted")
    async with running(make_group_consumer(handle=_handle_forever)):
        await is_handling.wait()

    async with running(make_group_consumer(handle=_handle)):
        assert await handled.get() == "interrupted"


async def test_run_second_member_joins_and_leaves_without_losses(
    kafka_producer: AIOKafkaProducer,
    kafka_topic: str,
    make_group_consumer: MakeGroupConsumer,
    running: Running,
) -> None:
    """Второй процесс группы забирает часть партиций и возвращает их, когда уходит; ни одно сообщение не потеряно."""
    sent: set[str] = set()
    received: set[str] = set()
    handled: asyncio.Queue[str] = asyncio.Queue()
    is_second_handling = asyncio.Event()

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        handled.put_nowait(message)

    async def _handle_as_second(message: str, _registry: ComponentRegistry) -> None:
        handled.put_nowait(message)
        is_second_handling.set()

    async def _send_next() -> None:
        message = str(len(sent))
        sent.add(message)
        await kafka_producer.send_and_wait(topic=kafka_topic, key=message.encode(), value=message.encode())

    async with running(make_group_consumer(handle=_handle)):
        async with running(make_group_consumer(handle=_handle_as_second)):
            while not is_second_handling.is_set():
                await _send_next()
                await asyncio.sleep(0.01)

        for _ in range(30):
            await _send_next()

        # Потерянное сообщение не придёт никогда: тест упадёт по времени.
        while received != sent:
            received.add(await handled.get())


async def test_run_second_member_joins_while_first_is_handling_and_both_go_on(
    kafka_producer: AIOKafkaProducer,
    kafka_topic: str,
    make_group_consumer: MakeGroupConsumer,
    running: Running,
    wait_until_committed: Callable[[int], Awaitable[None]],
) -> None:
    """Второй процесс вошёл, пока первый занят всеми партициями: оба работают дальше, все сообщения прочитаны."""
    started: list[str] = []
    is_first_busy = asyncio.Event()
    is_second_handling = asyncio.Event()

    async def _handle(message: str, _registry: ComponentRegistry) -> None:
        started.append(message)
        if len(started) == 3:
            is_first_busy.set()

        # Без отмены обработчик дождался бы второго и отметил сообщение партиции, которую уже отдали.
        if len(started) <= 3:
            await is_second_handling.wait()

    async def _handle_as_second(_message: str, _registry: ComponentRegistry) -> None:
        is_second_handling.set()

    for partition in range(3):
        await kafka_producer.send_and_wait(topic=kafka_topic, key=b"user-1", value=b"message", partition=partition)

    async with running(make_group_consumer(handle=_handle)):
        await is_first_busy.wait()
        async with running(make_group_consumer(handle=_handle_as_second)):
            await wait_until_committed(3)

    assert is_second_handling.is_set()
    assert len(started) > 3
