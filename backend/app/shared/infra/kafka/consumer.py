import asyncio
import contextlib
import time
from collections.abc import Collection, Sequence
from typing import Any, NoReturn

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, ConsumerRebalanceListener, ConsumerRecord, TopicPartition
from aiokafka.errors import CommitFailedError

from app.shared.infra.db.postgres.failures import is_database_unavailable
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.dead_letters import park_message
from app.shared.infra.kafka.exceptions import KafkaPollingStoppedError
from app.shared.infra.kafka.subscription import KafkaSubscription
from app.shared.logging import get_logger
from app.shared.settings import KafkaSettings

logger = get_logger(__name__)


class KafkaGroupConsumer(ConsumerRebalanceListener):
    """
    Читает топики одной группы: сообщения партиции — по порядку, разные партиции — независимо друг от друга.

    Партиции между процессами группы делит Kafka. Получив партицию, процесс запускает для неё корутину; отдавая,
    отменяет корутину вместе с обработчиком, и прерванное сообщение достаётся новому владельцу.

    Сообщение отмечается прочитанным после обработки и приходит повторно, если до отметки не дошло: обработчик
    обязан пережить повтор.
    """

    def __init__(
        self,
        *,
        settings: KafkaSettings,
        group: str,
        subscriptions: Sequence[KafkaSubscription[Any]],
        registry: ComponentRegistry,
        producer: AIOKafkaProducer,
        retry_pauses_seconds: Sequence[float] = (4, 8, 16, 32),
        stalled_after_seconds: float = 300,
    ) -> None:
        self._group = group
        self._subscription_by_topic = {subscription.topic: subscription for subscription in subscriptions}
        self._registry = registry
        self._producer = producer
        self._retry_pauses_seconds = retry_pauses_seconds
        self._stalled_after_seconds = stalled_after_seconds
        self._task_group = asyncio.TaskGroup()
        self._reader_by_partition: dict[TopicPartition, asyncio.Task[NoReturn]] = {}
        self._consumer = AIOKafkaConsumer(
            **settings.kafka_connection_kwargs,
            group_id=group,
            auto_offset_reset="earliest",
            enable_auto_commit=False,
            # Обработчик может ждать базу сколько угодно, а по умолчанию через 5 минут партиции у него отберут.
            max_poll_interval_ms=2**31 - 1,
        )

    async def run(self) -> None:
        """
        Читает топики группы, пока процесс не остановят.

        Scenarios:
            - работа процесса событий

        Raises:
            ExceptionGroup: Kafka недоступна при подключении, отказала группе, не приняла отложенное сообщение или
                отметку о прочтении либо давно не отвечает
        """
        self._consumer.subscribe(topics=tuple(self._subscription_by_topic), listener=self)
        try:
            async with self._task_group:
                await self._consumer.start()
                # О сбое группы aiokafka сообщает только тем, кто ждёт сообщение. Пока партиций нет, читателей нет
                # тоже, и без этого ожидания процесс молча завис бы. Такой партиции не бывает: сообщений оно не заберёт.
                await self._consumer.getone(TopicPartition(topic="", partition=-1))
        finally:
            # При недоступной Kafka stop() бросает CancelledError своей внутренней задачи. Он заслонил бы исходный
            # сбой, и для TaskGroup упавший читатель выглядел бы отменённым.
            with contextlib.suppress(asyncio.CancelledError):
                await self._consumer.stop()

    async def on_partitions_assigned(self, assigned: Collection[TopicPartition]) -> None:
        """
        Запускает чтение партиций, которые Kafka отдала этому процессу.

        Scenarios:
            - старт процесса событий
            - в группу вошёл или из неё вышел другой процесс

        Args:
            assigned: Все партиции процесса после перераспределения
        """
        for topic_partition in assigned:
            self._reader_by_partition[topic_partition] = self._task_group.create_task(
                self._read_partition(topic_partition)
            )

    async def on_partitions_revoked(self, revoked: Collection[TopicPartition]) -> None:
        """
        Останавливает чтение партиций, которые Kafka забирает у этого процесса.

        Новому владельцу партиция достаётся, только когда этот метод вернётся: сообщение не обрабатывают двое сразу.

        Scenarios:
            - в группу вошёл или из неё вышел другой процесс
            - Kafka исключила процесс из группы после обрыва связи

        Args:
            revoked: Все партиции процесса до перераспределения
        """
        readers = [self._reader_by_partition.pop(topic_partition) for topic_partition in revoked]
        for reader in readers:
            reader.cancel()

        await asyncio.gather(*readers, return_exceptions=True)

    async def _read_partition(self, topic_partition: TopicPartition) -> NoReturn:
        """
        Обрабатывает сообщения одной партиции по одному, пока Kafka её не заберёт.

        Scenarios:
            - чтение топика группой

        Args:
            topic_partition: Партиция
        """
        subscription = self._subscription_by_topic[topic_partition.topic]
        while True:
            record = await self._wait_for_record(topic_partition)
            # Пустое сообщение в топике с compaction значит «данных по этому ключу больше нет»: разбирать нечего.
            if record.value is not None:
                await self._process_message(subscription=subscription, record=record, value=record.value)

            try:
                await self._consumer.commit({topic_partition: record.offset + 1})
            except CommitFailedError:
                # Kafka уже исключила процесс из группы: сообщение придёт снова тому, кому достанется партиция.
                logger.warning(
                    "kafka.message.commit_rejected",
                    group=self._group,
                    topic=record.topic,
                    partition=record.partition,
                    offset=record.offset,
                )
            else:
                logger.info(
                    "kafka.message.read",
                    group=self._group,
                    topic=record.topic,
                    partition=record.partition,
                    offset=record.offset,
                    is_empty=record.value is None,
                )

    async def _wait_for_record(self, topic_partition: TopicPartition) -> ConsumerRecord[bytes, bytes]:
        """
        Ждёт следующее сообщение партиции сколько угодно, пока брокер отвечает хотя бы «новых нет».

        Scenarios:
            - чтение топика группой

        Args:
            topic_partition: Партиция

        Returns:
            Сообщение, как его отдала Kafka

        Raises:
            KafkaPollingStoppedError: Брокер давно не отвечает по этой партиции
        """
        while True:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(self._stalled_after_seconds):
                    return await self._consumer.getone(topic_partition)

            last_response_at = (self._consumer.last_poll_timestamp(topic_partition) or 0) / 1000
            if time.time() - last_response_at > self._stalled_after_seconds:
                raise KafkaPollingStoppedError(
                    group=self._group,
                    topic=topic_partition.topic,
                    partition=topic_partition.partition,
                )

    async def _process_message(
        self,
        *,
        subscription: KafkaSubscription[Any],
        record: ConsumerRecord[bytes, bytes],
        value: bytes,
    ) -> None:
        """
        Обрабатывает сообщение, а если не вышло — откладывает его, чтобы оно не держало следующие.

        Недоступность базы пережидает без ограничения: сообщение в ней не виновато, и следующие ждала бы та же
        участь.

        Scenarios:
            - чтение топика группой

        Args:
            subscription: Подписка на топик сообщения
            record: Сообщение, как его отдала Kafka
            value: Содержимое сообщения

        Raises:
            KafkaError: Kafka не приняла отложенное сообщение
        """
        try:
            message = subscription.parse(value)
        except Exception as exc:
            await park_message(producer=self._producer, group=self._group, record=record, error=exc)
            return

        retry_pauses = iter(self._retry_pauses_seconds)
        database_pause_seconds = 1
        while True:
            try:
                async with asyncio.timeout(30):
                    await subscription.handle(message, self._registry)
            except Exception as exc:
                if is_database_unavailable(exc):
                    pause_seconds = database_pause_seconds
                    database_pause_seconds = min(database_pause_seconds * 2, 30)
                else:
                    pause_seconds = next(retry_pauses, None)

                if pause_seconds is None:
                    await park_message(producer=self._producer, group=self._group, record=record, error=exc)
                    return

                logger.warning(
                    "kafka.message.handle_failed",
                    group=self._group,
                    topic=record.topic,
                    partition=record.partition,
                    offset=record.offset,
                    error=repr(exc),
                    retry_in_seconds=pause_seconds,
                )
                await asyncio.sleep(pause_seconds)
            else:
                return
