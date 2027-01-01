from typing import Protocol

from app.users.domain.entities import UsersConfigEntity

__all__ = ["UsersConfigRepositoryPort"]


class UsersConfigRepositoryPort(Protocol):
    """Версии конфига домена users: строки только добавляются, текущая — с наибольшим номером."""

    async def find_latest_users_config(self) -> UsersConfigEntity | None:
        """
        Находит последнюю версию конфига.

        Scenarios:
            - ночная чистка отправленных событий
            - начальное значение при развёртывании: есть ли уже конфиг
            - экран правки конфига users у администратора и сохранение правки

        Returns:
            Последняя версия; ``None``, если конфиг ещё не записан
        """
        ...

    async def insert_users_config(self, users_config_entity: UsersConfigEntity) -> None:
        """
        Записывает новую версию конфига.

        Scenarios:
            - начальное значение при развёртывании
            - правка конфига администратором

        Args:
            users_config_entity: Новая версия конфига

        Raises:
            ConfigVersionConflictError: Версия с таким номером уже есть
        """
        ...
