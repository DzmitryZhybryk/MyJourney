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
        used_user_agent: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        self.token_id = token_id
        self.session_id = session_id
        self.token_hash = token_hash
        self.created_at = created_at
        self.expires_at = expires_at
        self.used_at = used_at
        self.used_user_agent = used_user_agent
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
            - обновление сессии: повтор использованного токена — кража, если его не прощает окно
        """
        return self.used_at is not None

    @property
    def seconds_since_used(self) -> float | None:
        """
        Сколько секунд прошло с обмена токена; ``None``, если он ещё не обменян.

        Scenarios:
            - обновление сессии: прощается ли повтор и что о нём пишется в лог
        """
        return (dt.datetime.now(tz=dt.UTC) - self.used_at).total_seconds() if self.used_at else None

    def is_replay_forgivable(
        self,
        *,
        user_agent: str | None,
        reuse_window_seconds: int,
        last_used_refresh_token_entity: RefreshTokenEntity | None,
    ) -> bool:
        """
        Признак того, что повтор уже обменянного токена похож на тот же браузер, не получивший ответ.

        Прощается повтор в окне после обмена, из того же браузера, что обменял токен, и только
        последнего обменянного токена сессии: повтор более старого значит, что у кого-то устаревшая
        cookie. Сравнение с браузером, которому токен выдан, простило бы владельца, чей токен первым
        обменял вор. Обмен без user-agent ничего не доказывает, такой повтор не прощается. Живость
        сессии проверяет вызывающий.

        Scenarios:
            - обновление сессии: ответ с новой cookie не дошёл до браузера, и он повторяет запрос

        Args:
            user_agent: User-agent запроса с повтором
            reuse_window_seconds: Сколько секунд после обмена повтор прощается; 0 — никогда
            last_used_refresh_token_entity: Последний обменянный токен той же сессии

        Returns:
            ``True``, если повтор прощается
        """
        seconds_since_used = self.seconds_since_used
        if seconds_since_used is None or self.used_user_agent is None or reuse_window_seconds == 0:
            return False

        return (
            self.used_user_agent == user_agent
            and seconds_since_used <= reuse_window_seconds
            and last_used_refresh_token_entity is not None
            and last_used_refresh_token_entity.token_id == self.token_id
        )

    def mark_used(self, user_agent: str | None) -> None:
        """
        Помечает токен использованным и запоминает браузер, который его обменял.

        Scenarios:
            - обновление сессии: токен обменивается на следующий

        Args:
            user_agent: User-agent запроса, обменявшего токен
        """
        self.used_at = dt.datetime.now(tz=dt.UTC)
        self.used_user_agent = user_agent
