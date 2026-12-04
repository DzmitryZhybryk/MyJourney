import datetime as dt

from structlog.testing import capture_logs

from app.auth.application.config import CleanupConfig
from app.auth.application.services.cleanup import CleanupService
from tests.builders import THRESHOLD_MARGIN, make_challenge, make_refresh_token
from tests.fakes import FakeAuthUnitOfWork, FakeChallengeRepository, FakeRefreshTokenRepository


async def test_delete_expired_refresh_tokens_deletes_tokens_expired_before_retention(
    cleanup_service: CleanupService,
    cleanup_config: CleanupConfig,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
) -> None:
    """Удаляется токен, истёкший раньше срока хранения; недавно истёкший и живой остаются, изменение коммитится."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=cleanup_config.refresh_token_retention_days)
    for token_hash, expires_at in (
        ("expired-before-retention", threshold - THRESHOLD_MARGIN),
        ("expired-within-retention", threshold + THRESHOLD_MARGIN),
        ("live", dt.datetime.now(tz=dt.UTC) + THRESHOLD_MARGIN),
    ):
        await fake_refresh_token_repository.insert_refresh_token(
            make_refresh_token(token_hash=token_hash, expires_at=expires_at)
        )

    await cleanup_service.delete_expired_refresh_tokens()

    assert set(fake_refresh_token_repository.by_hash) == {"expired-within-retention", "live"}
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_delete_expired_refresh_tokens_logs_deleted_count(
    cleanup_service: CleanupService,
    cleanup_config: CleanupConfig,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
) -> None:
    """Число удалённых токенов пишется в лог."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=cleanup_config.refresh_token_retention_days)
    for token_hash in ("first", "second"):
        await fake_refresh_token_repository.insert_refresh_token(
            make_refresh_token(token_hash=token_hash, expires_at=threshold - THRESHOLD_MARGIN)
        )

    with capture_logs() as logs:
        await cleanup_service.delete_expired_refresh_tokens()

    assert logs == [{"event": "auth.refresh_tokens.deleted", "count": 2, "log_level": "info"}]


async def test_delete_expired_challenges_deletes_challenges_expired_before_retention(
    cleanup_service: CleanupService,
    cleanup_config: CleanupConfig,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Удаляется код, истёкший раньше срока хранения, использованный тоже; недавно истёкший и живой остаются."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=cleanup_config.challenge_retention_days)
    used_before_retention = make_challenge(
        expires_at=threshold - THRESHOLD_MARGIN, used_at=threshold - 2 * THRESHOLD_MARGIN
    )
    expired_within_retention = make_challenge(expires_at=threshold + THRESHOLD_MARGIN)
    live = make_challenge(expires_at=dt.datetime.now(tz=dt.UTC) + THRESHOLD_MARGIN)
    for challenge_entity in (used_before_retention, expired_within_retention, live):
        await fake_challenge_repository.insert_challenge(challenge_entity)

    await cleanup_service.delete_expired_challenges()

    assert fake_challenge_repository.challenges == [expired_within_retention, live]
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_delete_expired_challenges_logs_deleted_count(
    cleanup_service: CleanupService,
    cleanup_config: CleanupConfig,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Число удалённых кодов пишется в лог."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=cleanup_config.challenge_retention_days)
    await fake_challenge_repository.insert_challenge(make_challenge(expires_at=threshold - THRESHOLD_MARGIN))

    with capture_logs() as logs:
        await cleanup_service.delete_expired_challenges()

    assert logs == [{"event": "auth.challenges.deleted", "count": 1, "log_level": "info"}]
