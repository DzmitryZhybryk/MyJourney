import dataclasses
import datetime as dt
import re
from typing import Final

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.application.schemas.commands import SeedAuthConfigCommand
from app.auth.application.services.auth_config import AuthConfigService
from app.auth.infra.models import AuthConfigVersion
from app.auth.infra.repositories import AuthConfigRepository
from app.auth.infra.uow import AuthUnitOfWork
from app.shared.versioned_config import ConfigUnreadableError, ConfigVersionConflictError
from tests.builders import ADMIN_ID, make_auth_config_entity, make_auth_config_snapshot

_CREATED_AT: Final[dt.datetime] = dt.datetime(2026, 12, 7, tzinfo=dt.UTC)


async def test_find_latest_auth_config_empty_table_returns_none(db_session: AsyncSession) -> None:
    """Пустая таблица — конфиг ещё не записан."""
    assert await AuthConfigRepository(db_session).find_latest_auth_config() is None


async def test_find_latest_auth_config_returns_highest_version_with_snapshot(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Последняя версия — с наибольшим номером; снапшот и время записи читаются теми, что поставила сущность."""
    edited = make_auth_config_snapshot(max_attempts=7)
    async with session_factory() as session:
        repository = AuthConfigRepository(session)
        await repository.insert_auth_config(make_auth_config_entity())
        await repository.insert_auth_config(
            make_auth_config_entity(version=2, snapshot=edited, created_at=_CREATED_AT, created_by=ADMIN_ID)
        )
        await session.commit()

    async with session_factory() as reader:
        latest = await AuthConfigRepository(reader).find_latest_auth_config()

    assert latest is not None
    assert (latest.version, latest.snapshot, latest.created_at, latest.created_by) == (
        2,
        edited,
        _CREATED_AT,
        ADMIN_ID,
    )


async def test_find_latest_auth_config_row_with_unknown_keys_returns_snapshot(db_session: AsyncSession) -> None:
    """Ключи, которых снапшот не знает, — группа и поле внутри группы — чтению не мешают."""
    snapshot = make_auth_config_snapshot()
    config = dataclasses.asdict(snapshot)
    config["retired_group"] = {"ttl_days": 1}
    config["refresh_token"]["retired_field"] = True
    await db_session.execute(sa.insert(AuthConfigVersion).values(version=1, created_at=_CREATED_AT, config=config))

    latest = await AuthConfigRepository(db_session).find_latest_auth_config()

    assert latest is not None
    assert latest.snapshot == snapshot


@pytest.mark.parametrize(
    ("group", "field", "error_field"),
    [
        ("email_verification", "max_attempts", "EmailVerificationRules.max_attempts"),
        ("refresh_token", "ttl_days", "RefreshTokenRules.ttl_days"),
        ("refresh_token", "reuse_window_seconds", "RefreshTokenRules.reuse_window_seconds"),
    ],
    ids=["email-verification", "refresh-token", "reuse-window"],
)
async def test_find_latest_auth_config_row_with_wrong_type_raises_config_unreadable(
    db_session: AsyncSession, group: str, field: str, error_field: str
) -> None:
    """Число строкой в JSON — ошибка чтения с таблицей, версией и полем, а не правило со строкой внутри."""
    config = dataclasses.asdict(make_auth_config_snapshot())
    config[group][field] = "5"
    await db_session.execute(sa.insert(AuthConfigVersion).values(version=1, created_at=_CREATED_AT, config=config))

    with pytest.raises(
        ConfigUnreadableError,
        match=rf"table='auth_config', version=1, cause=FieldTypeError\(.*{re.escape(error_field)}",
    ):
        await AuthConfigRepository(db_session).find_latest_auth_config()


async def test_find_latest_auth_config_group_not_object_raises_config_unreadable(db_session: AsyncSession) -> None:
    """Число на месте группы полей — ошибка чтения, а не ``TypeError`` без таблицы и версии."""
    config = dataclasses.asdict(make_auth_config_snapshot())
    config["refresh_token"] = 30
    await db_session.execute(sa.insert(AuthConfigVersion).values(version=1, created_at=_CREATED_AT, config=config))

    with pytest.raises(ConfigUnreadableError, match=r"table='auth_config', version=1, cause=TypeError\("):
        await AuthConfigRepository(db_session).find_latest_auth_config()


async def test_insert_auth_config_existing_version_raises_conflict(db_session: AsyncSession) -> None:
    """Повтор номера версии — нарушение первичного ключа, переведённое в конфликт конфига."""
    repository = AuthConfigRepository(db_session)
    await repository.insert_auth_config(make_auth_config_entity())

    with pytest.raises(ConfigVersionConflictError):
        await repository.insert_auth_config(make_auth_config_entity(created_by=ADMIN_ID))


async def test_seed_auth_config_second_run_keeps_first_config(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Повторный деплой не перезаписывает конфиг: в таблице остаётся одна версия от первого seed."""
    for max_attempts in (4, 6):
        async with session_factory() as session:
            await AuthConfigService(AuthUnitOfWork(session)).seed_auth_config(
                SeedAuthConfigCommand(make_auth_config_snapshot(max_attempts=max_attempts))
            )

    async with session_factory() as reader:
        latest = await AuthConfigRepository(reader).find_latest_auth_config()

    assert latest is not None
    assert (latest.version, latest.snapshot.email_verification.max_attempts) == (1, 4)


async def test_seed_auth_config_latest_row_of_old_shape_fails_and_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Строка формы, которую код уже не читает, останавливает seed, а не затирается начальными значениями."""
    old_shape_snapshot = dataclasses.asdict(make_auth_config_snapshot())
    del old_shape_snapshot["email_verification"]["max_attempts"]
    async with session_factory() as session:
        await session.execute(
            sa.insert(AuthConfigVersion).values(version=1, created_at=_CREATED_AT, config=old_shape_snapshot)
        )
        await session.commit()

    async with session_factory() as session:
        with pytest.raises(ConfigUnreadableError, match=re.escape("cause=KeyError('max_attempts')")):
            await AuthConfigService(AuthUnitOfWork(session)).seed_auth_config(
                SeedAuthConfigCommand(make_auth_config_snapshot())
            )

    async with session_factory() as reader:
        versions = (await reader.scalars(sa.select(AuthConfigVersion.version))).all()

    assert versions == [1]
