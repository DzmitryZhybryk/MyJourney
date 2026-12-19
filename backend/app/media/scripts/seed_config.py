"""CLI начального конфига media: ``python -m app.media.scripts.seed_config``."""

import asyncio
from typing import Final

from app.media.application.schemas.commands import SeedMediaConfigCommand
from app.media.application.services.media_config import MediaConfigService
from app.media.domain.enums import ImageFormatEnum, VideoFormatEnum
from app.media.domain.value_objects import ImageKindRules, MediaConfigSnapshot, VideoKindRules
from app.media.infra.uow import MediaUnitOfWork
from app.shared.enums import AppEnvEnum
from app.shared.infra.db.postgres.component import SessionMaker, SqlAlchemyComponent
from app.shared.infra.di.lifecycle import run_components
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.logging import configure_logging
from app.shared.settings import settings

_IMAGE_FORMATS: Final[frozenset[ImageFormatEnum]] = frozenset(
    {
        ImageFormatEnum.JPEG,
        ImageFormatEnum.PNG,
        ImageFormatEnum.WEBP,
        ImageFormatEnum.HEIC,
        ImageFormatEnum.HEIF,
    }
)

DEFAULT_SNAPSHOT: Final[MediaConfigSnapshot] = MediaConfigSnapshot(
    avatar=ImageKindRules(
        max_size_bytes=30 * 1024 * 1024,
        formats=_IMAGE_FORMATS,
        min_side=512,
    ),
    journey_photo=ImageKindRules(
        max_size_bytes=30 * 1024 * 1024,
        formats=_IMAGE_FORMATS,
        min_side=1280,
    ),
    journey_video=VideoKindRules(
        max_size_bytes=200 * 1024 * 1024,
        formats=frozenset({VideoFormatEnum.MP4, VideoFormatEnum.QUICKTIME}),
    ),
)


async def main() -> None:
    """
    Записывает начальный конфиг media, если конфига ещё нет.

    Scenarios:
        - начальное значение конфига при развёртывании, до старта приложения
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))

    registry = ComponentRegistry()
    async with (
        run_components(components=[SqlAlchemyComponent(settings)], registry=registry),
        registry.get(SessionMaker)() as session,
    ):
        media_config_service = MediaConfigService(MediaUnitOfWork(session))
        await media_config_service.seed_media_config(SeedMediaConfigCommand(DEFAULT_SNAPSHOT))


if __name__ == "__main__":
    asyncio.run(main())
