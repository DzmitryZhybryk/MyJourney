"""
Kafka в памяти: брокер с журналом сообщений и клиенты aiokafka поверх него.

Клиенты наследуют настоящие, поэтому ``ty`` принимает их там, где ждут ``aiokafka``. Метод, которого у фейка нет,
падает: настоящий конструктор не вызван, и клиент ни к чему не подключается.
"""

import asyncio
from collections import defaultdict
from collections.abc import Mapping, Sequence

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, ConsumerRebalanceListener, ConsumerRecord, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient, RecordsToDelete


class FakeKafkaBroker:
    """
    Журнал сообщений по партициям и отметки о прочтении; один на всех клиентов теста.

    Поведение задаёт тест: ``send_error``, ``commit_error`` и ``stop_error`` поднимаются вместо операции,
    ``last_response_at_ms`` — когда брокер последний раз ответил читателю. ``subscriber`` — читатель, который
    подписан на топики группой: ему тест меняет партиции.
    """

    def __init__(self) -> None:
        self.committed_offsets: dict[TopicPartition, int] = {}
        self.poll_count = 0
        self.send_error: Exception | None = None
        self.commit_error: Exception | None = None
        self.stop_error: BaseException | None = None
        self.last_response_at_ms: int | None = None
        self.subscriber: FakeKafkaConsumer | None = None
        self._group_error: Exception | None = None
        self._logs: defaultdict[TopicPartition, list[ConsumerRecord[bytes, bytes]]] = defaultdict(list)
        self._begin_offsets: defaultdict[TopicPartition, int] = defaultdict(int)
        self._changed = asyncio.Condition()

    async def append(
        self,
        *,
        topic: str,
        value: bytes | None,
        key: bytes | None = b"key",
        partition: int = 0,
        headers: Sequence[tuple[str, bytes]] = (),
    ) -> None:
        """Дописывает сообщение в конец партиции, минуя отправителя: так его видит читатель."""
        topic_partition = TopicPartition(topic, partition)
        record = ConsumerRecord(
            topic=topic,
            partition=partition,
            offset=self.end_offset(topic_partition),
            timestamp=0,
            timestamp_type=0,
            key=key,
            value=value,
            checksum=None,
            serialized_key_size=len(key or b""),
            serialized_value_size=len(value or b""),
            headers=headers,
        )
        self._logs[topic_partition].append(record)
        await self.notify()

    async def notify(self) -> None:
        """Будит всех, кто ждёт изменений: читателей и сам тест."""
        async with self._changed:
            self._changed.notify_all()

    async def rebalance(self, partitions: Sequence[TopicPartition]) -> None:
        """Перераспределяет партиции группы: у подписанного читателя остаются только ``partitions``."""
        assert self.subscriber is not None
        await self.subscriber.rebalance(partitions)

    async def fail_group(self, error: Exception) -> None:
        """Роняет группу: как в aiokafka, сбой получают только те, кто ждёт сообщение."""
        self._group_error = error
        await self.notify()

    async def wait_for_group_error(self) -> Exception:
        async with self._changed:
            await self._changed.wait_for(lambda: self._group_error is not None)

        assert self._group_error is not None
        return self._group_error

    async def wait_for_record(self, *, topic_partition: TopicPartition, offset: int) -> ConsumerRecord[bytes, bytes]:
        async with self._changed:
            self.poll_count += 1
            self._changed.notify_all()
            await self._changed.wait_for(
                lambda: self._group_error is not None or offset < self.end_offset(topic_partition)
            )

        if self._group_error is not None:
            raise self._group_error

        return self._logs[topic_partition][offset]

    async def wait_until_polled(self, count: int) -> None:
        """Ждёт, пока за сообщением не обратятся ``count`` раз: каждый раз после первого — тишина дольше порога."""
        async with self._changed:
            await self._changed.wait_for(lambda: self.poll_count >= count)

    async def wait_until_read(self, topic: str) -> None:
        """Ждёт, пока все сообщения топика отмечены прочитанными."""
        async with self._changed:
            await self._changed.wait_for(
                lambda: all(
                    self.committed_offsets.get(TopicPartition(topic, partition))
                    == self.end_offset(TopicPartition(topic, partition))
                    for partition in self.partitions(topic)
                )
            )

    def partitions(self, topic: str) -> set[int]:
        return {
            topic_partition.partition for topic_partition in tuple(self._logs) if topic_partition.topic == topic
        } or {0}

    def begin_offset(self, topic_partition: TopicPartition) -> int:
        return self._begin_offsets[topic_partition]

    def end_offset(self, topic_partition: TopicPartition) -> int:
        return len(self._logs[topic_partition])

    def delete_before(self, *, topic_partition: TopicPartition, offset: int) -> None:
        self._begin_offsets[topic_partition] = offset

    def stored(self, topic: str) -> tuple[ConsumerRecord[bytes, bytes], ...]:
        """Неудалённые сообщения первой партиции топика."""
        topic_partition = TopicPartition(topic, 0)
        return tuple(self._logs[topic_partition][self.begin_offset(topic_partition) :])


