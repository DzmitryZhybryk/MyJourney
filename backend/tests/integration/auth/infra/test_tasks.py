import datetime as dt
from collections.abc import Awaitable, Callable
from uuid import uuid4

import sqlalchemy as sa
from procrastinate import JobContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.infra.models import Challenge, RefreshToken
from app.auth.infra.repositories import AuthConfigRepository, ChallengeRepository, RefreshTokenRepository
from app.auth.infra.tasks import delete_expired_challenges, delete_expired_refresh_tokens
from tests.builders import (
    THRESHOLD_MARGIN,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_challenge,
    make_refresh_token,
)


async def test_delete_expired_refresh_tokens_deletes_tokens_past_stored_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Срок хранения сессий берётся из записанного конфига: токен старше удалён, младше остался."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id)
    snapshot = make_auth_config_snapshot()
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=snapshot.refresh_token.retention_days)
    async with session_factory() as writer:
        await AuthConfigRepository(writer).insert_auth_config(make_auth_config_entity(snapshot=snapshot))
        for token_hash, expires_at in (
            ("past-retention", threshold - THRESHOLD_MARGIN),
            ("within-retention", threshold + THRESHOLD_MARGIN),
        ):
            await RefreshTokenRepository(writer).insert_refresh_token(
                make_refresh_token(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
            )
        await writer.commit()

    await delete_expired_refresh_tokens(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_hashes = set(await reader.scalars(sa.select(RefreshToken.token_hash)))

    assert remaining_hashes == {"within-retention"}


async def test_delete_expired_challenges_deletes_challenges_past_stored_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
) -> None:
    """Срок хранения кодов берётся из записанного конфига: код старше удалён, младше остался."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id)
    snapshot = make_auth_config_snapshot()
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=snapshot.email_verification.retention_days)
    past_retention = make_challenge(
        user_id=user_id, expires_at=threshold - THRESHOLD_MARGIN, used_at=threshold - THRESHOLD_MARGIN
    )
    within_retention = make_challenge(user_id=user_id, expires_at=threshold + THRESHOLD_MARGIN)
    async with session_factory() as writer:
        await AuthConfigRepository(writer).insert_auth_config(make_auth_config_entity(snapshot=snapshot))
        for challenge_entity in (past_retention, within_retention):
            await ChallengeRepository(writer).insert_challenge(challenge_entity)
        await writer.commit()

    await delete_expired_challenges(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_ids = set(await reader.scalars(sa.select(Challenge.id)))

    assert remaining_ids == {within_retention.challenge_id}
