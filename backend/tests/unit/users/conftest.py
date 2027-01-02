import pytest

from app.users.application.services.cleanup import CleanupService
from app.users.application.services.users_config import UsersConfigService
from tests.fakes import FakeUserUnitOfWork


@pytest.fixture
def users_config_service(fake_user_uow: FakeUserUnitOfWork) -> UsersConfigService:
    return UsersConfigService(fake_user_uow)


@pytest.fixture
def cleanup_service(fake_user_uow: FakeUserUnitOfWork) -> CleanupService:
    return CleanupService(fake_user_uow)
