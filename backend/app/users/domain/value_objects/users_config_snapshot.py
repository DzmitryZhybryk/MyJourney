from dataclasses import dataclass

from app.shared.domain.field_types import ensure_field_types


@dataclass(frozen=True, slots=True)
class OutboxEventRules:
    """
    Изменяемые правила событий для других модулей: сколько хранится строка уже отправленного.

    Только форма: пределы значений проверяет схема того, кто пишет конфиг.
    """

    retention_days: int

    def __post_init__(self) -> None:
        ensure_field_types(self)


@dataclass(frozen=True, slots=True)
class UsersConfigSnapshot:
    """Весь изменяемый конфиг users одной версии: события для других модулей."""

    outbox_event: OutboxEventRules

    def __post_init__(self) -> None:
        ensure_field_types(self)
