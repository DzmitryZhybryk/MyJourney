import dataclasses
import datetime as dt
import re
from typing import Final

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.shared.versioned_config import ConfigUnreadableError, ConfigVersionConflictError
from app.users.application.schemas.commands import SeedUsersConfigCommand
from app.users.application.services.users_config import UsersConfigService
from app.users.infra.models import UsersConfigVersion
from app.users.infra.repositories import UsersConfigRepository
from app.users.infra.uow import UserUnitOfWork
from tests.builders import ADMIN_ID, make_users_config_entity, make_users_config_snapshot

_CREATED_AT: Final[dt.datetime] = dt.datetime(2026, 12, 7, tzinfo=dt.UTC)


async def test_find_latest_users_config_empty_table_returns_none(db_session: AsyncSession) -> None:
    """Пустая таблица — конфиг ещё не записан."""
    assert await UsersConfigRepository(db_session).find_latest_users_config() is None


async def test_find_latest_users_config_returns_highest_version_with_snapshot(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Последняя версия — с наибольшим номером; снапшот и время записи читаются теми, что поставила сущность."""
    edited = make_users_config_snapshot(event_retention_days=30)
    async with session_factory() as session:
        repository = UsersConfigRepository(session)
        await repository.insert_users_config(make_users_config_entity())
        await repository.insert_users_config(
            make_users_config_entity(version=2, snapshot=edited, created_at=_CREATED_AT, created_by=ADMIN_ID)
        )
        await session.commit()

    async with session_factory() as reader:
        latest = await UsersConfigRepository(reader).find_latest_users_config()

    assert latest is not None
    assert (latest.version, latest.snapshot, latest.created_at, latest.created_by) == (
        2,
        edited,
        _CREATED_AT,
        ADMIN_ID,
    )


async def test_find_latest_users_config_row_with_unknown_keys_returns_snapshot(db_session: AsyncSession) -> None:
    """Ключи, которых снапшот не знает, — группа и поле внутри группы — чтению не мешают."""
    snapshot = make_users_config_snapshot()
    config = dataclasses.asdict(snapshot)
    config["retired_group"] = {"ttl_days": 1}
    config["outbox_event"]["retired_field"] = True
    await db_session.execute(sa.insert(UsersConfigVersion).values(version=1, created_at=_CREATED_AT, config=config))

    latest = await UsersConfigRepository(db_session).find_latest_users_config()

    assert latest is not None
    assert latest.snapshot == snapshot


@pytest.mark.parametrize(
    ("outbox_event", "cause"),
    [
        ({"retention_days": "5"}, r"FieldTypeError\(.*OutboxEventRules\.retention_days"),
        (30, r"TypeError\("),
    ],
    ids=["number-as-string", "group-not-object"],
)
async def test_find_latest_users_config_row_with_wrong_type_raises_config_unreadable(
    db_session: AsyncSession, outbox_event: object, cause: str
) -> None:
    """Не тот тип в JSON — ошибка чтения с таблицей, версией и причиной, а не правило с чужим значением внутри."""
    await db_session.execute(
        sa.insert(UsersConfigVersion).values(version=1, created_at=_CREATED_AT, config={"outbox_event": outbox_event})
    )

    with pytest.raises(ConfigUnreadableError, match=rf"table='users_config', version=1, cause={cause}"):
        await UsersConfigRepository(db_session).find_latest_users_config()


async def test_insert_users_config_existing_version_raises_conflict(db_session: AsyncSession) -> None:
    """Повтор номера версии — нарушение первичного ключа, переведённое в конфликт конфига."""
    repository = UsersConfigRepository(db_session)
    await repository.insert_users_config(make_users_config_entity())

    with pytest.raises(ConfigVersionConflictError):
        await repository.insert_users_config(make_users_config_entity(created_by=ADMIN_ID))


async def test_seed_users_config_latest_row_of_old_shape_fails_and_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Строка формы, которую код уже не читает, останавливает seed, а не затирается начальными значениями."""
    async with session_factory() as session:
        await session.execute(
            sa.insert(UsersConfigVersion).values(version=1, created_at=_CREATED_AT, config={"outbox_event": {}})
        )
        await session.commit()

    async with session_factory() as session:
        with pytest.raises(ConfigUnreadableError, match=re.escape("cause=KeyError('retention_days')")):
            await UsersConfigService(UserUnitOfWork(session)).seed_users_config(
                SeedUsersConfigCommand(make_users_config_snapshot())
            )

    async with session_factory() as reader:
        versions = (await reader.scalars(sa.select(UsersConfigVersion.version))).all()

    assert versions == [1]
