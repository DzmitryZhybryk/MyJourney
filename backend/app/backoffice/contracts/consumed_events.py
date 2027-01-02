import datetime as dt
from typing import ClassVar
from uuid import UUID

from app.shared.contracts import ConsumedIntegrationEvent


class ConsumedAccountChangedEvent(ConsumedIntegrationEvent):
    """Учётная запись изменилась: данные для списка аккаунтов."""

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


class ConsumedProfileChangedEvent(ConsumedIntegrationEvent):
    """Профиль пользователя изменился: данные для списка аккаунтов."""

    name: ClassVar[str] = "users.profile_changed"

    user_id: UUID
    display_name: str
    marketing_emails_consent: bool
    terms_accepted_at: dt.datetime
    version: int
