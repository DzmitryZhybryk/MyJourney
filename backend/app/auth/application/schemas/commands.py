from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr

from app.auth.application.ports.auth_config_repository import AuthConfigSnapshot

__all__ = [
    "GetAccountsByIdsCommand",
    "LoginCommand",
    "RegisterCommand",
    "SeedAuthConfigCommand",
    "UpdateAuthConfigCommand",
    "VerifyEmailCommand",
]


class RegisterCommand(BaseModel):
    model_config = ConfigDict(frozen=True)

    username: str
    email: str
    password: SecretStr
    marketing_emails_consent: bool


class LoginCommand(BaseModel):
    model_config = ConfigDict(frozen=True)

    login: str
    password: SecretStr


class VerifyEmailCommand(BaseModel):
    """Одноразовый код, который пользователь ввёл для подтверждения email."""

    model_config = ConfigDict(frozen=True)

    code: SecretStr


@dataclass(frozen=True, slots=True)
class GetAccountsByIdsCommand:
    """Id учётных записей, которые нужно показать в админке."""

    user_ids: frozenset[UUID]


@dataclass(frozen=True, slots=True)
class SeedAuthConfigCommand:
    """Конфиг auth из файла начальных значений."""

    snapshot: AuthConfigSnapshot


@dataclass(frozen=True, slots=True)
class UpdateAuthConfigCommand:
    """Новый конфиг auth и версия, с которой его правили."""

    edited_version: int
    snapshot: AuthConfigSnapshot
