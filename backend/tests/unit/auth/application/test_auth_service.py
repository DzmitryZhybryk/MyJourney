import datetime as dt
from typing import Final

import pytest
from pydantic import SecretStr
from structlog.testing import capture_logs

from app.auth.application.schemas.commands import LoginCommand, RegisterCommand
from app.auth.application.schemas.metadata import ClientMetadata
from app.auth.application.services.auth import AuthService
from app.auth.application.services.token_issuer import TokenIssuer
from app.auth.exceptions import (
    EmailAlreadyExistError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    RefreshTokenWithoutSessionError,
    UsernameAlreadyExistError,
)
from app.shared.events import AccountChangedEvent
from app.shared.infra.crypto.sha256 import Sha256DeterministicHasher
from app.shared.versioned_config import ConfigMissingError
from tests.builders import (
    ADMIN_ID,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_auth_session,
    make_password,
    make_refresh_token,
    make_user_credentials,
)
from tests.fakes import (
    FakeAuthConfigRepository,
    FakeAuthSessionRepository,
    FakeAuthUnitOfWork,
    FakeEmailVerificationService,
    FakeEventPublisher,
    FakeRefreshTokenRepository,
    FakeSaltedHasher,
    FakeUserCredentialsRepository,
    FakeUsersClient,
)

_CLIENT_METADATA: Final[ClientMetadata] = ClientMetadata(ip_address="1.2.3.4", user_agent="UA")
_SESSION_TTL_DAYS: Final[int] = 2
_REUSE_WINDOW_SECONDS: Final[int] = 30


# --- register ---------------------------------------------------------------


async def test_register_persists_credentials_calls_users_and_requests_verification(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_users_client: FakeUsersClient,
    fake_email_verification_service: FakeEmailVerificationService,
    fake_salted_hasher: FakeSaltedHasher,
    deterministic_hasher: Sha256DeterministicHasher,
) -> None:
    """Хеш пароля, учётка, профиль в users, сессия с refresh — одним коммитом, затем запрос подтверждения email."""
    command = RegisterCommand(
        username="neo",
        email="neo@example.com",
        password=SecretStr("pw"),
        marketing_emails_consent=True,
    )

    result = await auth_service.register(command=command, client_metadata=_CLIENT_METADATA)

    assert len(fake_user_credentials_repository.by_user_id) == 1
    stored = next(iter(fake_user_credentials_repository.by_user_id.values()))
    assert stored.email == "neo@example.com"
    assert stored.username == "neo"
    assert stored.password.hash == fake_salted_hasher.hash("pw")

    assert len(fake_users_client.created) == 1
    created = fake_users_client.created[0]
    assert created.user_id == stored.user_id
    assert created.display_name == "neo"
    assert created.marketing_emails_consent is True
    assert created.terms_accepted_at == stored.created_at

    [auth_session_entity] = fake_auth_session_repository.by_id.values()
    assert auth_session_entity.user_id == stored.user_id
    stored_hash = deterministic_hasher.digest(result.token_pair.refresh_token.secret.get_secret_value())
    assert fake_refresh_token_repository.by_hash[stored_hash].session_id == auth_session_entity.session_id

    fake_auth_uow.commit_mock.assert_awaited_once()
    assert fake_email_verification_service.requested_user_ids == [stored.user_id]


async def test_register_publishes_account_changed_with_first_version(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_event_publisher: FakeEventPublisher,
) -> None:
    """В сессии UoW публикуется снимок новой учётной записи с версией 1."""
    command = RegisterCommand(
        username="neo",
        email="neo@example.com",
        password=SecretStr("pw"),
        marketing_emails_consent=False,
    )

    await auth_service.register(command=command, client_metadata=_CLIENT_METADATA)

    stored = next(iter(fake_user_credentials_repository.by_user_id.values()))
    assert fake_event_publisher.bound_session is fake_auth_uow.session
    assert fake_event_publisher.bound.published == [
        AccountChangedEvent(
            user_id=stored.user_id,
            email="neo@example.com",
            username="neo",
            role="user",
            plan="free",
            email_verified_at=None,
            registered_at=stored.created_at,
            deleted_at=None,
            version=1,
        ),
    ]


