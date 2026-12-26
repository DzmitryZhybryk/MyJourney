import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr

from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.auth.domain.value_objects import AuthConfigSnapshot

__all__ = [
    "Account",
    "GetAccountOptionsResult",
    "GetAccountsByIdsResult",
    "GetAuthConfigResult",
    "GetCurrentAccountResult",
    "IssuedRefreshToken",
    "LoginResult",
    "RefreshResult",
    "RegisterResult",
    "SendEmailVerificationResult",
    "TokenPair",
    "UpdateAccountRoleResult",
]


@dataclass(frozen=True, slots=True)
class GetAuthConfigResult:
    """Версия конфига auth для правки: сам конфиг, номер версии, когда и кем записана."""

    version: int
    snapshot: AuthConfigSnapshot
    created_at: dt.datetime
    created_by: UUID | None


@dataclass(frozen=True, slots=True)
class GetCurrentAccountResult:
    email: str
    username: str
    email_verified: bool
    role: UserRoleEnum


@dataclass(frozen=True, slots=True)
class Account:
    id: UUID
    email: str
    is_deleted: bool


@dataclass(frozen=True, slots=True)
class GetAccountsByIdsResult:
    """Найденные учётные записи; id без записи в нём нет."""

    accounts: frozenset[Account]


@dataclass(frozen=True, slots=True)
class GetAccountOptionsResult:
    """
    Все роли и тарифы учётной записи, в порядке объявления, и разрешённые переходы ролей.

    ``role_transitions`` есть у каждой роли: роли, в которые из неё можно перейти, в порядке объявления.
    """

    roles: tuple[UserRoleEnum, ...]
    plans: tuple[UserPlanEnum, ...]
    role_transitions: Mapping[UserRoleEnum, tuple[UserRoleEnum, ...]]


@dataclass(frozen=True, slots=True)
class UpdateAccountRoleResult:
    """Роль и версия учётной записи после правки."""

    role: UserRoleEnum
    version: int


class IssuedRefreshToken(BaseModel):
    """
    Сужённый view на refresh-токен для presentation-слоя.

    Plaintext-секрет уходит в HttpOnly cookie, в БД лежит только его
    детерминированный hash. ``SecretStr`` гарантирует, что секрет не утечёт
    в логи через ``repr()`` / structlog — для извлечения нужен явный
    ``get_secret_value()`` на границе HTTP.
    """

    model_config = ConfigDict(frozen=True)

    secret: SecretStr
    expires_at: dt.datetime


class TokenPair(BaseModel):
    model_config = ConfigDict(frozen=True)

    access_token: SecretStr
    refresh_token: IssuedRefreshToken


@dataclass(frozen=True, slots=True)
class RegisterResult:
    """Сессия нового пользователя."""

    token_pair: TokenPair


@dataclass(frozen=True, slots=True)
class LoginResult:
    """Сессия, открытая входом."""

    token_pair: TokenPair


@dataclass(frozen=True, slots=True)
class RefreshResult:
    """Сессия после ротации refresh-токена."""

    token_pair: TokenPair


@dataclass(frozen=True, slots=True)
class SendEmailVerificationResult:
    """Код ушёл на почту; через сколько секунд можно отправить его снова."""

    resend_after_seconds: int
