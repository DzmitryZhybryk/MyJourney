from sqlalchemy.ext.asyncio import AsyncSession

from app.media.application.ports.media_config_repository import MediaConfigRepositoryPort
from app.media.domain.entities import MediaConfigEntity
from app.media.domain.enums import ImageFormatEnum, VideoFormatEnum
from app.media.domain.value_objects import ImageKindRules, MediaConfigSnapshot, VideoKindRules
from app.media.infra.models import MediaConfigVersion
from app.shared.domain.exceptions import FieldTypeError
from app.shared.types import DictStrAny
from app.shared.versioned_config import ConfigUnreadableError
from app.shared.versioned_config.repository import BaseVersionedConfigRepository


class MediaConfigRepository(BaseVersionedConfigRepository[MediaConfigVersion], MediaConfigRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=MediaConfigVersion)

    async def find_latest_media_config(self) -> MediaConfigEntity | None:
        media_config_model = await self._find_latest_config()
        return self._to_entity(media_config_model) if media_config_model else None

    async def insert_media_config(self, media_config_entity: MediaConfigEntity) -> None:
        snapshot = media_config_entity.snapshot
        await self._insert_config(
            config_entity=media_config_entity,
            config={
                "avatar": _image_kind_rules_to_json(snapshot.avatar),
                "journey_photo": _image_kind_rules_to_json(snapshot.journey_photo),
                "journey_video": {
                    "max_size_bytes": snapshot.journey_video.max_size_bytes,
                    "formats": sorted(format_.value for format_ in snapshot.journey_video.formats),
                },
            },
        )

    def _to_entity(self, media_config_model: MediaConfigVersion) -> MediaConfigEntity:
        """
        Конвертирует ORM-модель в доменную сущность; ключи JSON, которых снапшот не знает, не читаются.

        Scenarios:
            - любое чтение конфига media

        Args:
            media_config_model: ORM-модель из БД

        Returns:
            Доменная сущность версии конфига

        Raises:
            ConfigUnreadableError: Строка не той формы, что читает код: нет поля, не тот тип, группа — не объект,
                формат файла вне перечисления
        """
        try:
            journey_video = media_config_model.config["journey_video"]
            return MediaConfigEntity(
                version=media_config_model.version,
                snapshot=MediaConfigSnapshot(
                    avatar=_image_kind_rules_from_json(media_config_model.config["avatar"]),
                    journey_photo=_image_kind_rules_from_json(media_config_model.config["journey_photo"]),
                    journey_video=VideoKindRules(
                        max_size_bytes=journey_video["max_size_bytes"],
                        formats=frozenset(VideoFormatEnum(value) for value in journey_video["formats"]),
                    ),
                ),
                created_at=media_config_model.created_at,
                created_by=media_config_model.created_by,
            )
        except (KeyError, TypeError, ValueError, FieldTypeError) as err:
            raise ConfigUnreadableError(
                table=media_config_model.__tablename__, version=media_config_model.version, cause=err
            ) from err


def _image_kind_rules_to_json(image_kind_rules: ImageKindRules) -> DictStrAny:
    """
    Раскладывает правила вида-картинки в форму хранения; форматы — отсортированным списком значений.

    Scenarios:
        - запись версии конфига media

    Args:
        image_kind_rules: Правила вида-картинки

    Returns:
        Правила в форме хранения
    """
    return {
        "max_size_bytes": image_kind_rules.max_size_bytes,
        "formats": sorted(format_.value for format_ in image_kind_rules.formats),
        "min_side": image_kind_rules.min_side,
    }


def _image_kind_rules_from_json(stored_rules: DictStrAny) -> ImageKindRules:
    """
    Собирает правила вида-картинки из формы хранения; ключи, которых правила не знают, не читаются.

    Scenarios:
        - любое чтение конфига media

    Args:
        stored_rules: Правила вида-картинки в форме хранения

    Returns:
        Правила вида-картинки

    Raises:
        KeyError: Нет поля правил
        ValueError: Формат файла, которого нет в перечислении
        FieldTypeError: Поле не того типа
    """
    return ImageKindRules(
        max_size_bytes=stored_rules["max_size_bytes"],
        formats=frozenset(ImageFormatEnum(value) for value in stored_rules["formats"]),
        min_side=stored_rules["min_side"],
    )
