from collections.abc import Callable
from typing import Any

import pytest
from fastapi import APIRouter

from app.users.presentation.admin.routes import users_admin_router
from app.users.presentation.dependencies import user_uow_dependency
from app.users.presentation.routes import users_router
from tests.fakes import FakeUserUnitOfWork


@pytest.fixture
def router() -> APIRouter:
    wrapper = APIRouter()
    wrapper.include_router(users_router, prefix="/users")
    wrapper.include_router(users_admin_router, prefix="/admin/users")
    return wrapper


@pytest.fixture
def router_prefix() -> str:
    return "/v1"


@pytest.fixture
def dependency_overrides(fake_user_uow: FakeUserUnitOfWork) -> dict[Callable[..., Any], Callable[..., Any]]:
    return {user_uow_dependency: lambda: fake_user_uow}
