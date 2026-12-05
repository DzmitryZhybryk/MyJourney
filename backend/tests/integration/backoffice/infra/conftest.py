import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.backoffice.infra.repositories import AccountRepository


@pytest.fixture
def account_repository(db_session: AsyncSession) -> AccountRepository:
    return AccountRepository(db_session)
