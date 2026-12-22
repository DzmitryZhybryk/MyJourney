from typing import TYPE_CHECKING, Protocol
from uuid import UUID

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["AuthBrowserChannelPublisherPort", "SessionBoundAuthBrowserChannelPublisherPort"]


class SessionBoundAuthBrowserChannelPublisherPort(Protocol):
    """Контракт публикаций auth в каналы браузеров в текущей SA-транзакции: по методу на сообщение."""

    async def publish_token_stale(self, user_id: UUID) -> None:
        """
        Сообщает открытым вкладкам пользователя, что claims его access-токена устарели; фиксирует сообщение commit UoW.

        Scenarios:
            - подтверждение email
            - смена роли аккаунта в админке

        Args:
            user_id: Пользователь, чей токен устарел
        """
        ...


class AuthBrowserChannelPublisherPort(Protocol):
    """Контракт издателя auth в каналы браузеров: публикация возможна только в транзакции use case'а."""

    def bind_to(self, session: AsyncSession) -> SessionBoundAuthBrowserChannelPublisherPort:
        """
        Привязывает публикации auth к транзакции сессии.

        Scenarios:
            - use case, после которого открытые вкладки пользователя должны перечитать данные

        Args:
            session: Активная сессия UnitOfWork

        Returns:
            Издатель, чьи публикации попадают в транзакцию сессии
        """
        ...
