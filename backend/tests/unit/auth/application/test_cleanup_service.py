import datetime as dt

import pytest
from structlog.testing import capture_logs

from app.auth.application.services.cleanup import CleanupService
from app.auth.domain.value_objects import AuthConfigSnapshot
from app.shared.versioned_config import ConfigMissingError
from tests.builders import (
    ADMIN_ID,
    THRESHOLD_MARGIN,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_auth_session,
    make_challenge,
    make_refresh_token,
)
from tests.fakes import (
    FakeAuthConfigRepository,
    FakeAuthOutboxRepository,
    FakeAuthSessionRepository,
    FakeAuthUnitOfWork,
    FakeChallengeRepository,
    FakeRefreshTokenRepository,
)


async def test_delete_sent_events_deletes_events_sent_before_retention(
    cleanup_service: CleanupService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_auth_outbox_repository: FakeAuthOutboxRepository,
) -> None:
    """Удаляется событие, отправленное больше недели назад; отправленное позже остаётся, коммит, число в логе."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=7)
    sent_within_retention = threshold + THRESHOLD_MARGIN
    fake_auth_outbox_repository.sent_moments = [threshold - THRESHOLD_MARGIN, sent_within_retention]

    with capture_logs() as logs:
        await cleanup_service.delete_sent_events()

    assert fake_auth_outbox_repository.sent_moments == [sent_within_retention]
    fake_auth_uow.commit_mock.assert_awaited_once()
    assert logs == [{"event": "auth.sent_events.deleted", "count": 1, "log_level": "info"}]


async def test_delete_expired_sessions_deletes_tokens_expired_before_retention(
    cleanup_service: CleanupService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
) -> None:
    """Удаляется токен, истёкший раньше срока хранения сессий; недавно истёкший и живой остаются, коммит."""
    retention = dt.timedelta(days=auth_config_snapshot.refresh_token.retention_days)
    threshold = dt.datetime.now(tz=dt.UTC) - retention
    for token_hash, expires_at in (
        ("expired-before-retention", threshold - THRESHOLD_MARGIN),
        ("expired-within-retention", threshold + THRESHOLD_MARGIN),
        ("live", dt.datetime.now(tz=dt.UTC) + THRESHOLD_MARGIN),
    ):
        await fake_refresh_token_repository.insert_refresh_token(
            make_refresh_token(token_hash=token_hash, expires_at=expires_at)
        )

    await cleanup_service.delete_expired_sessions()

    assert set(fake_refresh_token_repository.by_hash) == {"expired-within-retention", "live"}
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_delete_expired_sessions_deletes_sessions_expired_before_retention(
    cleanup_service: CleanupService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_auth_session_repository: FakeAuthSessionRepository,
) -> None:
    """Удаляется сессия, истёкшая раньше срока хранения; недавно истёкшая и живая остаются, коммит."""
    retention = dt.timedelta(days=auth_config_snapshot.refresh_token.retention_days)
    threshold = dt.datetime.now(tz=dt.UTC) - retention
    expired_before_retention = make_auth_session(expires_at=threshold - THRESHOLD_MARGIN)
    expired_within_retention = make_auth_session(expires_at=threshold + THRESHOLD_MARGIN)
    live = make_auth_session(expires_at=dt.datetime.now(tz=dt.UTC) + THRESHOLD_MARGIN)
    for auth_session_entity in (expired_before_retention, expired_within_retention, live):
        await fake_auth_session_repository.insert_auth_session(auth_session_entity)

    await cleanup_service.delete_expired_sessions()

    assert set(fake_auth_session_repository.by_id) == {expired_within_retention.session_id, live.session_id}
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_delete_expired_sessions_zero_retention_deletes_every_expired_token(
    cleanup_service: CleanupService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
) -> None:
    """Срок хранения из последней версии конфига; ноль — удалить всё истёкшее, живой токен остаётся."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2, snapshot=make_auth_config_snapshot(session_retention_days=0), created_by=ADMIN_ID
        )
    )
    for token_hash, expires_at in (
        ("just-expired", dt.datetime.now(tz=dt.UTC) - THRESHOLD_MARGIN),
        ("live", dt.datetime.now(tz=dt.UTC) + THRESHOLD_MARGIN),
    ):
        await fake_refresh_token_repository.insert_refresh_token(
            make_refresh_token(token_hash=token_hash, expires_at=expires_at)
        )

    await cleanup_service.delete_expired_sessions()

    assert set(fake_refresh_token_repository.by_hash) == {"live"}


