from dataclasses import dataclass

from app.shared.domain.field_types import ensure_field_types


@dataclass(frozen=True, slots=True)
class EmailVerificationRules:
    """
    Изменяемые правила одноразового кода подтверждения email.

    Только форма: пределы значений проверяет схема того, кто пишет конфиг.
    """

    ttl_minutes: int
    max_attempts: int
    resend_cooldown_seconds: int
    retention_days: int

    def __post_init__(self) -> None:
        ensure_field_types(self)


@dataclass(frozen=True, slots=True)
class RefreshTokenRules:
    """
    Изменяемые правила сессии: сколько живёт refresh-токен, сколько хранится строка истёкшего и сколько
    секунд после обмена его повтор не считается кражей (0 — никогда).

    Только форма: пределы значений проверяет схема того, кто пишет конфиг.
    """

    ttl_days: int
    retention_days: int
    reuse_window_seconds: int

    def __post_init__(self) -> None:
        ensure_field_types(self)


@dataclass(frozen=True, slots=True)
class AuthConfigSnapshot:
    """Весь изменяемый конфиг auth одной версии: код подтверждения и сессии."""

    email_verification: EmailVerificationRules
    refresh_token: RefreshTokenRules

    def __post_init__(self) -> None:
        ensure_field_types(self)
