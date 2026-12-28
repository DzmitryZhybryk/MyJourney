from typing import Protocol
from uuid import UUID

__all__ = ["AuthOutboxBrowserMessageRepositoryPort"]


class AuthOutboxBrowserMessageRepositoryPort(Protocol):
    """Контракт записи сообщений auth браузеру, по методу на сообщение."""

    async def insert_token_stale(self, user_id: UUID) -> None:
        """
        Записывает сигнал «токен устарел»; открытые вкладки пользователя получат его после commit.

        Scenarios:
            - подтверждение email
            - смена роли аккаунта в админке

        Args:
            user_id: Пользователь, чьи claims в access-токене изменились
        """
        ...
