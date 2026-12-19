from typing import Protocol

from app.media.domain.entities import MediaConfigEntity

__all__ = ["MediaConfigRepositoryPort"]


class MediaConfigRepositoryPort(Protocol):
    """Версии конфига media: строки только добавляются, текущая — с наибольшим номером."""

    async def find_latest_media_config(self) -> MediaConfigEntity | None:
        """
        Находит последнюю версию конфига.

        Scenarios:
            - показ правил загрузки клиенту до выбора файла
            - начальное значение при развёртывании: есть ли уже конфиг

        Returns:
            Последняя версия; ``None``, если конфиг ещё не записан
        """
        ...

    async def insert_media_config(self, media_config_entity: MediaConfigEntity) -> None:
        """
        Записывает новую версию конфига.

        Scenarios:
            - начальное значение при развёртывании
            - правка конфига администратором

        Args:
            media_config_entity: Новая версия конфига

        Raises:
            ConfigVersionConflictError: Версия с таким номером уже есть
        """
        ...
