import pytest

from app.users.application.services.cleanup import CleanupService
from tests.fakes import FakeUserUnitOfWork


@pytest.fixture
def cleanup_service(fake_user_uow: FakeUserUnitOfWork) -> CleanupService:
    return CleanupService(fake_user_uow)
