import datetime as dt
from collections.abc import Awaitable, Callable
from typing import Final
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.domain.enums import ChallengeTypeEnum
from app.auth.infra.models import Challenge
from app.auth.infra.repositories import ChallengeRepository
from tests.builders import make_challenge

_EXPIRES_AT: Final[dt.datetime] = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
_LAST_SENT_AT: Final[dt.datetime] = dt.datetime(2029, 12, 31, 23, 45, tzinfo=dt.UTC)
_USED_AT: Final[dt.datetime] = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)
_DELETE_MOMENT: Final[dt.datetime] = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)


async def test_insert_then_find_active_challenge_for_update_roundtrip(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Insert и commit → поиск активного challenge отдаёт ту же сущность."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="ch-roundtrip@example.com", username="ch_roundtrip")
    challenge_entity = make_challenge(
        user_id=user_id,
        challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        code_ciphertext="roundtrip-code",
        expires_at=_EXPIRES_AT,
        last_sent_at=_LAST_SENT_AT,
    )
    async with session_factory() as writer:
        await ChallengeRepository(writer).insert_challenge(challenge_entity)
        await writer.commit()

    async with session_factory() as reader:
        found = await ChallengeRepository(reader).find_active_challenge_for_update(
            user_id=user_id,
            challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        )

    assert found is not None
    assert found.challenge_id == challenge_entity.challenge_id
    assert found.user_id == user_id
    assert found.challenge_type is ChallengeTypeEnum.EMAIL_VERIFICATION
    assert found.code_ciphertext == "roundtrip-code"
    assert found.expires_at == _EXPIRES_AT
    assert found.last_sent_at == _LAST_SENT_AT
    assert found.attempts == 0


async def test_find_active_challenge_for_update_skips_used_challenge(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Использованный challenge (``used_at`` задан) не активен, а чужой активный не отдаётся: ``None``."""
    user_id = uuid4()
    other_user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="ch-used@example.com", username="ch_used")
    await seed_user_credentials(user_id=other_user_id, email="ch-other@example.com", username="ch_other")
    used_challenge = make_challenge(
        user_id=user_id,
        challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        expires_at=_EXPIRES_AT,
        used_at=_USED_AT,
    )
    other_active_challenge = make_challenge(
        user_id=other_user_id,
        challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        expires_at=_EXPIRES_AT,
    )
    async with session_factory() as writer:
        await ChallengeRepository(writer).insert_challenge(used_challenge)
        await ChallengeRepository(writer).insert_challenge(other_active_challenge)
        await writer.commit()

    async with session_factory() as reader:
        found = await ChallengeRepository(reader).find_active_challenge_for_update(
            user_id=user_id,
            challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        )

    assert found is None


async def test_update_challenge_by_id_persists_attempts_and_resend(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Счётчик попыток и продление после повторной отправки записываются; чужой challenge прежний."""
    user_id = uuid4()
    neighbour_id = uuid4()
    challenge_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="ch-update@example.com", username="ch_update")
    await seed_user_credentials(user_id=neighbour_id, email="ch-neighbour@example.com", username="ch_neighbour")
    challenge_entity = make_challenge(
        challenge_id=challenge_id,
        user_id=user_id,
        challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        expires_at=_EXPIRES_AT,
        attempts=0,
    )
    neighbour_challenge = make_challenge(
        user_id=neighbour_id,
        challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        expires_at=_EXPIRES_AT,
        attempts=0,
    )
    async with session_factory() as writer:
        await ChallengeRepository(writer).insert_challenge(challenge_entity)
        await ChallengeRepository(writer).insert_challenge(neighbour_challenge)
        await writer.commit()

    resent_at = _LAST_SENT_AT + dt.timedelta(minutes=5)
    incremented = make_challenge(
        challenge_id=challenge_id,
        user_id=user_id,
        challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        expires_at=resent_at + dt.timedelta(minutes=15),
        last_sent_at=resent_at,
        attempts=3,
    )
    async with session_factory() as writer:
        await ChallengeRepository(writer).update_challenge_by_id(incremented)
        await writer.commit()

    async with session_factory() as reader:
        found = await ChallengeRepository(reader).find_active_challenge_for_update(
            user_id=user_id,
            challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        )
        found_neighbour = await ChallengeRepository(reader).find_active_challenge_for_update(
            user_id=neighbour_id,
            challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        )

    assert found_neighbour is not None
    assert (found_neighbour.attempts, found_neighbour.expires_at) == (0, _EXPIRES_AT)
    assert found is not None
    assert found.attempts == 3
    assert found.last_sent_at == resent_at
    assert found.expires_at == resent_at + dt.timedelta(minutes=15)


async def test_insert_challenge_second_active_of_same_type_raises_integrity_error(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Партиальный unique-индекс не даёт двух активных challenge'ей одного типа на пользователя."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="ch-unique@example.com", username="ch_unique")
    first = make_challenge(user_id=user_id, challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION, expires_at=_EXPIRES_AT)
    async with session_factory() as writer:
        await ChallengeRepository(writer).insert_challenge(first)
        await writer.commit()

    second = make_challenge(
        user_id=user_id, challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION, expires_at=_EXPIRES_AT
    )
    async with session_factory() as writer:
        await ChallengeRepository(writer).insert_challenge(second)
        with pytest.raises(IntegrityError):
            await writer.commit()


async def test_find_active_challenge_for_update_locks_row(
    session_factory: async_sessionmaker[AsyncSession],
    contender_session: AsyncSession,
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Row-лок реальный: второй такой же поиск ждёт конца первой транзакции."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id, email="ch-lock@example.com", username="ch_lock")
    challenge_entity = make_challenge(
        user_id=user_id,
        challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        expires_at=_EXPIRES_AT,
    )
    async with session_factory() as writer:
        await ChallengeRepository(writer).insert_challenge(challenge_entity)
        await writer.commit()

    async with session_factory() as holder:
        locked = await ChallengeRepository(holder).find_active_challenge_for_update(
            user_id=user_id,
            challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
        )
        assert locked is not None

        with pytest.raises(OperationalError):
            await ChallengeRepository(contender_session).find_active_challenge_for_update(
                user_id=user_id,
                challenge_type=ChallengeTypeEnum.EMAIL_VERIFICATION,
            )


async def test_delete_challenges_expired_before_deletes_only_challenges_expired_before_moment(
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Удаляются коды с ``expires_at`` раньше момента; использованный раньше момента, но не истёкший, остаётся."""
    first_user_id = uuid4()
    second_user_id = uuid4()
    await seed_user_credentials(user_id=first_user_id, email="ch-delete-1@example.com", username="ch_delete_1")
    await seed_user_credentials(user_id=second_user_id, email="ch-delete-2@example.com", username="ch_delete_2")
    hour = dt.timedelta(hours=1)
    expired = make_challenge(user_id=first_user_id, expires_at=_DELETE_MOMENT - hour)
    expired_used = make_challenge(
        user_id=first_user_id, expires_at=_DELETE_MOMENT - hour, used_at=_DELETE_MOMENT - 2 * hour
    )
    at_moment = make_challenge(user_id=second_user_id, expires_at=_DELETE_MOMENT)
    used_before_moment = make_challenge(
        user_id=second_user_id, expires_at=_DELETE_MOMENT + hour, used_at=_DELETE_MOMENT - hour
    )
    async with session_factory() as writer:
        for challenge_entity in (expired, expired_used, at_moment, used_before_moment):
            await ChallengeRepository(writer).insert_challenge(challenge_entity)
        await writer.commit()

    async with session_factory() as deleter:
        deleted_count = await ChallengeRepository(deleter).delete_challenges_expired_before(_DELETE_MOMENT)
        await deleter.commit()

    async with session_factory() as reader:
        remaining_ids = set(await reader.scalars(sa.select(Challenge.id)))

    assert deleted_count == 2
    assert remaining_ids == {at_moment.challenge_id, used_before_moment.challenge_id}
