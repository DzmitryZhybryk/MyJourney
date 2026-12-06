import datetime as dt
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

__all__ = [
    "AuthConfigRepositoryPort",
    "AuthConfigSnapshot",
    "EmailVerificationRules",
    "RefreshTokenRules",
    "StoredAuthConfig",
]


class EmailVerificationRules(BaseModel):
    """
    Изменяемые правила одноразового кода подтверждения email.

    Только форма: пределы значений проверяет схема того, кто пишет конфиг. Лишние ключи игнорируются —
    снапшот, сохранённый до удаления поля, читается без ошибки.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    ttl_minutes: int
    max_attempts: int
    resend_cooldown_seconds: int
    retention_days: int


class RefreshTokenRules(BaseModel):
    """
    Изменяемые правила сессии: сколько живёт refresh-токен и сколько хранится строка истёкшего.

    Только форма: пределы значений проверяет схема того, кто пишет конфиг. Лишние ключи игнорируются —
    снапшот, сохранённый до удаления поля, читается без ошибки.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    ttl_days: int
    retention_days: int


class AuthConfigSnapshot(BaseModel):
    """Весь изменяемый конфиг auth одной версии: код подтверждения и сессии."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    email_verification: EmailVerificationRules
    refresh_token: RefreshTokenRules


@dataclass(frozen=True, slots=True)
class StoredAuthConfig:
    """Версия конфига, как она записана: сам снапшот, номер, когда и кем."""

    version: int
    snapshot: AuthConfigSnapshot
    created_at: dt.datetime
    created_by: UUID | None


class AuthConfigRepositoryPort(Protocol):
    """Версии конфига auth: строки только добавляются, текущая — с наибольшим номером."""

    async def find_latest_auth_config(self) -> StoredAuthConfig | None:
        """
        Находит последнюю версию конфига.

        Scenarios:
            - отправка и ввод кода в диалоге «Подтвердите email»
            - регистрация, вход и обновление сессии: срок жизни нового refresh-токена
            - чистка истёкших сессий и кодов
            - начальное значение при развёртывании: есть ли уже конфиг
            - экран правки конфига auth у администратора и сохранение правки

        Returns:
            Последняя версия; ``None``, если конфиг ещё не записан
        """
        ...

    async def insert_auth_config(self, *, version: int, snapshot: AuthConfigSnapshot, created_by: UUID | None) -> None:
        """
        Записывает новую версию конфига.

        Scenarios:
            - начальное значение при развёртывании
            - правка конфига администратором

        Args:
            version: Номер новой версии
            snapshot: Весь конфиг
            created_by: Аккаунт, правивший конфиг; ``None`` — запись развёртыванием

        Raises:
            ConfigVersionConflictError: Версия с таким номером уже есть
        """
        ...
