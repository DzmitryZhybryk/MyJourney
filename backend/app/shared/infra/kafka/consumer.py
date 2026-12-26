import asyncio
import contextlib
import time
from collections.abc import Sequence
from typing import Any, NoReturn

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, ConsumerRecord, TopicPartition

from app.shared.infra.db.postgres.failures import is_database_unavailable
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.dead_letters import park_message
from app.shared.infra.kafka.exceptions import KafkaPollingStoppedError
from app.shared.infra.kafka.subscription import KafkaSubscription
from app.shared.logging import get_logger
from app.shared.settings import KafkaSettings

logger = get_logger(__name__)


class KafkaGroupConsumer:
    """
    Читает топики одной группы: сообщения партиции — по порядку, разные партиции — независимо друг от друга.

    Сообщение отмечается прочитанным после обработки и приходит повторно, если процесс остановился между ними:
    обработчик обязан пережить повтор.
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
        self._subscriptions = subscriptions
        self._registry = registry
        self._producer = producer
        self._retry_pauses_seconds = retry_pauses_seconds
        self._stalled_after_seconds = stalled_after_seconds
        self._consumer = AIOKafkaConsumer(
            *(subscription.topic for subscription in subscriptions),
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
            KafkaError: Kafka недоступна при подключении
            ExceptionGroup: Kafka не приняла отложенное сообщение или отметку о прочтении либо давно не отвечает
        """
        try:
            await self._consumer.start()
            async with asyncio.TaskGroup() as task_group:
                for subscription in self._subscriptions:
                    for partition in self._consumer.partitions_for_topic(subscription.topic):
                        task_group.create_task(
                            self._read_partition(
                                subscription=subscription,
                                topic_partition=TopicPartition(subscription.topic, partition),
                            ),
                        )
        finally:
            # При недоступной Kafka stop() бросает CancelledError своей внутренней задачи. Он заслонил бы исходный
            # сбой, и для TaskGroup упавший читатель выглядел бы отменённым.
            with contextlib.suppress(asyncio.CancelledError):
                await self._consumer.stop()

    async def _read_partition(
        self,
        *,
        subscription: KafkaSubscription[Any],
        topic_partition: TopicPartition,
    ) -> NoReturn:
        """
        Обрабатывает сообщения одной партиции по одному; пока партицию читает другой процесс группы, ждёт.

        Scenarios:
            - чтение топика группой

        Args:
            subscription: Подписка на топик этой партиции
            topic_partition: Партиция
        """
        while True:
            record = await self._wait_for_record(topic_partition)
            # Пустое сообщение в топике с compaction значит «данных по этому ключу больше нет»: разбирать нечего.
            if record.value is not None:
                await self._process_message(subscription=subscription, record=record, value=record.value)

            await self._consumer.commit({topic_partition: record.offset + 1})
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

            if topic_partition not in self._consumer.assignment():
                continue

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
