from typing import TYPE_CHECKING, Protocol

from app.auth.domain.entities import UserCredentialsEntity

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["AuthEventPublisherPort", "SessionBoundAuthEventPublisherPort"]


class SessionBoundAuthEventPublisherPort(Protocol):
    """
    Контракт публикации событий auth в текущей SA-транзакции: по методу на событие.

    Use case передаёт сущность, а не событие: снимок для подписчиков собирается в одном месте, и путь,
    меняющий сущность, не может опубликовать его неполным.
    """

    async def publish_account_changed(self, user_credentials_entity: UserCredentialsEntity) -> None:
        """
        Сообщает другим модулям состояние учётной записи после изменений use case'а; фиксирует его commit UoW.

        Scenarios:
            - регистрация
            - подтверждение email
            - смена роли аккаунта в админке

        Args:
            user_credentials_entity: Учётная запись в состоянии после изменений use case'а
        """
        ...


class AuthEventPublisherPort(Protocol):
    """Контракт издателя событий auth: публикация возможна только в транзакции use case'а."""

    def bind_to(self, session: AsyncSession) -> SessionBoundAuthEventPublisherPort:
        """
        Привязывает публикацию событий auth к транзакции сессии.

        Scenarios:
            - use case, об изменениях которого должны узнать другие модули

        Args:
            session: Активная сессия UnitOfWork

        Returns:
            Издатель, чьи публикации попадают в транзакцию сессии
        """
        ...
