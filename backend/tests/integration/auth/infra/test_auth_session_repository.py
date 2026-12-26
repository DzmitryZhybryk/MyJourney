import datetime as dt
from collections.abc import Awaitable, Callable
from typing import Final
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.domain.entities import AuthSessionEntity
from app.auth.infra.models import AuthSession
from app.auth.infra.repositories import AuthSessionRepository, RefreshTokenRepository
from tests.builders import make_auth_session, make_refresh_token

_CREATED_AT: Final[dt.datetime] = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
_EXPIRES_AT: Final[dt.datetime] = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
_PROLONGED_TO: Final[dt.datetime] = dt.datetime(2031, 1, 1, tzinfo=dt.UTC)
_REVOKED_AT: Final[dt.datetime] = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)
_DELETE_MOMENT: Final[dt.datetime] = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)


async def test_insert_then_find_auth_session_by_id_for_update_roundtrip(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Insert и commit → поиск по id из новой сессии отдаёт ту же сущность со всеми полями."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="as-roundtrip@example.com", username="as_roundtrip")
    auth_session_entity = make_auth_session(user_id=user_id, created_at=_CREATED_AT, expires_at=_EXPIRES_AT)
    async with session_factory() as writer:
        await AuthSessionRepository(writer).insert_auth_session(auth_session_entity)
        await writer.commit()

    async with session_factory() as reader:
        found = await AuthSessionRepository(reader).find_auth_session_by_id_for_update(auth_session_entity.session_id)

    assert found is not None
    assert found.session_id == auth_session_entity.session_id
    assert found.user_id == user_id
    assert found.created_at == _CREATED_AT
    assert found.expires_at == _EXPIRES_AT
    assert found.revoked_at is None


async def test_find_auth_session_by_id_for_update_unknown_id_returns_none(
    db_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Поиск по несуществующему id возвращает ``None``, а не соседнюю сессию."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id)
    await seed_auth_session(user_id=user_id)

    found = await AuthSessionRepository(db_session).find_auth_session_by_id_for_update(uuid4())

    assert found is None


async def test_update_auth_session_by_id_persists_expiry_and_revocation(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Изменённые ``expires_at`` и ``revoked_at`` записаны, владелец и время создания прежние; соседняя не тронута."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="as-update@example.com", username="as_update")
    auth_session_entity = await seed_auth_session(user_id=user_id, expires_at=_EXPIRES_AT)
    neighbour = await seed_auth_session(user_id=user_id, expires_at=_EXPIRES_AT)
    changed_session = make_auth_session(
        session_id=auth_session_entity.session_id,
        user_id=user_id,
        created_at=auth_session_entity.created_at,
        expires_at=_PROLONGED_TO,
        revoked_at=_REVOKED_AT,
    )
    async with session_factory() as writer:
        await AuthSessionRepository(writer).update_auth_session_by_id(changed_session)
        await writer.commit()

    async with session_factory() as reader:
        found = await AuthSessionRepository(reader).find_auth_session_by_id_for_update(auth_session_entity.session_id)
        found_neighbour = await AuthSessionRepository(reader).find_auth_session_by_id_for_update(neighbour.session_id)

    assert found_neighbour is not None
    assert (found_neighbour.expires_at, found_neighbour.revoked_at) == (_EXPIRES_AT, None)
    assert found is not None
    assert found.user_id == user_id
    assert found.created_at == auth_session_entity.created_at
    assert found.expires_at == _PROLONGED_TO
    assert found.revoked_at == _REVOKED_AT


async def test_find_auth_session_by_id_for_update_locks_row(
    session_factory: async_sessionmaker[AsyncSession],
    contender_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Второе обновление той же сессии ждёт конца первой транзакции."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="as-lock@example.com", username="as_lock")
    auth_session_entity = await seed_auth_session(user_id=user_id)

    async with session_factory() as holder:
        locked = await AuthSessionRepository(holder).find_auth_session_by_id_for_update(auth_session_entity.session_id)
        assert locked is not None

        with pytest.raises(OperationalError):
            await AuthSessionRepository(contender_session).find_auth_session_by_id_for_update(
                auth_session_entity.session_id
            )


async def test_find_auth_session_by_id_for_update_lets_token_insert_into_locked_session(
    session_factory: async_sessionmaker[AsyncSession],
    contender_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Лок сессии не блокирует FK-проверку вставки её токена в другой транзакции."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="as-fk@example.com", username="as_fk")
    auth_session_entity = await seed_auth_session(user_id=user_id)

    async with session_factory() as holder:
        locked = await AuthSessionRepository(holder).find_auth_session_by_id_for_update(auth_session_entity.session_id)
        assert locked is not None

        await RefreshTokenRepository(contender_session).insert_refresh_token(
            make_refresh_token(session_id=auth_session_entity.session_id, token_hash="fk-under-lock"),
        )
        await contender_session.flush()


async def test_delete_auth_sessions_expired_before_deletes_only_sessions_expired_before_moment(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Удаляются сессии с ``expires_at`` раньше момента, отозванные тоже; на моменте и позже остаются."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="as-delete@example.com", username="as_delete")
    hour = dt.timedelta(hours=1)
    await seed_auth_session(user_id=user_id, expires_at=_DELETE_MOMENT - hour)
    await seed_auth_session(user_id=user_id, expires_at=_DELETE_MOMENT - hour, revoked_at=_REVOKED_AT - hour)
    at_moment = await seed_auth_session(user_id=user_id, expires_at=_DELETE_MOMENT)
    live_revoked = await seed_auth_session(user_id=user_id, expires_at=_DELETE_MOMENT + hour, revoked_at=_REVOKED_AT)

    async with session_factory() as deleter:
        deleted_count = await AuthSessionRepository(deleter).delete_auth_sessions_expired_before(_DELETE_MOMENT)
        await deleter.commit()

    async with session_factory() as reader:
        remaining_ids = set(await reader.scalars(sa.select(AuthSession.id)))

    assert deleted_count == 2
    assert remaining_ids == {at_moment.session_id, live_revoked.session_id}