async def test_delete_expired_sessions_logs_deleted_counts(
    cleanup_service: CleanupService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
) -> None:
    """Число удалённых токенов и сессий пишется в лог."""
    retention = dt.timedelta(days=auth_config_snapshot.refresh_token.retention_days)
    threshold = dt.datetime.now(tz=dt.UTC) - retention
    for token_hash in ("first", "second"):
        await fake_refresh_token_repository.insert_refresh_token(
            make_refresh_token(token_hash=token_hash, expires_at=threshold - THRESHOLD_MARGIN)
        )

    await fake_auth_session_repository.insert_auth_session(make_auth_session(expires_at=threshold - THRESHOLD_MARGIN))

    with capture_logs() as logs:
        await cleanup_service.delete_expired_sessions()

    assert logs == [
        {"event": "auth.refresh_tokens.deleted", "count": 2, "log_level": "info"},
        {"event": "auth.sessions.deleted", "count": 1, "log_level": "info"},
    ]


async def test_delete_expired_sessions_no_config_raises_config_missing(
    cleanup_service: CleanupService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
) -> None:
    """Без конфига срок хранения неизвестен — ничего не удаляется."""
    fake_auth_config_repository.versions.clear()
    long_expired = dt.datetime(2000, 1, 1, tzinfo=dt.UTC)
    auth_session_entity = make_auth_session(expires_at=long_expired)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(token_hash="long-expired", expires_at=long_expired)
    )

    with pytest.raises(ConfigMissingError):
        await cleanup_service.delete_expired_sessions()

    assert set(fake_refresh_token_repository.by_hash) == {"long-expired"}
    assert set(fake_auth_session_repository.by_id) == {auth_session_entity.session_id}
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_delete_expired_challenges_deletes_challenges_expired_before_retention(
    cleanup_service: CleanupService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Удаляется код, истёкший раньше срока хранения кодов, использованный тоже; недавно истёкший и живой остаются."""
    retention = dt.timedelta(days=auth_config_snapshot.email_verification.retention_days)
    threshold = dt.datetime.now(tz=dt.UTC) - retention
    used_before_retention = make_challenge(
        expires_at=threshold - THRESHOLD_MARGIN, used_at=threshold - 2 * THRESHOLD_MARGIN
    )
    expired_within_retention = make_challenge(expires_at=threshold + THRESHOLD_MARGIN)
    live = make_challenge(expires_at=dt.datetime.now(tz=dt.UTC) + THRESHOLD_MARGIN)
    for challenge_entity in (used_before_retention, expired_within_retention, live):
        await fake_challenge_repository.insert_challenge(challenge_entity)

    await cleanup_service.delete_expired_challenges()

    assert [challenge_entity.challenge_id for challenge_entity in fake_challenge_repository.challenges] == [
        expired_within_retention.challenge_id,
        live.challenge_id,
    ]
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_delete_expired_challenges_logs_deleted_count(
    cleanup_service: CleanupService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Число удалённых кодов пишется в лог."""
    retention = dt.timedelta(days=auth_config_snapshot.email_verification.retention_days)
    threshold = dt.datetime.now(tz=dt.UTC) - retention
    await fake_challenge_repository.insert_challenge(make_challenge(expires_at=threshold - THRESHOLD_MARGIN))

    with capture_logs() as logs:
        await cleanup_service.delete_expired_challenges()

    assert logs == [{"event": "auth.challenges.deleted", "count": 1, "log_level": "info"}]


async def test_delete_expired_challenges_no_config_raises_config_missing(
    cleanup_service: CleanupService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Без конфига срок хранения неизвестен — ничего не удаляется."""
    fake_auth_config_repository.versions.clear()
    long_expired = make_challenge(expires_at=dt.datetime(2000, 1, 1, tzinfo=dt.UTC))
    await fake_challenge_repository.insert_challenge(long_expired)

    with pytest.raises(ConfigMissingError):
        await cleanup_service.delete_expired_challenges()

    [stored_challenge] = fake_challenge_repository.challenges
    assert stored_challenge.challenge_id == long_expired.challenge_id
    fake_auth_uow.commit_mock.assert_not_awaited()