@pytest.mark.parametrize("email", ["neo@example.com", "NEO@Example.com"])
async def test_register_taken_email_raises_email_already_exists(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_users_client: FakeUsersClient,
    email: str,
) -> None:
    """Занятый email (в любом регистре) → ``EmailAlreadyExistError``; ни новой записи, ни вызова users, ни коммита."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(email="neo@example.com", username="existing"),
    )
    command = RegisterCommand(
        username="neo",
        email=email,
        password=SecretStr("pw"),
        marketing_emails_consent=False,
    )

    with pytest.raises(EmailAlreadyExistError):
        await auth_service.register(command=command, client_metadata=_CLIENT_METADATA)

    assert len(fake_user_credentials_repository.by_user_id) == 1
    assert fake_users_client.created == []
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_register_users_creation_failure_does_not_commit(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_users_client: FakeUsersClient,
    fake_email_verification_service: FakeEmailVerificationService,
) -> None:
    """Сбой создания профиля в users пробрасывается; ни коммита, ни запроса подтверждения."""
    fake_users_client.error = RuntimeError("users service down")
    command = RegisterCommand(
        username="neo",
        email="neo@example.com",
        password=SecretStr("pw"),
        marketing_emails_consent=True,
    )

    with pytest.raises(RuntimeError, match="users service down"):
        await auth_service.register(command=command, client_metadata=_CLIENT_METADATA)

    fake_auth_uow.commit_mock.assert_not_awaited()
    assert fake_email_verification_service.requested_user_ids == []


@pytest.mark.parametrize("username", ["neo", "NeO"])
async def test_register_taken_username_raises_username_already_exists(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    username: str,
) -> None:
    """Свободный email, но занятый username (в любом регистре) → ``UsernameAlreadyExistError``, без коммита."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(email="taken@example.com", username="neo"),
    )
    command = RegisterCommand(
        username=username,
        email="new@example.com",
        password=SecretStr("pw"),
        marketing_emails_consent=False,
    )

    with pytest.raises(UsernameAlreadyExistError):
        await auth_service.register(command=command, client_metadata=_CLIENT_METADATA)

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_register_session_lives_ttl_of_latest_config(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
) -> None:
    """Сессия новой учётки живёт столько дней, сколько задано в последней версии конфига; токен берёт её срок."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2, snapshot=make_auth_config_snapshot(session_ttl_days=_SESSION_TTL_DAYS), created_by=ADMIN_ID
        )
    )
    command = RegisterCommand(
        username="neo", email="neo@example.com", password=SecretStr("pw"), marketing_emails_consent=False
    )
    issued_after = dt.datetime.now(tz=dt.UTC)

    await auth_service.register(command=command, client_metadata=_CLIENT_METADATA)

    issued_before = dt.datetime.now(tz=dt.UTC)
    ttl = dt.timedelta(days=_SESSION_TTL_DAYS)
    [auth_session_entity] = fake_auth_session_repository.by_id.values()
    [refresh_token_entity] = fake_refresh_token_repository.by_hash.values()
    assert issued_after + ttl <= auth_session_entity.expires_at <= issued_before + ttl
    assert refresh_token_entity.expires_at == auth_session_entity.expires_at


async def test_register_no_config_raises_config_missing(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_users_client: FakeUsersClient,
    fake_email_verification_service: FakeEmailVerificationService,
) -> None:
    """Без конфига срок сессии неизвестен → ``ConfigMissingError``; ни учётки, ни профиля, ни письма."""
    fake_auth_config_repository.versions.clear()
    command = RegisterCommand(
        username="neo", email="neo@example.com", password=SecretStr("pw"), marketing_emails_consent=False
    )

    with pytest.raises(ConfigMissingError):
        await auth_service.register(command=command, client_metadata=_CLIENT_METADATA)

    assert fake_user_credentials_repository.by_user_id == {}
    assert fake_users_client.created == []
    assert fake_email_verification_service.requested_user_ids == []
    fake_auth_uow.commit_mock.assert_not_awaited()


# --- login ------------------------------------------------------------------


@pytest.mark.parametrize("login", ["neo@example.com", "NEO@Example.COM"])
async def test_login_with_email_returns_token_pair(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_salted_hasher: FakeSaltedHasher,
    login: str,
) -> None:
    """Вход по email (в любом регистре) с верным паролем выдаёт пару токенов и открывает сессию с refresh."""
    user_credentials_entity = make_user_credentials(
        email="neo@example.com",
        username="neo",
        password=make_password(fake_salted_hasher.hash("pw")),
    )
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    result = await auth_service.login(
        command=LoginCommand(login=login, password=SecretStr("pw")),
        client_metadata=_CLIENT_METADATA,
    )

    assert result.token_pair.access_token.get_secret_value()
    [auth_session_entity] = fake_auth_session_repository.by_id.values()
    [refresh_token_entity] = fake_refresh_token_repository.by_hash.values()
    assert auth_session_entity.user_id == user_credentials_entity.user_id
    assert refresh_token_entity.session_id == auth_session_entity.session_id
    fake_auth_uow.commit_mock.assert_awaited_once()


@pytest.mark.parametrize("login", ["Neo", "neo", "NEO"])
async def test_login_with_username_returns_token_pair(
    auth_service: AuthService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_salted_hasher: FakeSaltedHasher,
    login: str,
) -> None:
    """Вход по username (в любом регистре) тоже выдаёт пару токенов."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(
            email="neo@example.com",
            username="Neo",
            password=make_password(fake_salted_hasher.hash("pw")),
        ),
    )

    result = await auth_service.login(
        command=LoginCommand(login=login, password=SecretStr("pw")),
        client_metadata=_CLIENT_METADATA,
    )

    assert result.token_pair.access_token.get_secret_value()
    assert len(fake_refresh_token_repository.by_hash) == 1


