from dataclasses import dataclass

from app.media.domain.enums import ImageFormatEnum, VideoFormatEnum
from app.shared.domain.field_types import ensure_field_types


@dataclass(frozen=True, slots=True)
class ImageKindRules:
    """
    Изменяемые правила загрузки вида-картинки.

    Только форма: пределы значений проверяет схема того, кто пишет конфиг.
    """

    max_size_bytes: int
    formats: frozenset[ImageFormatEnum]
    min_side: int

    def __post_init__(self) -> None:
        ensure_field_types(self)


@dataclass(frozen=True, slots=True)
class VideoKindRules:
    """
    Изменяемые правила загрузки вида-видео.

    Только форма: пределы значений проверяет схема того, кто пишет конфиг.
    """

    max_size_bytes: int
    formats: frozenset[VideoFormatEnum]

    def __post_init__(self) -> None:
        ensure_field_types(self)


@dataclass(frozen=True, slots=True)
class MediaConfigSnapshot:
    """Весь изменяемый конфиг media одной версии: по полю на каждый вид файла."""

    avatar: ImageKindRules
    journey_photo: ImageKindRules
    journey_video: VideoKindRules

    def __post_init__(self) -> None:
        ensure_field_types(self)
