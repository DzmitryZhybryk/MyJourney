import datetime as dt
from typing import Protocol
from uuid import UUID

from app.auth.domain.entities import RefreshTokenEntity

__all__ = ["RefreshTokenRepositoryPort"]


class RefreshTokenRepositoryPort(Protocol):
    """Контракт хранилища refresh-токенов, на который опирается application-слой."""

    async def insert_refresh_token(self, refresh_token_entity: RefreshTokenEntity) -> None:
        """
        Добавляет refresh-токен.

        Scenarios:
            - регистрация
            - вход
            - обновление сессии: новый токен вместо старого

        Args:
            refresh_token_entity: Новый refresh-токен
        """
        ...

    async def find_refresh_token_by_hash_for_update(self, token_hash: str) -> RefreshTokenEntity | None:
        """
        Находит refresh-токен по hash'у секрета и блокирует строку до конца транзакции.

        Scenarios:
            - выход из аккаунта
            - обновление сессии

        Args:
            token_hash: Детерминированный hash секрета из cookie

        Returns:
            Refresh-токен; ``None``, если такого нет
        """
        ...

    async def find_last_used_refresh_token_by_session_id(self, session_id: UUID) -> RefreshTokenEntity | None:
        """
        Находит последний обменянный refresh-токен сессии, без блокировки строки.

        Вызывается под блокировкой строки сессии: все обмены токенов сессии идут под ней же, так что
        ответ не устареет до конца транзакции.

        Scenarios:
            - обновление сессии: повтор прощается, только если повторён последний обменянный токен

        Args:
            session_id: Сессия, чьи токены ищутся

        Returns:
            Токен с самым поздним ``used_at``; ``None``, если в сессии ещё ни один не обменян
        """
        ...

    async def update_refresh_token_by_id(self, refresh_token_entity: RefreshTokenEntity) -> None:
        """
        Записывает изменённое состояние refresh-токена.

        Scenarios:
            - обновление сессии: старый токен помечается использованным

        Args:
            refresh_token_entity: Refresh-токен с уже изменённым состоянием
        """
        ...

    async def delete_refresh_tokens_expired_before(self, moment: dt.datetime) -> int:
        """
        Удаляет refresh-токены, срок которых истёк раньше заданного момента.

        Использованный, но не истёкший токен остаётся: его повторное предъявление — сигнал кражи.

        Scenarios:
            - чистка истёкших сессий

        Args:
            moment: Порог: токены, истёкшие раньше него, удаляются

        Returns:
            Число удалённых токенов
        """
        ...
