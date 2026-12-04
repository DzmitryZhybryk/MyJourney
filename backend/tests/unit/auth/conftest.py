from typing import Final

import pytest

from app.auth.application.config import CleanupConfig, EmailVerificationConfig
from app.auth.application.services.account import AccountService
from app.auth.application.services.auth import AuthService
from app.auth.application.services.cleanup import CleanupService
from app.auth.application.services.email_verification import EmailVerificationService
from app.auth.application.services.token_issuer import TokenIssuer
from app.auth.infra.event_publisher import AuthEventPublisher
from app.shared.infra.crypto.fernet import FernetSecretCipher
from app.shared.infra.crypto.sha256 import Sha256DeterministicHasher
from app.shared.infra.jwt.service import JWTService
from tests.fakes import (
    FakeAuthUnitOfWork,
    FakeEmailVerificationService,
    FakeEventPublisher,
    FakeSaltedHasher,
    FakeTaskBus,
    FakeUsersClient,
)

_REFRESH_TOKEN_TTL_DAYS: Final[int] = 30
_REFRESH_TOKEN_RETENTION_DAYS: Final[int] = 7
_CHALLENGE_RETENTION_DAYS: Final[int] = 3


@pytest.fixture
def token_issuer(deterministic_hasher: Sha256DeterministicHasher, jwt_service: JWTService) -> TokenIssuer:
    return TokenIssuer(
        deterministic_hasher=deterministic_hasher,
        access_token_issuer=jwt_service,
        refresh_token_ttl_days=_REFRESH_TOKEN_TTL_DAYS,
    )


@pytest.fixture
def fake_email_verification_service() -> FakeEmailVerificationService:
    return FakeEmailVerificationService()


@pytest.fixture
def auth_service(
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_users_client: FakeUsersClient,
    fake_salted_hasher: FakeSaltedHasher,
    token_issuer: TokenIssuer,
    fake_email_verification_service: FakeEmailVerificationService,
    fake_event_publisher: FakeEventPublisher,
) -> AuthService:
    return AuthService(
        uow=fake_auth_uow,
        users_client=fake_users_client,
        salted_hasher=fake_salted_hasher,
        token_issuer=token_issuer,
        email_verification_service=fake_email_verification_service,
        event_publisher=AuthEventPublisher(fake_event_publisher),
    )


@pytest.fixture
def account_service(fake_auth_uow: FakeAuthUnitOfWork) -> AccountService:
    return AccountService(fake_auth_uow)


@pytest.fixture
def cleanup_config() -> CleanupConfig:
    return CleanupConfig(
        refresh_token_retention_days=_REFRESH_TOKEN_RETENTION_DAYS,
        challenge_retention_days=_CHALLENGE_RETENTION_DAYS,
    )


@pytest.fixture
def cleanup_service(fake_auth_uow: FakeAuthUnitOfWork, cleanup_config: CleanupConfig) -> CleanupService:
    return CleanupService(uow=fake_auth_uow, config=cleanup_config)


@pytest.fixture
def email_verification_service(
    fake_auth_uow: FakeAuthUnitOfWork,
    secret_cipher: FernetSecretCipher,
    fake_task_bus: FakeTaskBus,
    fake_event_publisher: FakeEventPublisher,
    email_verification_config: EmailVerificationConfig,
) -> EmailVerificationService:
    return EmailVerificationService(
        uow=fake_auth_uow,
        secret_cipher=secret_cipher,
        task_bus=fake_task_bus,
        event_publisher=AuthEventPublisher(fake_event_publisher),
        config=email_verification_config,
    )
