from typing import Protocol

from app.users.domain.entities import UserEntity

__all__ = ["UsersOutboxEventRepositoryPort"]


class UsersOutboxEventRepositoryPort(Protocol):
    """
    Контракт записи событий users для других модулей, по методу на событие.

    Use case передаёт сущность, а не событие: снимок для подписчиков собирается в одном месте, и путь,
    меняющий сущность, не может записать его неполным.
    """

    async def insert_profile_changed(self, user_entity: UserEntity) -> None:
        """
        Записывает событие с состоянием профиля после изменений use case'а; подписчики получат его после commit.

        Scenarios:
            - регистрация: профиль создаётся в транзакции вызывающего домена
            - правка имени или согласия на рассылку на странице профиля

        Args:
            user_entity: Профиль в состоянии после изменений use case'а
        """
        ...
