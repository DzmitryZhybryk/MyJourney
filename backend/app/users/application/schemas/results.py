from dataclasses import dataclass

__all__ = ["GetCurrentUserResult", "ProfileFields", "UpdateCurrentUserResult"]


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
