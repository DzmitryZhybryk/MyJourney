import json

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.application.schemas.commands import SeedAuthConfigCommand
from app.auth.application.services.auth_config import AuthConfigService
from app.auth.infra.repositories import AuthConfigRepository
from app.auth.infra.uow import AuthUnitOfWork
from app.shared.versioned_config import ConfigVersionConflictError
from tests.builders import ADMIN_ID, make_auth_config_snapshot


async def test_find_latest_auth_config_empty_table_returns_none(db_session: AsyncSession) -> None:
    """Пустая таблица — конфиг ещё не записан."""
    assert await AuthConfigRepository(db_session).find_latest_auth_config() is None


async def test_find_latest_auth_config_returns_highest_version_with_snapshot(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Последняя версия — с наибольшим номером; снапшот читается из JSONB той же моделью."""
    edited = make_auth_config_snapshot(max_attempts=7)
    async with session_factory() as session:
        repository = AuthConfigRepository(session)
        await repository.insert_auth_config(version=1, snapshot=make_auth_config_snapshot(), created_by=None)
        await repository.insert_auth_config(version=2, snapshot=edited, created_by=ADMIN_ID)
        await session.commit()

    async with session_factory() as reader:
        latest = await AuthConfigRepository(reader).find_latest_auth_config()

    assert latest is not None
    assert (latest.version, latest.snapshot, latest.created_by) == (2, edited, ADMIN_ID)
    assert latest.created_at.tzinfo is not None


async def test_insert_auth_config_existing_version_raises_conflict(db_session: AsyncSession) -> None:
    """Повтор номера версии — нарушение первичного ключа, переведённое в конфликт конфига."""
    repository = AuthConfigRepository(db_session)
    await repository.insert_auth_config(version=1, snapshot=make_auth_config_snapshot(), created_by=None)

    with pytest.raises(ConfigVersionConflictError):
        await repository.insert_auth_config(version=1, snapshot=make_auth_config_snapshot(), created_by=ADMIN_ID)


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
    old_shape_snapshot = make_auth_config_snapshot().model_dump(mode="json")
    del old_shape_snapshot["email_verification"]["max_attempts"]
    async with session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO auth.auth_config (version, created_at, config) VALUES (1, now(), CAST(:config AS jsonb))"
            ),
            {"config": json.dumps(old_shape_snapshot)},
        )
        await session.commit()

    async with session_factory() as session:
        with pytest.raises(ValidationError):
            await AuthConfigService(AuthUnitOfWork(session)).seed_auth_config(
                SeedAuthConfigCommand(make_auth_config_snapshot())
            )

    async with session_factory() as reader:
        versions = (await reader.scalars(text("SELECT version FROM auth.auth_config"))).all()

    assert versions == [1]
