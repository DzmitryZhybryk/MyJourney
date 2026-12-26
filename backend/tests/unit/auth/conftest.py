from typing import Final

import pytest

from app.auth.application.services.account import AccountService
from app.auth.application.services.auth import AuthService
from app.auth.application.services.auth_config import AuthConfigService
from app.auth.application.services.cleanup import CleanupService
from app.auth.application.services.email_verification import EmailVerificationService
from app.auth.application.services.token_issuer import TokenIssuer
from app.auth.infra.access_token_signer import JWTAccessTokenSigner
from app.auth.infra.event_publisher import AuthEventPublisher
from app.shared.infra.centrifugo.publisher import TaskBusBrowserChannelPublisher
from app.shared.infra.crypto.fernet import FernetSecretCipher
from app.shared.infra.crypto.sha256 import Sha256DeterministicHasher
from tests.builders import ACCESS_TOKEN_AUDIENCE, ACCESS_TOKEN_ISSUER
from tests.fakes import (
    FakeAuthUnitOfWork,
    FakeEmailVerificationService,
    FakeEventPublisher,
    FakeSaltedHasher,
    FakeTaskBus,
    FakeUsersClient,
)

_ACCESS_TOKEN_EXPIRE_MINUTES: Final[int] = 15


@pytest.fixture
def access_token_signer(jwt_key_pair: tuple[str, str]) -> JWTAccessTokenSigner:
    private_key_pem, _ = jwt_key_pair
    return JWTAccessTokenSigner(
        private_key=private_key_pem,
        algorithm="ES256",
        issuer=ACCESS_TOKEN_ISSUER,
        audience=ACCESS_TOKEN_AUDIENCE,
        access_token_expire_minutes=_ACCESS_TOKEN_EXPIRE_MINUTES,
    )


@pytest.fixture
def token_issuer(
    deterministic_hasher: Sha256DeterministicHasher,
    access_token_signer: JWTAccessTokenSigner,
) -> TokenIssuer:
    return TokenIssuer(
        deterministic_hasher=deterministic_hasher,
        access_token_signer=access_token_signer,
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
def account_service(
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_event_publisher: FakeEventPublisher,
    fake_task_bus: FakeTaskBus,
) -> AccountService:
    return AccountService(
        uow=fake_auth_uow,
        event_publisher=AuthEventPublisher(fake_event_publisher),
        browser_channel_publisher=TaskBusBrowserChannelPublisher(fake_task_bus),
    )


@pytest.fixture
def cleanup_service(fake_auth_uow: FakeAuthUnitOfWork) -> CleanupService:
    return CleanupService(fake_auth_uow)


@pytest.fixture
def auth_config_service(fake_auth_uow: FakeAuthUnitOfWork) -> AuthConfigService:
    return AuthConfigService(fake_auth_uow)


@pytest.fixture
def email_verification_service(
    fake_auth_uow: FakeAuthUnitOfWork,
    secret_cipher: FernetSecretCipher,
    fake_task_bus: FakeTaskBus,
    fake_event_publisher: FakeEventPublisher,
) -> EmailVerificationService:
    return EmailVerificationService(
        uow=fake_auth_uow,
        secret_cipher=secret_cipher,
        task_bus=fake_task_bus,
        event_publisher=AuthEventPublisher(fake_event_publisher),
        browser_channel_publisher=TaskBusBrowserChannelPublisher(fake_task_bus),
    )
