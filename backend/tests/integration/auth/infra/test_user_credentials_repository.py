import datetime as dt
from collections.abc import Awaitable, Callable
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.domain.enums import ChallengeTypeEnum, UserPlanEnum, UserRoleEnum
from app.auth.exceptions import EmailAlreadyExistError, UsernameAlreadyExistError
from app.auth.infra.repositories import ChallengeRepository, UserCredentialsRepository
from app.shared.infra.db.postgres.exceptions import StaleRowVersionError
from tests.builders import make_challenge, make_user_credentials

_VERIFIED_AT: Final[dt.datetime] = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)


async def test_insert_then_find_user_credentials_by_user_id_roundtrip(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Insert и commit → поиск по user_id отдаёт ту же сущность."""
    user_id = uuid4()
    user_credentials_entity = make_user_credentials(
        user_id=user_id,
        email="uc-roundtrip@example.com",
        username="uc_roundtrip",
        role=UserRoleEnum.ADMIN,
        plan=UserPlanEnum.PREMIUM,
    )
    async with session_factory() as writer:
        await UserCredentialsRepository(writer).insert_user_credentials(user_credentials_entity)
        await writer.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_user_id(user_id)

    assert found is not None
    assert found.user_id == user_id
    assert found.email == "uc-roundtrip@example.com"
    assert found.username == "uc_roundtrip"
    assert found.password.hash == user_credentials_entity.password.hash
    assert found.role is UserRoleEnum.ADMIN
    assert found.plan is UserPlanEnum.PREMIUM
    assert found.email_verified_at is None


@pytest.mark.parametrize("lookup_email", ["first@example.com", "FIRST@EXAMPLE.COM", "First@Example.com"])
async def test_find_user_credentials_by_email_ignores_case(
    session_factory: async_sessionmaker[AsyncSession],
    lookup_email: str,
) -> None:
    """Запись находится по email в любом регистре; соседи не задеты."""
    user_id = uuid4()
    async with session_factory() as writer:
        repository = UserCredentialsRepository(writer)
        await repository.insert_user_credentials(
            make_user_credentials(user_id=user_id, email="first@example.com", username="first")
        )
        await repository.insert_user_credentials(make_user_credentials(email="second@example.com", username="second"))
        await writer.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_email(lookup_email)

    assert found is not None
    assert found.user_id == user_id


@pytest.mark.parametrize("lookup_username", ["Neo", "neo", "NEO"])
async def test_find_user_credentials_by_username_ignores_case(
    session_factory: async_sessionmaker[AsyncSession],
    lookup_username: str,
) -> None:
    """Запись находится по username в любом регистре; соседи не задеты."""
    user_id = uuid4()
    async with session_factory() as writer:
        repository = UserCredentialsRepository(writer)
        await repository.insert_user_credentials(
            make_user_credentials(user_id=user_id, email="neo@example.com", username="Neo")
        )
        await repository.insert_user_credentials(make_user_credentials(email="trinity@example.com", username="Trinity"))
        await writer.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_username(lookup_username)

    assert found is not None
    assert found.user_id == user_id


@pytest.mark.parametrize("login", ["neo@example.com", "NEO@Example.com", "neo", "NEO"])
async def test_find_user_credentials_by_login_matches_email_or_username_ignoring_case(
    session_factory: async_sessionmaker[AsyncSession],
    login: str,
) -> None:
    """Учётка находится и по email, и по username в любом регистре."""
    user_id = uuid4()
    async with session_factory() as writer:
        repository = UserCredentialsRepository(writer)
        await repository.insert_user_credentials(
            make_user_credentials(user_id=user_id, email="neo@example.com", username="Neo")
        )
        await repository.insert_user_credentials(make_user_credentials(email="trinity@example.com", username="Trinity"))
        await writer.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_login(login)

    assert found is not None
    assert found.user_id == user_id


async def test_find_user_credentials_by_login_prefers_email_owner_over_matching_username(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Логин — чей-то email и одновременно чужой username → возвращается владелец email."""
    email_owner_id = uuid4()
    async with session_factory() as writer:
        repository = UserCredentialsRepository(writer)
        await repository.insert_user_credentials(
            make_user_credentials(user_id=email_owner_id, email="bob@example.com", username="bob")
        )
        await repository.insert_user_credentials(
            make_user_credentials(email="other@example.com", username="bob@example.com")
        )
        await writer.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_login("BOB@example.com")

    assert found is not None
    assert found.user_id == email_owner_id


async def test_find_user_credentials_by_email_username_or_login_no_match_returns_none(
    db_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Поиск без совпадений возвращает ``None``, а не чужую учётку."""
    await seed_user_credentials()
    repository = UserCredentialsRepository(db_session)

    assert await repository.find_user_credentials_by_email("nobody@example.com") is None
    assert await repository.find_user_credentials_by_username("nobody") is None
    assert await repository.find_user_credentials_by_login("nobody") is None


async def test_insert_user_credentials_email_differing_only_by_case_raises_email_already_exist(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Email другого регистра упирается в индекс по ``lower(email)`` → ``EmailAlreadyExistError``."""
    existing = make_user_credentials(email="dup@example.com", username="original_user")
    async with session_factory() as writer:
        await UserCredentialsRepository(writer).insert_user_credentials(existing)
        await writer.commit()

    duplicate = make_user_credentials(email="DUP@Example.com", username="another_user")
    async with session_factory() as writer:
        with pytest.raises(EmailAlreadyExistError):
            await UserCredentialsRepository(writer).insert_user_credentials(duplicate)


async def test_insert_user_credentials_username_differing_only_by_case_raises_username_already_exist(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Username другого регистра упирается в индекс по ``lower(username)`` → ``UsernameAlreadyExistError``."""
    existing = make_user_credentials(email="original@example.com", username="dup_user")
    async with session_factory() as writer:
        await UserCredentialsRepository(writer).insert_user_credentials(existing)
        await writer.commit()

    duplicate = make_user_credentials(email="another@example.com", username="DUP_User")
    async with session_factory() as writer:
        with pytest.raises(UsernameAlreadyExistError):
            await UserCredentialsRepository(writer).insert_user_credentials(duplicate)


async def test_insert_user_credentials_duplicate_user_id_raises_integrity_error(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Конфликт не по email и не по username — дубль первичного ключа — остаётся ``IntegrityError``."""
    user_id = uuid4()
    async with session_factory() as writer:
        await UserCredentialsRepository(writer).insert_user_credentials(
            make_user_credentials(user_id=user_id, email="pk-first@example.com", username="pk_first"),
        )
        await writer.commit()

    duplicate = make_user_credentials(user_id=user_id, email="pk-second@example.com", username="pk_second")
    async with session_factory() as writer:
        with pytest.raises(IntegrityError):
            await UserCredentialsRepository(writer).insert_user_credentials(duplicate)


async def test_update_user_credentials_by_user_id_persists_email_verified_at(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Изменённый ``email_verified_at`` виден из новой сессии; соседняя учётка прежняя."""
    user_id = uuid4()
    neighbour_id = uuid4()
    await seed_user_credentials(user_id=neighbour_id, email="uc-neighbour@example.com", username="uc_neighbour")
    user_credentials_entity = make_user_credentials(
        user_id=user_id, email="uc-update@example.com", username="uc_update"
    )
    async with session_factory() as writer:
        await UserCredentialsRepository(writer).insert_user_credentials(user_credentials_entity)
        await writer.commit()

    verified = make_user_credentials(
        user_id=user_id,
        email="uc-update@example.com",
        username="uc_update",
        email_verified_at=_VERIFIED_AT,
        version=2,
    )
    async with session_factory() as writer:
        await UserCredentialsRepository(writer).update_user_credentials_by_user_id(verified)
        await writer.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_user_id(user_id)
        found_neighbour = await UserCredentialsRepository(reader).find_user_credentials_by_user_id(neighbour_id)

    assert found_neighbour is not None
    assert found_neighbour.email_verified_at is None
    assert found is not None
    assert found.email_verified_at == _VERIFIED_AT


@pytest.mark.parametrize("stale_version", [1, 3], ids=["same-as-stored", "skips-a-version"])
async def test_update_user_credentials_by_user_id_version_not_next_to_stored_raises_stale(
    session_factory: async_sessionmaker[AsyncSession],
    stale_version: int,
) -> None:
    """Версия сущности не на единицу выше записанной → ``StaleRowVersionError``, строка прежняя."""
    user_id = uuid4()
    async with session_factory() as writer:
        await UserCredentialsRepository(writer).insert_user_credentials(
            make_user_credentials(user_id=user_id, email="uc-stale@example.com", username="uc_stale"),
        )
        await writer.commit()

    stale = make_user_credentials(
        user_id=user_id,
        email="uc-stale@example.com",
        username="uc_stale",
        email_verified_at=_VERIFIED_AT,
        version=stale_version,
    )
    async with session_factory() as writer:
        with pytest.raises(StaleRowVersionError):
            await UserCredentialsRepository(writer).update_user_credentials_by_user_id(stale)

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_user_id(user_id)

    assert found is not None
    assert found.email_verified_at is None
    assert found.version == 1


async def test_find_user_credentials_by_user_ids_returns_matching_rows_incl_deleted(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Строки по набору id, удалённые тоже; неизвестный id пропущен."""
    active_entity = make_user_credentials(email="uc-ids-active@example.com", username="uc_ids_active")
    deleted_entity = make_user_credentials(
        email="uc-ids-deleted@example.com",
        username="uc_ids_deleted",
        deleted_at=_VERIFIED_AT,
    )
    other_entity = make_user_credentials(email="uc-ids-other@example.com", username="uc_ids_other")
    async with session_factory() as writer:
        for user_credentials_entity in (active_entity, deleted_entity, other_entity):
            await UserCredentialsRepository(writer).insert_user_credentials(user_credentials_entity)

        await writer.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_user_ids(
            frozenset({active_entity.user_id, deleted_entity.user_id, uuid4()}),
        )

    assert {(entity.user_id, entity.is_deleted) for entity in found} == {
        (active_entity.user_id, False),
        (deleted_entity.user_id, True),
    }


async def test_find_user_credentials_by_user_id_for_update_locks_row(
    session_factory: async_sessionmaker[AsyncSession],
    contender_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Row-лок реальный: второй такой же поиск ждёт конца первой транзакции."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="uc-lock@example.com", username="uc_lock")

    async with session_factory() as holder:
        locked = await UserCredentialsRepository(holder).find_user_credentials_by_user_id_for_update(user_id)
        assert locked is not None

        with pytest.raises(OperationalError):
            await UserCredentialsRepository(contender_session).find_user_credentials_by_user_id_for_update(user_id)


async def test_find_user_credentials_by_user_id_for_update_lets_referencing_row_insert(
    session_factory: async_sessionmaker[AsyncSession],
    contender_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Row-лок учётки не блокирует вставку строки, ссылающейся на неё по FK (проверка FK берёт ``FOR KEY SHARE``)."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="uc-fk@example.com", username="uc_fk")

    async with session_factory() as holder:
        locked = await UserCredentialsRepository(holder).find_user_credentials_by_user_id_for_update(user_id)
        assert locked is not None

        await ChallengeRepository(contender_session).insert_challenge(make_challenge(user_id=user_id))
        await contender_session.commit()

    async with session_factory() as reader:
        found = await ChallengeRepository(reader).find_active_challenge_for_update(
            user_id=user_id,
            challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        )

    assert found is not None
