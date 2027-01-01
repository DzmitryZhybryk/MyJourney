import datetime as dt
from collections.abc import Awaitable, Callable
from uuid import uuid4

import sqlalchemy as sa
from procrastinate import JobContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.domain.entities import AuthSessionEntity
from app.auth.infra.models import AuthOutboxEvent, AuthSession, Challenge, RefreshToken
from app.auth.infra.repositories import AuthConfigRepository, ChallengeRepository, RefreshTokenRepository
from app.auth.infra.tasks import delete_expired_challenges, delete_expired_sessions, delete_sent_outbox_events
from tests.builders import (
    THRESHOLD_MARGIN,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_challenge,
    make_outbox_event,
    make_refresh_token,
)


async def test_delete_expired_sessions_deletes_sessions_and_tokens_past_stored_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
    seed_user_credentials: Callable[..., Awaitable[None]],
    seed_auth_session: Callable[..., Awaitable[AuthSessionEntity]],
) -> None:
    """Срок хранения сессий берётся из записанного конфига: сессия и токен старше удалены, младше остались."""
    user_id = uuid4()
    await seed_user_credentials(user_id=user_id)
    snapshot = make_auth_config_snapshot()
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=snapshot.refresh_token.retention_days)
    past_retention = await seed_auth_session(user_id=user_id, expires_at=threshold - THRESHOLD_MARGIN)
    within_retention = await seed_auth_session(user_id=user_id, expires_at=threshold + THRESHOLD_MARGIN)
    async with session_factory() as writer:
        await AuthConfigRepository(writer).insert_auth_config(make_auth_config_entity(snapshot=snapshot))
        for auth_session_entity, token_hash in (
            (past_retention, "past-retention"),
            (within_retention, "within-retention"),
        ):
            await RefreshTokenRepository(writer).insert_refresh_token(
                make_refresh_token(
                    session_id=auth_session_entity.session_id,
                    token_hash=token_hash,
                    expires_at=auth_session_entity.expires_at,
                )
            )
        await writer.commit()

    await delete_expired_sessions(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_hashes = set(await reader.scalars(sa.select(RefreshToken.token_hash)))
        remaining_session_ids = set(await reader.scalars(sa.select(AuthSession.id)))

    assert remaining_hashes == {"within-retention"}
    assert remaining_session_ids == {within_retention.session_id}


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


async def test_delete_sent_outbox_events_deletes_events_past_stored_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Срок хранения событий берётся из записанного конфига: старое отправленное удалено, неотправленное осталось."""
    snapshot = make_auth_config_snapshot()
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=snapshot.outbox_event.retention_days)
    async with session_factory() as writer:
        await AuthConfigRepository(writer).insert_auth_config(make_auth_config_entity(snapshot=snapshot))
        for event_key, sent_at in (
            ("past-retention", threshold - THRESHOLD_MARGIN),
            ("within-retention", threshold + THRESHOLD_MARGIN),
            ("unsent", None),
        ):
            writer.add(make_outbox_event(model=AuthOutboxEvent, event_key=event_key, sent_at=sent_at))
        await writer.commit()

    await delete_sent_outbox_events(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_keys = set(await reader.scalars(sa.select(AuthOutboxEvent.event_key)))

    assert remaining_keys == {"within-retention", "unsent"}
