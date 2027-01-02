import datetime as dt
from dataclasses import dataclass
from uuid import UUID

from app.users.domain.value_objects import UsersConfigSnapshot

__all__ = [
    "GetCurrentUserResult",
    "GetUsersConfigResult",
    "ProfileFields",
    "UpdateCurrentUserResult",
]


@dataclass(frozen=True, slots=True)
class GetUsersConfigResult:
    """Версия конфига домена users для правки: сам конфиг, номер версии, когда и кем записана."""

    version: int
    snapshot: UsersConfigSnapshot
    created_at: dt.datetime
    created_by: UUID | None


@dataclass(frozen=True, slots=True)
class ProfileFields:
    """Профиль пользователя — общий для чтения и правки."""

    display_name: str
    marketing_emails_consent: bool


@dataclass(frozen=True, slots=True)
class GetCurrentUserResult(ProfileFields):
    """Профиль текущего пользователя."""


@dataclass(frozen=True, slots=True)
class UpdateCurrentUserResult(ProfileFields):
    """Профиль после правки."""
