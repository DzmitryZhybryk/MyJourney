import dataclasses
import logging
from collections.abc import Sequence
from typing import Any, cast

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, ConsumerRecord, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient, RecordsToDelete

from app.shared.infra.db.postgres.failures import is_database_unavailable
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.subscription import KafkaSubscription
from app.shared.infra.kafka.topic import KafkaTopic
from app.shared.logging import get_logger
from app.shared.settings import KafkaSettings

logger = get_logger(__name__)


async def park_message(
    *,
    producer: AIOKafkaProducer,
    group: str,
    record: ConsumerRecord[bytes, bytes],
    error: Exception,
) -> None:
    """
    Откладывает сообщение, с которым группа не справилась, в её топик отложенных.

    Scenarios:
        - сообщение не разбирается или попытки обработать его закончились
        - возвращённое сообщение снова не обработалось

    Args:
        producer: Отправка в Kafka
        group: Группа, которая читала сообщение
        record: Сообщение, как его отдала Kafka
        error: Последний сбой

    Raises:
        KafkaError: Kafka не подтвердила запись; сообщение нельзя отмечать прочитанным
    """
    await producer.send_and_wait(
        topic=KafkaTopic.dead_letters(group).name,
        key=record.key,
        value=record.value,
        headers=[
            ("source_topic", record.topic.encode()),
            ("source_partition", str(record.partition).encode()),
            ("source_offset", str(record.offset).encode()),
            ("error", repr(error).encode()),
        ],
    )
    logger.error(
        "kafka.message.parked",
        group=group,
        topic=record.topic,
        partition=record.partition,
        offset=record.offset,
        exc_info=error,
    )


async def report_parked_messages(*, settings: KafkaSettings, group: str) -> None:
    """
    Пишет в лог, сколько сообщений группы отложено; если они есть — предупреждением.

    Scenarios:
        - старт процесса событий: напоминание о сообщениях, которые ждут возврата
        - итог возврата отложенных сообщений

    Args:
        settings: Подключение к Kafka
        group: Имя группы

    Raises:
        KafkaError: Kafka недоступна
    """
    topic_partition = TopicPartition(KafkaTopic.dead_letters(group).name, 0)
    consumer = AIOKafkaConsumer(**settings.kafka_connection_kwargs)
    try:
        await consumer.start()
        begin_offset = (await consumer.beginning_offsets([topic_partition]))[topic_partition]
        end_offset = (await consumer.end_offsets([topic_partition]))[topic_partition]
    finally:
        await consumer.stop()

    parked_count = end_offset - begin_offset
    logger.log(
        logging.WARNING if parked_count else logging.INFO,
        "kafka.dead_letters.counted",
        group=group,
        count=parked_count,
    )


async def redrive_parked_messages(
    *,
    settings: KafkaSettings,
    producer: AIOKafkaProducer,
    group: str,
    subscriptions: Sequence[KafkaSubscription[Any]],
    registry: ComponentRegistry,
) -> None:
    """
    Обрабатывает отложенные сообщения группы ещё раз; что снова не вышло, откладывает заново.

    Сообщение получает обработчик группы, а не исходный топик: там старый снимок стал бы последним по своему
    ключу, и compaction удалила бы более новый.

    Scenarios:
        - причина сбоя устранена, оператор возвращает отложенные сообщения в обработку

    Args:
        settings: Подключение к Kafka
        producer: Отправка в Kafka
        group: Группа, чьи сообщения возвращаются
        subscriptions: Подписки этой группы
        registry: Компоненты процесса для обработчиков

    Raises:
        DBAPIError: База недоступна; необработанные сообщения остались отложенными
        KafkaError: Kafka недоступна
    """
    topic_partition = TopicPartition(KafkaTopic.dead_letters(group).name, 0)
    subscription_by_topic = {subscription.topic: subscription for subscription in subscriptions}
    consumer = AIOKafkaConsumer(**settings.kafka_connection_kwargs)
    admin_client = AIOKafkaAdminClient(**settings.kafka_connection_kwargs)
    try:
        await consumer.start()
        await admin_client.start()

        consumer.assign([topic_partition])
        await consumer.seek_to_beginning(topic_partition)
        # Отложенное заново встаёт в конец топика: без границы команда брала бы его бесконечно.
        end_offset = (await consumer.end_offsets([topic_partition]))[topic_partition]
        while await consumer.position(topic_partition) < end_offset:
            parked_record = await consumer.getone(topic_partition)
            headers = dict(parked_record.headers)
            record = dataclasses.replace(
                parked_record,
                topic=headers["source_topic"].decode(),
                partition=int(headers["source_partition"]),
                offset=int(headers["source_offset"]),
            )
            try:
                subscription = subscription_by_topic[record.topic]
                await subscription.handle(subscription.parse(cast("bytes", record.value)), registry)
            except Exception as exc:
                if is_database_unavailable(exc):
                    raise

                await park_message(producer=producer, group=group, record=record, error=exc)
            else:
                logger.info(
                    "kafka.message.redriven",
                    group=group,
                    topic=record.topic,
                    partition=record.partition,
                    offset=record.offset,
                )

            await admin_client.delete_records(
                {topic_partition: RecordsToDelete(before_offset=parked_record.offset + 1)},
            )
    finally:
        await admin_client.close()
        await consumer.stop()