async def test_login_unknown_login_raises_invalid_credentials(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_salted_hasher: FakeSaltedHasher,
) -> None:
    """Несуществующий логин → ``InvalidCredentialsError`` без refresh и коммита; пароль всё равно хешируется."""
    with pytest.raises(InvalidCredentialsError):
        await auth_service.login(
            command=LoginCommand(login="ghost@example.com", password=SecretStr("pw")),
            client_metadata=_CLIENT_METADATA,
        )

    assert fake_refresh_token_repository.by_hash == {}
    fake_auth_uow.commit_mock.assert_not_awaited()
    assert fake_salted_hasher.hashed_secrets == ["pw"]


async def test_login_wrong_password_raises_invalid_credentials(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_salted_hasher: FakeSaltedHasher,
) -> None:
    """Верный логин и неверный пароль → ``InvalidCredentialsError`` без сессии, refresh и коммита."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(
            email="neo@example.com",
            username="neo",
            password=make_password(fake_salted_hasher.hash("correct")),
        ),
    )

    with pytest.raises(InvalidCredentialsError):
        await auth_service.login(
            command=LoginCommand(login="neo@example.com", password=SecretStr("wrong")),
            client_metadata=_CLIENT_METADATA,
        )

    assert fake_auth_session_repository.by_id == {}
    assert fake_refresh_token_repository.by_hash == {}
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_login_session_lives_ttl_of_latest_config(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_salted_hasher: FakeSaltedHasher,
) -> None:
    """Сессия входа живёт столько дней, сколько задано в последней версии конфига; токен берёт её срок."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2, snapshot=make_auth_config_snapshot(session_ttl_days=_SESSION_TTL_DAYS), created_by=ADMIN_ID
        )
    )
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(email="neo@example.com", password=make_password(fake_salted_hasher.hash("pw"))),
    )
    issued_after = dt.datetime.now(tz=dt.UTC)

    await auth_service.login(
        command=LoginCommand(login="neo@example.com", password=SecretStr("pw")),
        client_metadata=_CLIENT_METADATA,
    )

    issued_before = dt.datetime.now(tz=dt.UTC)
    ttl = dt.timedelta(days=_SESSION_TTL_DAYS)
    [auth_session_entity] = fake_auth_session_repository.by_id.values()
    [refresh_token_entity] = fake_refresh_token_repository.by_hash.values()
    assert issued_after + ttl <= auth_session_entity.expires_at <= issued_before + ttl
    assert refresh_token_entity.expires_at == auth_session_entity.expires_at


async def test_login_no_config_raises_config_missing(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_salted_hasher: FakeSaltedHasher,
) -> None:
    """Без конфига срок сессии неизвестен → ``ConfigMissingError``; верный пароль не выдаёт refresh."""
    fake_auth_config_repository.versions.clear()
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(email="neo@example.com", password=make_password(fake_salted_hasher.hash("pw"))),
    )

    with pytest.raises(ConfigMissingError):
        await auth_service.login(
            command=LoginCommand(login="neo@example.com", password=SecretStr("pw")),
            client_metadata=_CLIENT_METADATA,
        )

    assert fake_refresh_token_repository.by_hash == {}
    fake_auth_uow.commit_mock.assert_not_awaited()


# --- logout -----------------------------------------------------------------


