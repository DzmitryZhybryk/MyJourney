import datetime as dt
from typing import ClassVar
from uuid import UUID

from app.shared.contracts import PublishedIntegrationEvent


class PublishedProfileChangedEvent(PublishedIntegrationEvent):
    """
    Профиль пользователя изменился: его публичное состояние на момент коммита.

    Подписчик хранит последний снимок и по ``version`` отбрасывает тот, что старше уже применённого:
    снимки могут прийти не по порядку и повторно.
    """

    name: ClassVar[str] = "users.profile_changed"

    user_id: UUID
    display_name: str
    marketing_emails_consent: bool
    terms_accepted_at: dt.datetime
    version: int

    @property
    def key(self) -> str:
        return str(self.user_id)
