from typing import TYPE_CHECKING, Protocol

from app.users.domain.entities import UserEntity

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["SessionBoundUserEventPublisherPort", "UserEventPublisherPort"]


class SessionBoundUserEventPublisherPort(Protocol):
    """
    Контракт публикации событий users в текущей SA-транзакции: по методу на событие.

    Use case передаёт сущность, а не событие: снимок для подписчиков собирается в одном месте, и путь,
    меняющий сущность, не может опубликовать его неполным.
    """

    async def publish_profile_changed(self, user_entity: UserEntity) -> None:
        """
        Сообщает другим модулям состояние профиля после изменений use case'а; фиксирует его commit UoW.

        Scenarios:
            - регистрация: профиль создаётся в транзакции вызывающего домена
            - правка имени или согласия на рассылку на странице профиля

        Args:
            user_entity: Профиль в состоянии после изменений use case'а
        """
        ...


class UserEventPublisherPort(Protocol):
    """Контракт издателя событий users: публикация возможна только в транзакции use case'а."""

    def bind_to(self, session: AsyncSession) -> SessionBoundUserEventPublisherPort:
        """
        Привязывает публикацию событий users к транзакции сессии.

        Scenarios:
            - use case, об изменениях которого должны узнать другие модули

        Args:
            session: Активная сессия UnitOfWork

        Returns:
            Издатель, чьи публикации попадают в транзакцию сессии
        """
        ...