class FakeKafkaProducer(AIOKafkaProducer):
    def __init__(self, broker: FakeKafkaBroker) -> None:
        self._broker = broker

    async def send_and_wait(
        self,
        topic: str,
        value: bytes | None = None,
        key: bytes | None = None,
        partition: int | None = None,
        timestamp_ms: int | None = None,
        headers: Sequence[tuple[str, bytes]] | None = None,
    ) -> None:
        if self._broker.send_error is not None:
            raise self._broker.send_error

        await self._broker.append(topic=topic, value=value, key=key, partition=partition or 0, headers=headers or ())


class FakeKafkaConsumer(AIOKafkaConsumer):
    """
    Читатель: место чтения — отметка группы, без неё начало или конец партиции, как решает ``auto_offset_reset``.

    Подписанный через ``subscribe`` получает партиции топиков на старте и дальше так, как их делит тест.
    """

    def __init__(self, broker: FakeKafkaBroker, *, auto_offset_reset: str = "latest", **_options: object) -> None:
        self._broker = broker
        self._is_from_beginning = auto_offset_reset == "earliest"
        self._topics: tuple[str, ...] = ()
        self._listener: ConsumerRebalanceListener | None = None
        self._positions: dict[TopicPartition, int] = {}

    def subscribe(
        self,
        topics: Sequence[str] = (),
        pattern: str | None = None,
        listener: ConsumerRebalanceListener | None = None,
    ) -> None:
        self._topics = tuple(topics)
        self._listener = listener
        self._broker.subscriber = self

    async def start(self) -> None:
        if self._topics:
            await self.rebalance(
                [
                    TopicPartition(topic, partition)
                    for topic in self._topics
                    for partition in self._broker.partitions(topic)
                ]
            )

    async def stop(self) -> None:
        if self._broker.stop_error is not None:
            raise self._broker.stop_error

    async def rebalance(self, partitions: Sequence[TopicPartition]) -> None:
        """Забирает у читателя все партиции и отдаёт новые; слушателя зовёт в том же порядке, что aiokafka."""
        assert self._listener is not None
        await self._listener.on_partitions_revoked(frozenset(self._positions))
        self.assign(partitions)
        await self._listener.on_partitions_assigned(frozenset(partitions))

    def assign(self, partitions: Sequence[TopicPartition]) -> None:
        self._positions = {
            topic_partition: self._broker.committed_offsets.get(
                topic_partition,
                self._broker.begin_offset(topic_partition)
                if self._is_from_beginning
                else self._broker.end_offset(topic_partition),
            )
            for topic_partition in partitions
        }

    def partitions_for_topic(self, topic: str) -> set[int]:
        return self._broker.partitions(topic)

    async def getone(self, *partitions: TopicPartition) -> ConsumerRecord[bytes, bytes]:
        [topic_partition] = partitions
        if topic_partition not in self._positions:
            raise await self._broker.wait_for_group_error()

        record = await self._broker.wait_for_record(
            topic_partition=topic_partition,
            offset=self._positions[topic_partition],
        )
        self._positions[topic_partition] += 1
        return record

    async def commit(self, offsets: Mapping[TopicPartition, int] | None = None) -> None:
        if self._broker.commit_error is not None:
            raise self._broker.commit_error

        self._broker.committed_offsets.update(offsets or self._positions)
        await self._broker.notify()

    def last_poll_timestamp(self, partition: TopicPartition) -> int | None:
        return self._broker.last_response_at_ms

    async def seek_to_beginning(self, *partitions: TopicPartition) -> None:
        for topic_partition in partitions:
            self._positions[topic_partition] = self._broker.begin_offset(topic_partition)

    async def position(self, partition: TopicPartition) -> int:
        return self._positions[partition]

    async def beginning_offsets(self, partitions: Sequence[TopicPartition]) -> dict[TopicPartition, int]:
        return {topic_partition: self._broker.begin_offset(topic_partition) for topic_partition in partitions}

    async def end_offsets(self, partitions: Sequence[TopicPartition]) -> dict[TopicPartition, int]:
        return {topic_partition: self._broker.end_offset(topic_partition) for topic_partition in partitions}


class FakeKafkaAdminClient(AIOKafkaAdminClient):
    def __init__(self, broker: FakeKafkaBroker, **_options: object) -> None:
        self._broker = broker

    async def start(self) -> None:
        """Подключаться не к чему."""

    async def close(self) -> None:
        """Закрывать нечего."""

    async def delete_records(
        self,
        records_to_delete: dict[TopicPartition, RecordsToDelete],
        timeout_ms: int | None = None,
    ) -> dict[TopicPartition, int]:
        for topic_partition, records in records_to_delete.items():
            self._broker.delete_before(topic_partition=topic_partition, offset=records.before_offset)

        return {topic_partition: records.before_offset for topic_partition, records in records_to_delete.items()}