@pytest.mark.parametrize("used_at", [None, dt.datetime(2030, 1, 1, tzinfo=dt.UTC)], ids=["current", "used"])
async def test_logout_revokes_token_session(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    used_at: dt.datetime | None,
) -> None:
    """Текущий или уже использованный токен из cookie: его сессия завершена, сам токен не тронут, коммит."""
    secret = "live-secret"
    auth_session_entity = make_auth_session()
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=token_issuer.hash_refresh_secret(secret),
        used_at=used_at,
    )
    await fake_refresh_token_repository.insert_refresh_token(refresh_token_entity)

    await auth_service.logout(secret)

    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked
    assert refresh_token_entity.used_at == used_at
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_logout_without_secret_does_nothing(auth_service: AuthService, fake_auth_uow: FakeAuthUnitOfWork) -> None:
    """Без cookie (``None``) ничего не происходит, коммита нет."""
    await auth_service.logout(None)

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_logout_unknown_secret_does_nothing(auth_service: AuthService, fake_auth_uow: FakeAuthUnitOfWork) -> None:
    """Неизвестный секрет — ничего не происходит, коммита нет."""
    await auth_service.logout("unknown")

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_logout_revoked_session_does_nothing(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Сессия уже завершена: выход идемпотентен, время отзыва прежнее, коммита нет."""
    secret = "revoked-secret"
    revoked_at = dt.datetime.now(tz=dt.UTC) - dt.timedelta(hours=1)
    auth_session_entity = make_auth_session(revoked_at=revoked_at)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id, token_hash=token_issuer.hash_refresh_secret(secret)
        ),
    )

    await auth_service.logout(secret)

    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].revoked_at == revoked_at
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_logout_token_without_session_raises_refresh_token_without_session(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Токен есть, а его сессии нет → ``RefreshTokenWithoutSessionError``, коммита нет."""
    secret = "orphan-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(token_hash=token_issuer.hash_refresh_secret(secret)),
    )

    with pytest.raises(RefreshTokenWithoutSessionError):
        await auth_service.logout(secret)

    fake_auth_uow.commit_mock.assert_not_awaited()


# --- refresh ----------------------------------------------------------------


