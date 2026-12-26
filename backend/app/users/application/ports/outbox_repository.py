import datetime as dt
from typing import Protocol

from app.users.domain.entities import UserEntity

__all__ = ["UsersOutboxRepositoryPort"]


class UsersOutboxRepositoryPort(Protocol):
    """
    Контракт outbox users: запись событий для других модулей, по методу на событие, и чистка отправленных.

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

    async def delete_events_sent_before(self, moment: dt.datetime) -> int:
        """
        Удаляет старые строки уже отправленных событий, чтобы таблица не росла вечно.

        Ещё не отправленная строка не удаляется, даже если она старая: её событие никто не получил.

        Scenarios:
            - чистка outbox

        Args:
            moment: Удаляются строки, отправленные до этого времени

        Returns:
            Число удалённых строк
        """
        ...
