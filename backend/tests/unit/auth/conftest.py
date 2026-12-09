import pytest

from app.auth.application.services.account import AccountService
from app.auth.application.services.auth import AuthService
from app.auth.application.services.auth_config import AuthConfigService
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


@pytest.fixture
def token_issuer(deterministic_hasher: Sha256DeterministicHasher, jwt_service: JWTService) -> TokenIssuer:
    return TokenIssuer(
        deterministic_hasher=deterministic_hasher,
        access_token_issuer=jwt_service,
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
def account_service(fake_auth_uow: FakeAuthUnitOfWork, fake_event_publisher: FakeEventPublisher) -> AccountService:
    return AccountService(uow=fake_auth_uow, event_publisher=AuthEventPublisher(fake_event_publisher))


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
    )
