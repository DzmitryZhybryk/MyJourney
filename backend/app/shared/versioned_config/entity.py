import datetime as dt
from typing import Self
from uuid import UUID

from app.shared.versioned_config.exceptions import ConfigVersionConflictError


class BaseVersionedConfigEntity[SnapshotT]:
    """
    Версия конфига домена: весь конфиг, номер версии, когда и кем записана.

    Неизменяемая: строки конфига только добавляются, поэтому правка не меняет версию, а выпускает
    следующую. ``created_by`` — аккаунт, правивший конфиг; ``None`` значит «записано развёртыванием».
    """

    def __init__(
        self,
        *,
        version: int,
        snapshot: SnapshotT,
        created_at: dt.datetime,
        created_by: UUID | None,
    ) -> None:
        self._version = version
        self._snapshot = snapshot
        self._created_at = created_at
        self._created_by = created_by

    @property
    def version(self) -> int:
        return self._version

    @property
    def snapshot(self) -> SnapshotT:
        return self._snapshot

    @property
    def created_at(self) -> dt.datetime:
        return self._created_at

    @property
    def created_by(self) -> UUID | None:
        return self._created_by

    @classmethod
    def create(cls, snapshot: SnapshotT) -> Self:
        """
        Создаёт первую версию конфига: её записывает развёртывание, а не человек.

        Scenarios:
            - начальное значение конфига домена при развёртывании

        Args:
            snapshot: Весь конфиг

        Returns:
            Версия 1 без автора
        """
        return cls(
            version=1,
            snapshot=snapshot,
            created_at=dt.datetime.now(tz=dt.UTC),
            created_by=None,
        )

    def revise(self, *, edited_version: int, snapshot: SnapshotT, edited_by: UUID) -> Self:
        """
        Выпускает следующую версию с правкой этой.

        Правка другой версии — правка поверх устаревшего конфига или выдуманная версия: она
        отклоняется, иначе молча затёрла бы чужое изменение.

        Scenarios:
            - администратор сохраняет конфиг домена

        Args:
            edited_version: Версия, с которой правили
            snapshot: Весь конфиг после правки
            edited_by: Аккаунт, который правит

        Returns:
            Следующая версия

        Raises:
            ConfigVersionConflictError: Правили не эту версию
        """
        if edited_version != self._version:
            raise ConfigVersionConflictError()

        return type(self)(
            version=self._version + 1,
            snapshot=snapshot,
            created_at=dt.datetime.now(tz=dt.UTC),
            created_by=edited_by,
        )
