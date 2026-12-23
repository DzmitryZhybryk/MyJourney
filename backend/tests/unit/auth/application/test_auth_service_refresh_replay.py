import datetime as dt
from typing import Final

import pytest
from structlog.testing import capture_logs

from app.auth.application.services.auth import AuthService
from app.auth.application.services.token_issuer import TokenIssuer
from app.auth.exceptions import InvalidRefreshTokenError
from app.shared.infra.crypto.sha256 import Sha256DeterministicHasher
from tests.builders import (
    ADMIN_ID,
    CLIENT_METADATA,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_auth_session,
    make_refresh_token,
    make_user_credentials,
)
from tests.fakes import (
    FakeAuthConfigRepository,
    FakeAuthSessionRepository,
    FakeAuthUnitOfWork,
    FakeRefreshTokenRepository,
    FakeUserCredentialsRepository,
)

_REUSE_WINDOW_SECONDS: Final[int] = 30


async def test_refresh_used_token_revokes_only_its_session_and_raises_invalid_refresh_token(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Повтор использованного токена → его сессия завершена, другая сессия пользователя жива, нового токена нет."""
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    leaked_session = make_auth_session(user_id=user_credentials_entity.user_id)
    other_session = make_auth_session(user_id=user_credentials_entity.user_id)
    await fake_auth_session_repository.insert_auth_session(leaked_session)
    await fake_auth_session_repository.insert_auth_session(other_session)
    secret = "leaked-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=leaked_session.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(minutes=1),
        ),
    )

    with pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    assert fake_auth_session_repository.by_id[leaked_session.session_id].is_revoked
    assert not fake_auth_session_repository.by_id[other_session.session_id].is_revoked
    assert len(fake_refresh_token_repository.by_hash) == 1
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_refresh_used_token_logs_reuse_warning(
    auth_service: AuthService,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Повтор пишет предупреждение: сессия, секунды с использования, совпадение IP и браузера, была ли сессия жива."""
    auth_session_entity = make_auth_session()
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "leaked-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=5),
            used_user_agent=CLIENT_METADATA.user_agent,
            ip_address=CLIENT_METADATA.ip_address,
        ),
    )

    with capture_logs() as logs, pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    assert logs == [
        {
            "event": "auth.refresh_token.reused",
            "session_id": auth_session_entity.session_id,
            "seconds_since_used": pytest.approx(5, abs=1),
            "ip_address_matches": True,
            "user_agent_matches": True,
            "session_was_live": True,
            "log_level": "warning",
        },
    ]


async def test_refresh_used_token_from_other_client_logs_mismatch(
    auth_service: AuthService,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Токен выдан другому IP и обменян другим браузером — в предупреждении оба совпадения ложны."""
    auth_session_entity = make_auth_session()
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "leaked-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=dt.datetime.now(tz=dt.UTC),
            used_user_agent="Other/1.0",
            ip_address="9.9.9.9",
            user_agent=CLIENT_METADATA.user_agent,
        ),
    )

    with capture_logs() as logs, pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    [event] = logs
    assert event["ip_address_matches"] is False
    assert event["user_agent_matches"] is False


@pytest.mark.parametrize(
    ("revoked_at", "expires_at"),
    [
        (dt.datetime(2020, 1, 1, tzinfo=dt.UTC), dt.datetime(2099, 1, 1, tzinfo=dt.UTC)),
        (None, dt.datetime(2020, 1, 1, tzinfo=dt.UTC)),
    ],
    ids=["revoked", "expired"],
)
async def test_refresh_used_token_in_dead_session_logs_session_not_live(
    auth_service: AuthService,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    revoked_at: dt.datetime | None,
    expires_at: dt.datetime,
) -> None:
    """Повтор в уже завершённой или истёкшей сессии — ``session_was_live`` ложно."""
    auth_session_entity = make_auth_session(revoked_at=revoked_at, expires_at=expires_at)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "leaked-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=dt.datetime.now(tz=dt.UTC),
        ),
    )

    with capture_logs() as logs, pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    [event] = logs
    assert event["session_was_live"] is False


async def test_refresh_replay_within_reuse_window_issues_token_in_same_session(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    deterministic_hasher: Sha256DeterministicHasher,
) -> None:
    """Повтор в окне: новый токен той же сессии, уже выданный преемник жив, ``used_at`` прежний, сессия продлена."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2,
            snapshot=make_auth_config_snapshot(reuse_window_seconds=_REUSE_WINDOW_SECONDS),
            created_by=ADMIN_ID,
        )
    )
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    auth_session_entity = make_auth_session(
        user_id=user_credentials_entity.user_id,
        expires_at=dt.datetime.now(tz=dt.UTC) + dt.timedelta(hours=1),
    )
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "replayed-secret"
    used_at = dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=5)
    replayed_token = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=token_issuer.hash_refresh_secret(secret),
        used_at=used_at,
        used_user_agent=CLIENT_METADATA.user_agent,
    )
    successor_token = make_refresh_token(session_id=auth_session_entity.session_id, token_hash="successor-hash")
    await fake_refresh_token_repository.insert_refresh_token(replayed_token)
    await fake_refresh_token_repository.insert_refresh_token(successor_token)

    result = await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    new_hash = deterministic_hasher.digest(result.token_pair.refresh_token.secret.get_secret_value())
    new_token = fake_refresh_token_repository.by_hash[new_hash]
    assert new_token.session_id == auth_session_entity.session_id
    assert not new_token.is_used
    assert fake_refresh_token_repository.by_hash["successor-hash"] is successor_token
    assert not successor_token.is_used
    assert replayed_token.used_at == used_at
    stored_session = fake_auth_session_repository.by_id[auth_session_entity.session_id]
    assert not stored_session.is_revoked
    assert stored_session.expires_at > dt.datetime.now(tz=dt.UTC) + dt.timedelta(days=1)
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_refresh_replay_within_reuse_window_logs_reuse_forgiven(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Прощённый повтор пишет событие: сессия, секунды с использования, совпадение IP; предупреждения о краже нет."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2,
            snapshot=make_auth_config_snapshot(reuse_window_seconds=_REUSE_WINDOW_SECONDS),
            created_by=ADMIN_ID,
        )
    )
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    auth_session_entity = make_auth_session(user_id=user_credentials_entity.user_id)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "replayed-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=5),
            used_user_agent=CLIENT_METADATA.user_agent,
            ip_address=CLIENT_METADATA.ip_address,
        ),
    )

    with capture_logs() as logs:
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    assert logs == [
        {
            "event": "auth.refresh_token.reuse_forgiven",
            "session_id": auth_session_entity.session_id,
            "seconds_since_used": pytest.approx(5, abs=1),
            "ip_address_matches": True,
            "log_level": "info",
        },
    ]