async def test_refresh_rotates_token_within_session_and_returns_new_pair(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    deterministic_hasher: Sha256DeterministicHasher,
) -> None:
    """Валидный секрет: старый токен использован этим браузером, новый — в той же сессии и не использован, коммит."""
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    auth_session_entity = make_auth_session(user_id=user_credentials_entity.user_id)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "live-secret"
    old_token = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=token_issuer.hash_refresh_secret(secret),
    )
    await fake_refresh_token_repository.insert_refresh_token(old_token)

    result = await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

    assert old_token.is_used
    assert old_token.used_user_agent == _CLIENT_METADATA.user_agent
    new_hash = deterministic_hasher.digest(result.token_pair.refresh_token.secret.get_secret_value())
    new_token = fake_refresh_token_repository.by_hash[new_hash]
    assert new_token.session_id == auth_session_entity.session_id
    assert not new_token.is_used
    assert not fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_refresh_prolongs_session_by_ttl_of_latest_config(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    deterministic_hasher: Sha256DeterministicHasher,
) -> None:
    """Сессия продлевается на срок из последней версии конфига от момента обновления; его берут новый токен и cookie."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2, snapshot=make_auth_config_snapshot(session_ttl_days=_SESSION_TTL_DAYS), created_by=ADMIN_ID
        )
    )
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    auth_session_entity = make_auth_session(
        user_id=user_credentials_entity.user_id,
        expires_at=dt.datetime.now(tz=dt.UTC) + dt.timedelta(hours=1),
    )
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "live-secret"
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id, token_hash=token_issuer.hash_refresh_secret(secret)
        ),
    )
    issued_after = dt.datetime.now(tz=dt.UTC)

    result = await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

    issued_before = dt.datetime.now(tz=dt.UTC)
    ttl = dt.timedelta(days=_SESSION_TTL_DAYS)
    stored_expires_at = fake_auth_session_repository.by_id[auth_session_entity.session_id].expires_at
    assert issued_after + ttl <= stored_expires_at <= issued_before + ttl
    new_hash = deterministic_hasher.digest(result.token_pair.refresh_token.secret.get_secret_value())
    assert fake_refresh_token_repository.by_hash[new_hash].expires_at == stored_expires_at
    assert result.token_pair.refresh_token.expires_at == stored_expires_at


async def test_refresh_no_config_raises_config_missing(
    auth_service: AuthService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Без конфига срок продления неизвестен → ``ConfigMissingError``; токен не использован, сессия не продлена."""
    fake_auth_config_repository.versions.clear()
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    session_expires_at = dt.datetime.now(tz=dt.UTC) + dt.timedelta(hours=1)
    auth_session_entity = make_auth_session(user_id=user_credentials_entity.user_id, expires_at=session_expires_at)
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "live-secret"
    old_token = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=token_issuer.hash_refresh_secret(secret),
    )
    await fake_refresh_token_repository.insert_refresh_token(old_token)

    with pytest.raises(ConfigMissingError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

    assert not old_token.is_used
    assert list(fake_refresh_token_repository.by_hash.values()) == [old_token]
    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].expires_at == session_expires_at
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_refresh_unknown_secret_raises_invalid_refresh_token(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Неизвестный секрет → ``InvalidRefreshTokenError``, без коммита."""
    with pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret="ghost", client_metadata=_CLIENT_METADATA)

    fake_auth_uow.commit_mock.assert_not_awaited()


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
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
            used_user_agent=_CLIENT_METADATA.user_agent,
            ip_address=_CLIENT_METADATA.ip_address,
        ),
    )

    with capture_logs() as logs, pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
            user_agent=_CLIENT_METADATA.user_agent,
        ),
    )

    with capture_logs() as logs, pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
        used_user_agent=_CLIENT_METADATA.user_agent,
    )
    successor_token = make_refresh_token(session_id=auth_session_entity.session_id, token_hash="successor-hash")
    await fake_refresh_token_repository.insert_refresh_token(replayed_token)
    await fake_refresh_token_repository.insert_refresh_token(successor_token)

    result = await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
            used_user_agent=_CLIENT_METADATA.user_agent,
            ip_address=_CLIENT_METADATA.ip_address,
        ),
    )

    with capture_logs() as logs:
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
        (_REUSE_WINDOW_SECONDS + 5, _CLIENT_METADATA.user_agent, _CLIENT_METADATA.user_agent),
        (5, "Other/1.0", "Other/1.0"),
        (5, "Thief/1.0", _CLIENT_METADATA.user_agent),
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
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
            used_user_agent=_CLIENT_METADATA.user_agent,
        ),
    )
    await fake_refresh_token_repository.insert_refresh_token(
        make_refresh_token(
            session_id=auth_session_entity.session_id,
            token_hash="newer-hash",
            used_at=now - dt.timedelta(seconds=5),
            used_user_agent=_CLIENT_METADATA.user_agent,
        ),
    )

    with pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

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
            used_user_agent=_CLIENT_METADATA.user_agent,
        ),
    )

    with capture_logs() as logs, pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

    [event] = logs
    assert event["event"] == "auth.refresh_token.reused"
    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked


@pytest.mark.parametrize(
    ("revoked_at", "expires_at"),
    [
        (dt.datetime(2020, 1, 1, tzinfo=dt.UTC), dt.datetime(2099, 1, 1, tzinfo=dt.UTC)),
        (None, dt.datetime(2020, 1, 1, tzinfo=dt.UTC)),
    ],
    ids=["revoked", "expired"],
)
async def test_refresh_dead_session_raises_invalid_refresh_token(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
    revoked_at: dt.datetime | None,
    expires_at: dt.datetime,
) -> None:
    """Сессия завершена или истекла → ``InvalidRefreshTokenError``; токен не использован, нового нет, коммита нет."""
    user_credentials_entity = make_user_credentials()
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    auth_session_entity = make_auth_session(
        user_id=user_credentials_entity.user_id,
        revoked_at=revoked_at,
        expires_at=expires_at,
    )
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "live-secret"
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=token_issuer.hash_refresh_secret(secret),
    )
    await fake_refresh_token_repository.insert_refresh_token(refresh_token_entity)

    with pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

    assert not refresh_token_entity.is_used
    assert list(fake_refresh_token_repository.by_hash.values()) == [refresh_token_entity]
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_refresh_missing_account_raises_invalid_refresh_token(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Сессия жива, но учётной записи нет → ``InvalidRefreshTokenError``; токен не использован, коммита нет."""
    auth_session_entity = make_auth_session()
    await fake_auth_session_repository.insert_auth_session(auth_session_entity)
    secret = "orphan-secret"
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=token_issuer.hash_refresh_secret(secret),
    )
    await fake_refresh_token_repository.insert_refresh_token(refresh_token_entity)

    with pytest.raises(InvalidRefreshTokenError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

    assert not refresh_token_entity.is_used
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_refresh_token_without_session_raises_refresh_token_without_session(
    auth_service: AuthService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    token_issuer: TokenIssuer,
) -> None:
    """Токен есть, а его сессии нет → ``RefreshTokenWithoutSessionError``; токен не использован, коммита нет."""
    secret = "orphan-secret"
    refresh_token_entity = make_refresh_token(token_hash=token_issuer.hash_refresh_secret(secret))
    await fake_refresh_token_repository.insert_refresh_token(refresh_token_entity)

    with pytest.raises(RefreshTokenWithoutSessionError):
        await auth_service.refresh(refresh_secret=secret, client_metadata=_CLIENT_METADATA)

    assert not refresh_token_entity.is_used
    fake_auth_uow.commit_mock.assert_not_awaited()
