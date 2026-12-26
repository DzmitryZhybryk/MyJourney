from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self


@dataclass(frozen=True, slots=True)
class KafkaTopic:
    """Объявление топика: имя, число партиций и настройки хранения."""

    name: str
    configs: Mapping[str, str]
    partition_count: int = 3

    @classmethod
    def compacted(cls, name: str) -> Self:
        """
        Топик снимков состояния: Kafka бессрочно хранит последнее сообщение каждого ключа, прежние удаляет.

        Сообщение без ключа такой топик не принимает.

        Scenarios:
            - событие с состоянием записи: новый подписчик читает топик с начала и получает все записи

        Args:
            name: Имя топика

        Returns:
            Объявление топика
        """
        return cls(
            name=name,
            configs={
                "cleanup.policy": "compact",
                # Сегмент, в который идёт запись, compaction не трогает, а по умолчанию он закрывается через неделю.
                "segment.ms": "86400000",
                # Брокер один: без записи на диск подтверждённое сообщение пропадёт при аварии сервера.
                "flush.messages": "1",
            },
        )

    @classmethod
    def dead_letters(cls, group: str) -> Self:
        """
        Топик сообщений, которые группа не смогла обработать: хранятся бессрочно, пока их не вернут в обработку.

        Scenarios:
            - читатель откладывает сообщение, чтобы оно не держало следующие
            - возврат отложенных сообщений в обработку

        Args:
            group: Имя группы

        Returns:
            Объявление топика
        """
        return cls(
            name=f"{group}.dlq",
            configs={"retention.ms": "-1", "flush.messages": "1"},
            partition_count=1,
        )
