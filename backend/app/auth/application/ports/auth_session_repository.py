import datetime as dt
from typing import Protocol
from uuid import UUID

from app.auth.domain.entities import AuthSessionEntity

__all__ = ["AuthSessionRepositoryPort"]


class AuthSessionRepositoryPort(Protocol):
    """Контракт хранилища сессий входа, на который опирается application-слой."""

    async def insert_auth_session(self, auth_session_entity: AuthSessionEntity) -> None:
        """
        Добавляет сессию.

        Scenarios:
            - регистрация
            - вход

        Args:
            auth_session_entity: Новая сессия
        """
        ...

    async def find_auth_session_by_id_for_update(self, session_id: UUID) -> AuthSessionEntity | None:
        """
        Находит сессию по id и блокирует строку до конца транзакции.

        Scenarios:
            - обновление сессии
            - выход из аккаунта

        Args:
            session_id: Id сессии

        Returns:
            Сессия; ``None``, если её нет
        """
        ...

    async def update_auth_session_by_id(self, auth_session_entity: AuthSessionEntity) -> None:
        """
        Записывает изменённое состояние сессии.

        Scenarios:
            - обновление сессии: продление срока
            - обновление сессии уже использованным токеном: отзыв сессии
            - выход из аккаунта: отзыв сессии

        Args:
            auth_session_entity: Сессия с уже изменённым состоянием
        """
        ...

    async def delete_auth_sessions_expired_before(self, moment: dt.datetime) -> int:
        """
        Удаляет сессии, срок которых истёк раньше заданного момента, вместе с их токенами.

        Scenarios:
            - чистка истёкших сессий

        Args:
            moment: Порог: сессии, истёкшие раньше него, удаляются

        Returns:
            Число удалённых сессий
        """
        ...
