import datetime as dt
from collections.abc import Awaitable, Callable
from typing import Final
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.domain.entities import AuthSessionEntity
from app.auth.infra.models import RefreshToken
from app.auth.infra.repositories import RefreshTokenRepository
from tests.builders import make_refresh_token

_CREATED_AT: Final[dt.datetime] = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
_EXPIRES_AT: Final[dt.datetime] = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
_USED_AT: Final[dt.datetime] = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)
_DELETE_MOMENT: Final[dt.datetime] = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)


async def test_insert_then_find_refresh_token_by_hash_for_update_roundtrip(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Insert и commit → поиск по hash из новой сессии отдаёт ту же сущность со всеми полями."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="rt-roundtrip@example.com", username="rt_roundtrip")
    auth_session_entity = await seed_auth_session(user_id=user_id)
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash="roundtrip-hash",
        created_at=_CREATED_AT,
        expires_at=_EXPIRES_AT,
        ip_address="1.2.3.4",
        user_agent="UA",
    )
    async with session_factory() as writer:
        await RefreshTokenRepository(writer).insert_refresh_token(refresh_token_entity)
        await writer.commit()

    async with session_factory() as reader:
        found = await RefreshTokenRepository(reader).find_refresh_token_by_hash_for_update(
            "roundtrip-hash",
        )

    assert found is not None
    assert found.token_id == refresh_token_entity.token_id
    assert found.session_id == auth_session_entity.session_id
    assert found.token_hash == "roundtrip-hash"
    assert found.created_at == _CREATED_AT
    assert found.expires_at == _EXPIRES_AT
    assert found.used_at is None
    assert found.ip_address == "1.2.3.4"
    assert found.user_agent == "UA"


