import datetime as dt
from typing import Protocol

from app.auth.domain.entities import UserCredentialsEntity

__all__ = ["AuthOutboxEventRepositoryPort"]


class AuthOutboxEventRepositoryPort(Protocol):
    """
    Контракт событий auth для других модулей: запись, по методу на событие, и чистка отправленных.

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
        Удаляет события, отправленные раньше заданного момента.

        Ещё не отправленное событие не удаляется, даже если оно старое: его никто не получил.

        Scenarios:
            - чистка отправленных событий

        Args:
            moment: Порог: события, отправленные раньше него, удаляются

        Returns:
            Число удалённых событий
        """
        ...
