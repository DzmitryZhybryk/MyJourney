from dataclasses import dataclass

from app.media.domain.value_objects import MediaConfigSnapshot

__all__ = ["SeedMediaConfigCommand", "UpdateMediaConfigCommand"]


@dataclass(frozen=True, slots=True)
class SeedMediaConfigCommand:
    """Начальный конфиг media, который записывает развёртывание."""

    snapshot: MediaConfigSnapshot


@dataclass(frozen=True, slots=True)
class UpdateMediaConfigCommand:
    """Новый конфиг media и версия, с которой его правили."""

    edited_version: int
    snapshot: MediaConfigSnapshot
