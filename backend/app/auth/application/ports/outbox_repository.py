import datetime as dt
from typing import Protocol

from app.auth.domain.entities import UserCredentialsEntity

__all__ = ["AuthOutboxRepositoryPort"]


class AuthOutboxRepositoryPort(Protocol):
    """
    Контракт outbox auth: запись событий для других модулей, по методу на событие, и чистка отправленных.

    Use case передаёт сущность, а не событие: снимок для подписчиков собирается в одном месте, и путь,
    меняющий сущность, не может записать его неполным.
    """

    async def insert_account_changed(self, user_credentials_entity: UserCredentialsEntity) -> None:
        """
        Записывает событие с состоянием учётной записи после изменений use case'а; подписчики получат его после commit.

        Scenarios:
            - регистрация
            - подтверждение email
            - смена роли аккаунта в админке

        Args:
            user_credentials_entity: Учётная запись в состоянии после изменений use case'а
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
