from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EmailVerificationConfig:
    """Настройки подтверждения email: срок жизни кода, лимит попыток, пауза между отправками."""

    ttl_minutes: int
    max_attempts: int
    resend_cooldown_seconds: int


@dataclass(frozen=True, slots=True)
class CleanupConfig:
    """
    Сколько дней хранить отработавшие строки, прежде чем чистка их удалит.

    Сроки разные, потому что держат разное: строка истёкшего refresh-токена — сигнал кражи, если его
    предъявят снова; строка кода — точный ответ «код истёк» вместо «кода нет».
    """

    refresh_token_retention_days: int
    challenge_retention_days: int
