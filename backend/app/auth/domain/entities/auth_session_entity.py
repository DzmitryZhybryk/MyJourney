import datetime as dt
from typing import Self
from uuid import UUID, uuid7


class AuthSessionEntity:
    def __init__(
        self,
        *,
        session_id: UUID,
        user_id: UUID,
        created_at: dt.datetime,
        expires_at: dt.datetime,
        revoked_at: dt.datetime | None = None,
    ) -> None:
        self.session_id = session_id
        self.user_id = user_id
        self.created_at = created_at
        self.expires_at = expires_at
        self.revoked_at = revoked_at

    @classmethod
    def create(cls, *, user_id: UUID, ttl_days: int) -> Self:
        now = dt.datetime.now(tz=dt.UTC)
        return cls(
            session_id=uuid7(),
            user_id=user_id,
            created_at=now,
            expires_at=now + dt.timedelta(days=ttl_days),
        )

    @property
    def is_revoked(self) -> bool:
        """
        Признак того, что сессия завершена и её токены больше не принимаются.

        Scenarios:
            - обновление сессии
            - выход из аккаунта
        """
        return self.revoked_at is not None

    @property
    def is_expired(self) -> bool:
        """
        Признак того, что срок сессии истёк.

        Scenarios:
            - обновление сессии
        """
        return self.expires_at < dt.datetime.now(tz=dt.UTC)

    @property
    def is_live(self) -> bool:
        """
        Признак того, что сессия не завершена и не истекла: её токены ещё принимаются.

        Scenarios:
            - обновление сессии: прощается ли повтор токена и принимается ли токен
        """
        return not self.is_revoked and not self.is_expired

    def revoke(self) -> None:
        """
        Завершает сессию.

        Идемпотентно: повторный вызов не сдвигает время первого отзыва.

        Scenarios:
            - выход из аккаунта
            - обновление сессии уже использованным токеном: признак кражи
        """
        if self.is_revoked:
            return

        self.revoked_at = dt.datetime.now(tz=dt.UTC)

    def prolong(self, ttl_days: int) -> None:
        """
        Продлевает сессию на срок жизни от текущего момента.

        Scenarios:
            - обновление сессии

        Args:
            ttl_days: Срок жизни сессии в днях
        """
        self.expires_at = dt.datetime.now(tz=dt.UTC) + dt.timedelta(days=ttl_days)
