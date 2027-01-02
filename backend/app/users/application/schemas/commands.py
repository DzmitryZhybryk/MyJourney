import datetime as dt
from dataclasses import dataclass
from uuid import UUID

from app.users.domain.value_objects import UsersConfigSnapshot

__all__ = [
    "CreateUserCommand",
    "SeedUsersConfigCommand",
    "UpdateCurrentUserCommand",
    "UpdateUsersConfigCommand",
]


@dataclass(frozen=True, slots=True)
class CreateUserCommand:
    user_id: UUID
    display_name: str
    marketing_emails_consent: bool
    terms_accepted_at: dt.datetime


@dataclass(frozen=True, slots=True)
class UpdateCurrentUserCommand:
    display_name: str | None = None
    marketing_emails_consent: bool | None = None


@dataclass(frozen=True, slots=True)
class SeedUsersConfigCommand:
    """Начальный конфиг домена users, который записывает развёртывание."""

    snapshot: UsersConfigSnapshot


@dataclass(frozen=True, slots=True)
class UpdateUsersConfigCommand:
    """Новый конфиг домена users и версия, с которой его правили."""

    edited_version: int
    snapshot: UsersConfigSnapshot
