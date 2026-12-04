import datetime as dt
from collections.abc import Awaitable, Callable
from typing import Final
from uuid import uuid4

import sqlalchemy as sa
from procrastinate import JobContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.infra.models import Challenge, RefreshToken
from app.auth.infra.repositories import ChallengeRepository, RefreshTokenRepository
from app.auth.infra.tasks import delete_expired_challenges, delete_expired_refresh_tokens
from app.shared.settings import settings
from tests.builders import make_challenge, make_refresh_token

_MARGIN: Final[dt.timedelta] = dt.timedelta(hours=1)


async def test_delete_expired_refresh_tokens_deletes_tokens_past_configured_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Срок хранения берётся из ``JWT_REFRESH_TOKEN_RETENTION_DAYS``: токен старше удалён, младше остался."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id)
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=settings.JWT_REFRESH_TOKEN_RETENTION_DAYS)
    async with session_factory() as writer:
        for token_hash, expires_at in (
            ("past-retention", threshold - _MARGIN),
            ("within-retention", threshold + _MARGIN),
        ):
            await RefreshTokenRepository(writer).insert_refresh_token(
                make_refresh_token(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
            )
        await writer.commit()

    await delete_expired_refresh_tokens(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_hashes = set(await reader.scalars(sa.select(RefreshToken.token_hash)))

    assert remaining_hashes == {"within-retention"}


async def test_delete_expired_challenges_deletes_challenges_past_configured_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Срок хранения берётся из ``CHALLENGE_RETENTION_DAYS``: код старше удалён, младше остался."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id)
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=settings.CHALLENGE_RETENTION_DAYS)
    past_retention = make_challenge(user_id=user_id, expires_at=threshold - _MARGIN, used_at=threshold - _MARGIN)
    within_retention = make_challenge(user_id=user_id, expires_at=threshold + _MARGIN)
    async with session_factory() as writer:
        for challenge_entity in (past_retention, within_retention):
            await ChallengeRepository(writer).insert_challenge(challenge_entity)
        await writer.commit()

    await delete_expired_challenges(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_ids = set(await reader.scalars(sa.select(Challenge.id)))

    assert remaining_ids == {within_retention.challenge_id}
