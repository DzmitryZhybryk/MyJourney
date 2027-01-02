"""
Кого пускает каждый маршрут боевого приложения; файлы маршрутов доменов этого не повторяют.

Компоненты не подняты, поэтому пропущенный запрос дальше падает (422, 500) — важно лишь, что это не 401 и не 403.
"""

import re
from collections.abc import Callable
from typing import Final
from uuid import uuid4

import pytest
from httpx import AsyncClient
from structlog.testing import capture_logs

from app.shared.access import PermissionEnum
from app.shared.infra.fastapi.app import BFastAPI
from app.shared.types import DictStrAny

type Route = tuple[str, str]

_PUBLIC_ROUTES: Final[frozenset[Route]] = frozenset(
    {
        ("GET", "/healthz/"),
        ("POST", "/v1/auth/register/"),
        ("POST", "/v1/auth/login/"),
        ("POST", "/v1/auth/logout/"),
        ("POST", "/v1/auth/refresh/"),
        ("GET", "/v1/media/config/"),
    },
)
_ADMIN_ROUTE_PERMISSIONS: Final[dict[Route, PermissionEnum]] = {
    ("GET", "/v1/admin/auth/accounts/"): PermissionEnum.AUTH_ACCOUNTS_READ,
    ("GET", "/v1/admin/auth/account-options/"): PermissionEnum.AUTH_ACCOUNTS_READ,
    ("PATCH", "/v1/admin/auth/accounts/{account_id}/role/"): PermissionEnum.AUTH_ROLES_EDIT,
    ("GET", "/v1/admin/auth/config/"): PermissionEnum.AUTH_CONFIG_READ,
    ("PUT", "/v1/admin/auth/config/"): PermissionEnum.AUTH_CONFIG_EDIT,
    ("GET", "/v1/admin/backoffice/accounts/"): PermissionEnum.BACKOFFICE_ACCOUNTS_READ,
    ("GET", "/v1/admin/media/config/"): PermissionEnum.MEDIA_CONFIG_READ,
    ("PUT", "/v1/admin/media/config/"): PermissionEnum.MEDIA_CONFIG_EDIT,
    ("GET", "/v1/admin/users/config/"): PermissionEnum.USERS_CONFIG_READ,
    ("PUT", "/v1/admin/users/config/"): PermissionEnum.USERS_CONFIG_EDIT,
}


def _routes(openapi_schema: DictStrAny) -> set[Route]:
    return {(method.upper(), path) for path, path_item in openapi_schema["paths"].items() for method in path_item}


def _url(path: str) -> str:
    return re.sub(r"\{\w+\}", str(uuid4()), path)


async def test_every_route_except_public_without_token_returns_401(
    production_app: BFastAPI,
    openapi_schema: DictStrAny,
    make_async_client: Callable[[BFastAPI], AsyncClient],
) -> None:
    """Без токена любой маршрут, кроме перечисленных публичных, отвечает 401 ``auth.invalid_access_token``."""
    protected_routes = _routes(openapi_schema) - _PUBLIC_ROUTES
    responses = {}
    with capture_logs():
        async with make_async_client(production_app) as client:
            for method, path in protected_routes:
                response = await client.request(method, _url(path))
                responses[method, path] = (response.status_code, response.json().get("code"))

    assert protected_routes
    assert {
        route: response for route, response in responses.items() if response != (401, "auth.invalid_access_token")
    } == {}


def test_every_admin_route_has_permission_in_table(openapi_schema: DictStrAny) -> None:
    """Новый админский маршрут без строки в таблице прав роняет тест: иначе его право никто не проверит."""
    admin_routes = {(method, path) for method, path in _routes(openapi_schema) if path.startswith("/v1/admin/")}

    assert admin_routes == set(_ADMIN_ROUTE_PERMISSIONS)


@pytest.mark.parametrize(
    ("method", "path", "permission"),
    [pytest.param(*route, permission, id=" ".join(route)) for route, permission in _ADMIN_ROUTE_PERMISSIONS.items()],
)
async def test_admin_route_without_its_permission_returns_403(
    production_app: BFastAPI,
    make_async_client: Callable[[BFastAPI], AsyncClient],
    mint_access_token: Callable[..., str],
    method: str,
    path: str,
    permission: PermissionEnum,
) -> None:
    """Одного нужного права хватает, а всех остальных вместе — нет: 403 ``permission_required``."""
    only_its_permission = mint_access_token(user_id=uuid4(), permissions=frozenset({permission.value}))
    all_other_permissions = mint_access_token(
        user_id=uuid4(),
        permissions=frozenset(other.value for other in PermissionEnum if other is not permission),
    )

    with capture_logs():
        async with make_async_client(production_app) as client:
            allowed = await client.request(
                method, _url(path), headers={"Authorization": f"Bearer {only_its_permission}"}
            )
            denied = await client.request(
                method, _url(path), headers={"Authorization": f"Bearer {all_other_permissions}"}
            )

    assert allowed.status_code not in {401, 403}
    assert (denied.status_code, denied.json()["code"]) == (403, "permission_required")