@pytest.mark.parametrize(
    ("seconds_since_used", "used_user_agent", "issued_user_agent"),
    [
        (_REUSE_WINDOW_SECONDS + 5, CLIENT_METADATA.user_agent, CLIENT_METADATA.user_agent),
        (5, "Other/1.0", "Other/1.0"),
        (5, "Thief/1.0", CLIENT_METADATA.user_agent),
    ],
    ids=["after-window", "replayed-by-other-browser", "used-first-by-other-browser"],
)
async def test_refresh_replay_outside_reuse_window_revokes_session_and_raises_invalid_refresh_token(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    seconds_since_used: int,
    used_user_agent: str,
    issued_user_agent: str,
) -> None:
    """Окно включено, но повтор после него или токен обменял другой браузер — кража: сессия завершена, токена нет."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2,
            snapshot=make_auth_config_snapshot(reuse_window_seconds=_REUSE_WINDOW_SECONDS),
            created_by=ADMIN_ID,
        )
    )
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    auth_session_entity = make_auth_session(user_id=user_credentials_entity.user_id)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "leaked-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=seconds_since_used),
            used_user_agent=used_user_agent,
            user_agent=issued_user_agent,
        ),
    )

    with pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked
    assert len(fake_refresh_token_repository.by_hash) == 1


async def test_refresh_replay_of_older_token_within_reuse_window_revokes_session_and_raises_invalid_refresh_token(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """В окне, но после повторённого токена в сессии обменян ещё один — кража: сессия завершена."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2,
            snapshot=make_auth_config_snapshot(reuse_window_seconds=_REUSE_WINDOW_SECONDS),
            created_by=ADMIN_ID,
        )
    )
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    auth_session_entity = make_auth_session(user_id=user_credentials_entity.user_id)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "stale-secret"
    now = dt.datetime.now(tz=dt.UTC)
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=now - dt.timedelta(seconds=10),
            used_user_agent=CLIENT_METADATA.user_agent,
        ),
    )
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash="newer-hash",
            used_at=now - dt.timedelta(seconds=5),
            used_user_agent=CLIENT_METADATA.user_agent,
        ),
    )

    with pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked


@pytest.mark.parametrize(
    ("revoked_at", "expires_at"),
    [
        (dt.datetime(2020, 1, 1, tzinfo=dt.UTC), dt.datetime(2099, 1, 1, tzinfo=dt.UTC)),
        (None, dt.datetime(2020, 1, 1, tzinfo=dt.UTC)),
    ],
    ids=["revoked", "expired"],
)
async def test_refresh_replay_within_reuse_window_in_dead_session_logs_reuse_warning(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    revoked_at: dt.datetime | None,
    expires_at: dt.datetime,
) -> None:
    """В окне, но сессия завершена или истекла — не прощается: предупреждение о повторе, сессия завершена."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2,
            snapshot=make_auth_config_snapshot(reuse_window_seconds=_REUSE_WINDOW_SECONDS),
            created_by=ADMIN_ID,
        )
    )
    auth_session_entity = make_auth_session(revoked_at=revoked_at, expires_at=expires_at)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "replayed-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash=token_issuer.hash_refresh_secret(secret),
            used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=5),
            used_user_agent=CLIENT_METADATA.user_agent,
        ),
    )

    with capture_logs() as logs, pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=CLIENT_METADATA)

    [event] = logs
    assert event["event"] == "auth.refresh_token.reused"
    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked
