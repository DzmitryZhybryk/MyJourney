import datetime as dt
from typing import ClassVar
from uuid import UUID

from app.shared.contracts import PublishedIntegrationEvent


class PublishedAccountChangedEvent(PublishedIntegrationEvent):
    """
    Учётная запись изменилась: её публичное состояние на момент коммита.

    Подписчик хранит последний снимок и по ``version`` отбрасывает тот, что старше уже применённого:
    снимки могут прийти не по порядку и повторно.
    """

    name: ClassVar[str] = "auth.account_changed"

    user_id: UUID
    email: str
    username: str
    role: str
    plan: str
    email_verified_at: dt.datetime | None
    registered_at: dt.datetime
    deleted_at: dt.datetime | None
    version: int

    @property
    def key(self) -> str:
        return str(self.user_id)
