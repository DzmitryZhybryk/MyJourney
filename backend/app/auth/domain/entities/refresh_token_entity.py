import datetime as dt
from typing import Self
from uuid import UUID, uuid7


class RefreshTokenEntity:
    def __init__(
        self,
        *,
        token_id: UUID,
        session_id: UUID,
        token_hash: str,
        created_at: dt.datetime,
        expires_at: dt.datetime,
        used_at: dt.datetime | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        self.token_id = token_id
        self.session_id = session_id
        self.token_hash = token_hash
        self.created_at = created_at
        self.expires_at = expires_at
        self.used_at = used_at
        self.ip_address = ip_address
        self.user_agent = user_agent

    @classmethod
    def create(
        cls,
        *,
        session_id: UUID,
        token_hash: str,
        expires_at: dt.datetime,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Self:
        return cls(
            token_id=uuid7(),
            session_id=session_id,
            token_hash=token_hash,
            created_at=dt.datetime.now(tz=dt.UTC),
            expires_at=expires_at,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    @property
    def is_used(self) -> bool:
        """
        Признак того, что токен уже обменян на следующий и второй раз не принимается.

        Scenarios:
            - обновление сессии: использованный токен — признак кражи
        """
        return self.used_at is not None

    def mark_used(self) -> None:
        """
        Помечает токен использованным.

        Scenarios:
            - обновление сессии: токен обменивается на следующий
        """
        self.used_at = dt.datetime.now(tz=dt.UTC)