async def test_find_refresh_token_by_hash_for_update_unknown_hash_returns_none(
    db_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Поиск по несуществующему hash'у возвращает ``None``, а не соседний токен."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id)
    auth_session_entity = await seed_auth_session(user_id=user_id)
    await RefreshTokenRepository(db_session).insert_refresh_token(
        make_refresh_token(session_id=auth_session_entity.session_id, token_hash="other-hash"),
    )
    await db_session.commit()

    found = await RefreshTokenRepository(db_session).find_refresh_token_by_hash_for_update(
        "missing-hash",
    )

    assert found is None


async def test_update_refresh_token_by_id_persists_used_at_and_used_user_agent(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Изменённые ``used_at`` и ``used_user_agent`` видны из новой сессии; соседний токен прежний."""
    user_id = uuid4()
    token_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="rt-update@example.com", username="rt_update")
    auth_session_entity = await seed_auth_session(user_id=user_id)
    async with session_factory() as writer:
        await RefreshTokenRepository(writer).insert_refresh_token(
            make_refresh_token(
                token_id=token_id,
                session_id=auth_session_entity.session_id,
                token_hash="update-hash",
                expires_at=_EXPIRES_AT,
            ),
        )
        await RefreshTokenRepository(writer).insert_refresh_token(
            make_refresh_token(
                session_id=auth_session_entity.session_id,
                token_hash="neighbour-hash",
                expires_at=_EXPIRES_AT,
            ),
        )
        await writer.commit()

    used_token = make_refresh_token(
        token_id=token_id,
        session_id=auth_session_entity.session_id,
        token_hash="update-hash",
        expires_at=_EXPIRES_AT,
        used_at=_USED_AT,
        used_user_agent="Used-UA",
    )
    async with session_factory() as writer:
        await RefreshTokenRepository(writer).update_refresh_token_by_id(used_token)
        await writer.commit()

    async with session_factory() as reader:
        found = await RefreshTokenRepository(reader).find_refresh_token_by_hash_for_update(
            "update-hash",
        )
        found_neighbour = await RefreshTokenRepository(reader).find_refresh_token_by_hash_for_update(
            "neighbour-hash",
        )

    assert found_neighbour is not None
    assert found_neighbour.used_at is None
    assert found is not None
    assert found.used_at == _USED_AT
    assert found.used_user_agent == "Used-UA"


async def test_find_last_used_refresh_token_by_session_id_returns_latest_used_of_session(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Последний по ``used_at`` токен сессии: не использованный преемник и токен чужой сессии не мешают."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="rt-last-used@example.com", username="rt_last_used")
    auth_session_entity = await seed_auth_session(user_id=user_id)
    other_session_entity = await seed_auth_session(user_id=user_id)
    minute = dt.timedelta(minutes=1)
    async with session_factory() as writer:
        for session_id, token_hash, used_at in (
            (auth_session_entity.session_id, "older-used", _USED_AT - minute),
            (auth_session_entity.session_id, "latest-used", _USED_AT),
            (auth_session_entity.session_id, "unused-successor", None),
            (other_session_entity.session_id, "other-session-used", _USED_AT + minute),
        ):
            await RefreshTokenRepository(writer).insert_refresh_token(
                make_refresh_token(
                    session_id=session_id, token_hash=token_hash, expires_at=_EXPIRES_AT, used_at=used_at
                ),
            )
        await writer.commit()

    async with session_factory() as reader:
        found = await RefreshTokenRepository(reader).find_last_used_refresh_token_by_session_id(
            auth_session_entity.session_id,
        )

    assert found is not None
    assert found.token_hash == "latest-used"


async def test_find_last_used_refresh_token_by_session_id_no_used_token_returns_none(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """В сессии только не использованный токен → ``None``."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="rt-none-used@example.com", username="rt_none_used")
    auth_session_entity = await seed_auth_session(user_id=user_id)
    async with session_factory() as writer:
        await RefreshTokenRepository(writer).insert_refresh_token(
            make_refresh_token(
                session_id=auth_session_entity.session_id, token_hash="only-unused", expires_at=_EXPIRES_AT
            ),
        )
        await writer.commit()

    async with session_factory() as reader:
        found = await RefreshTokenRepository(reader).find_last_used_refresh_token_by_session_id(
            auth_session_entity.session_id,
        )

    assert found is None


async def test_find_refresh_token_by_hash_for_update_locks_row(
    session_factory: async_sessionmaker[AsyncSession],
    contender_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Row-лок реальный: второй такой же поиск ждёт конца первой транзакции."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="rt-lock@example.com", username="rt_lock")
    auth_session_entity = await seed_auth_session(user_id=user_id)
    async with session_factory() as writer:
        await RefreshTokenRepository(writer).insert_refresh_token(
            make_refresh_token(
                session_id=auth_session_entity.session_id, token_hash="lock-hash", expires_at=_EXPIRES_AT
            ),
        )
        await writer.commit()

    async with session_factory() as holder:
        locked = await RefreshTokenRepository(holder).find_refresh_token_by_hash_for_update(
            "lock-hash",
        )
        assert locked is not None

        with pytest.raises(OperationalError):
            await RefreshTokenRepository(contender_session).find_refresh_token_by_hash_for_update("lock-hash")


async def test_delete_refresh_tokens_expired_before_deletes_only_tokens_expired_before_moment(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Удаляются токены с ``expires_at`` раньше момента, использованные тоже; на моменте и позже остаются."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="rt-delete@example.com", username="rt_delete")
    auth_session_entity = await seed_auth_session(user_id=user_id)
    hour = dt.timedelta(hours=1)
    async with session_factory() as writer:
        for token_hash, expires_at, used_at in (
            ("expired", _DELETE_MOMENT - hour, None),
            ("expired-used", _DELETE_MOMENT - hour, _USED_AT - hour),
            ("at-moment", _DELETE_MOMENT, None),
            ("live-used", _DELETE_MOMENT + hour, _USED_AT - hour),
        ):
            await RefreshTokenRepository(writer).insert_refresh_token(
                make_refresh_token(
                    session_id=auth_session_entity.session_id,
                    token_hash=token_hash,
                    expires_at=expires_at,
                    used_at=used_at,
                )
            )
        await writer.commit()

    async with session_factory() as deleter:
        deleted_count = await RefreshTokenRepository(deleter).delete_refresh_tokens_expired_before(_DELETE_MOMENT)
        await deleter.commit()

    async with session_factory() as reader:
        remaining_hashes = set(await reader.scalars(sa.select(RefreshToken.token_hash)))

    assert deleted_count == 2
    assert remaining_hashes == {"at-moment", "live-used"}
