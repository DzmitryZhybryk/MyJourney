import datetime as dt
import re
from typing import Final

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.media.application.schemas.commands import SeedMediaConfigCommand
from app.media.application.services.media_config import MediaConfigService
from app.media.infra.models import MediaConfigVersion
from app.media.infra.repositories import MediaConfigRepository
from app.media.infra.uow import MediaUnitOfWork
from app.shared.domain.exceptions import FieldTypeError
from app.shared.types import DictStrAny
from app.shared.versioned_config import ConfigUnreadableError, ConfigVersionConflictError
from tests.builders import ADMIN_ID, make_media_config_entity, make_media_config_snapshot

_CREATED_AT: Final[dt.datetime] = dt.datetime(2026, 12, 7, tzinfo=dt.UTC)


def _stored_config() -> DictStrAny:
    """``make_media_config_snapshot()`` в форме хранения — той, что уже лежит в базах; новый словарь на вызов."""
    return {
        "avatar": {
            "max_size_bytes": 31_457_280,
            "formats": ["image/heic", "image/heif", "image/jpeg", "image/png", "image/webp"],
            "min_side": 512,
        },
        "journey_photo": {
            "max_size_bytes": 31_457_280,
            "formats": ["image/heic", "image/heif", "image/jpeg", "image/png", "image/webp"],
            "min_side": 1280,
        },
        "journey_video": {"max_size_bytes": 209_715_200, "formats": ["video/mp4", "video/quicktime"]},
    }


async def test_find_latest_media_config_empty_table_returns_none(db_session: AsyncSession) -> None:
    """Пустая таблица — конфиг ещё не записан."""
    assert await MediaConfigRepository(db_session).find_latest_media_config() is None


async def test_find_latest_media_config_returns_highest_version_with_snapshot(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Последняя версия — с наибольшим номером; снапшот и время записи читаются теми, что поставила сущность."""
    edited = make_media_config_snapshot(avatar_max_size_bytes=1_000)
    async with session_factory() as session:
        repository = MediaConfigRepository(session)
        await repository.insert_media_config(make_media_config_entity())
        await repository.insert_media_config(
            make_media_config_entity(version=2, snapshot=edited, created_at=_CREATED_AT, created_by=ADMIN_ID)
        )
        await session.commit()

    async with session_factory() as reader:
        latest = await MediaConfigRepository(reader).find_latest_media_config()

    assert latest is not None
    assert (latest.version, latest.snapshot, latest.created_at, latest.created_by) == (
        2,
        edited,
        _CREATED_AT,
        ADMIN_ID,
    )


async def test_insert_media_config_writes_stored_form_with_sorted_formats(db_session: AsyncSession) -> None:
    """Форма JSON та же, что у уже записанных строк; форматы — отсортированным списком, одинаково в любом процессе."""
    await MediaConfigRepository(db_session).insert_media_config(make_media_config_entity())

    stored = await db_session.scalar(sa.select(MediaConfigVersion.config))

    assert stored == _stored_config()


async def test_find_latest_media_config_row_with_unknown_keys_returns_snapshot(db_session: AsyncSession) -> None:
    """Ключи, которых снапшот не знает, — вид файла и поле внутри вида — чтению не мешают."""
    config = _stored_config()
    config["retired_kind"] = {"max_size_bytes": 1}
    config["avatar"]["retired_field"] = True
    await db_session.execute(sa.insert(MediaConfigVersion).values(version=1, created_at=_CREATED_AT, config=config))

    latest = await MediaConfigRepository(db_session).find_latest_media_config()

    assert latest is not None
    assert latest.snapshot == make_media_config_snapshot()


@pytest.mark.parametrize(
    ("kind", "field", "value", "cause", "detail"),
    [
        ("avatar", "min_side", "512", FieldTypeError, "ImageKindRules.min_side"),
        ("journey_video", "max_size_bytes", True, FieldTypeError, "VideoKindRules.max_size_bytes"),
        ("journey_video", "formats", ["video/avi"], ValueError, "video/avi"),
        ("journey_video", "formats", 5, TypeError, "not iterable"),
    ],
    ids=["number-as-string", "bool-as-number", "unknown-format", "formats-not-list"],
)
async def test_find_latest_media_config_row_with_unreadable_value_raises_config_unreadable(
    db_session: AsyncSession, kind: str, field: str, value: object, cause: type[Exception], detail: str
) -> None:
    """Значение не той формы или формат вне перечисления — ошибка чтения с таблицей, версией и причиной."""
    config = _stored_config()
    config[kind][field] = value
    await db_session.execute(sa.insert(MediaConfigVersion).values(version=1, created_at=_CREATED_AT, config=config))

    with pytest.raises(
        ConfigUnreadableError,
        match=rf"table='media_config', version=1, cause={cause.__name__}\(.*{re.escape(detail)}",
    ):
        await MediaConfigRepository(db_session).find_latest_media_config()


async def test_insert_media_config_existing_version_raises_conflict(db_session: AsyncSession) -> None:
    """Повтор номера версии — нарушение первичного ключа, переведённое в конфликт конфига."""
    repository = MediaConfigRepository(db_session)
    await repository.insert_media_config(make_media_config_entity())

    with pytest.raises(ConfigVersionConflictError):
        await repository.insert_media_config(make_media_config_entity(created_by=ADMIN_ID))


async def test_seed_media_config_second_run_keeps_edited_config(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Повторный деплой не перезаписывает конфиг: в таблице остаётся одна версия от первого seed."""
    for avatar_max_size_bytes in (1_000, 2_000):
        async with session_factory() as session:
            await MediaConfigService(MediaUnitOfWork(session)).seed_media_config(
                SeedMediaConfigCommand(make_media_config_snapshot(avatar_max_size_bytes=avatar_max_size_bytes))
            )

    async with session_factory() as reader:
        latest = await MediaConfigRepository(reader).find_latest_media_config()

    assert latest is not None
    assert (latest.version, latest.snapshot.avatar.max_size_bytes) == (1, 1_000)


async def test_seed_media_config_latest_row_of_old_shape_fails_and_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Строка формы, которую код уже не читает, останавливает seed, а не затирается начальными значениями."""
    old_shape_config = _stored_config()
    del old_shape_config["avatar"]["min_side"]
    async with session_factory() as session:
        await session.execute(
            sa.insert(MediaConfigVersion).values(version=1, created_at=_CREATED_AT, config=old_shape_config)
        )
        await session.commit()

    async with session_factory() as session:
        with pytest.raises(ConfigUnreadableError, match=re.escape("cause=KeyError('min_side')")):
            await MediaConfigService(MediaUnitOfWork(session)).seed_media_config(
                SeedMediaConfigCommand(make_media_config_snapshot())
            )

    async with session_factory() as reader:
        versions = (await reader.scalars(sa.select(MediaConfigVersion.version))).all()

    assert versions == [1]
