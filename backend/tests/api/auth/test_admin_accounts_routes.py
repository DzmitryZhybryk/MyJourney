"""Токены выпускает настоящий ``TokenIssuer`` (``issue_access_token``): право приходит из карты ролей, а не руками."""

import datetime as dt
from collections.abc import Callable
from typing import Final
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.auth.domain.entities import UserCredentialsEntity
from app.auth.domain.enums import UserRoleEnum
from tests.builders import ADMIN_ID, TARGET_ACCOUNT_ID, make_user_credentials
from tests.fakes import FakeUserCredentialsRepository

_PATH: Final[str] = "/v1/admin/auth/accounts/"
_OPTIONS_PATH: Final[str] = "/v1/admin/auth/account-options/"


def _role_path(account_id: UUID) -> str:
    return f"{_PATH}{account_id}/role/"


async def test_get_accounts_by_ids_admin_token_returns_200_email_and_deleted_flag(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """Админ получает email и пометку удаления по каждому найденному id; неизвестный id в ответ не попадает."""
    active_entity = make_user_credentials(email="neo@example.com", username="neo")
    deleted_entity = make_user_credentials(
        email="smith@example.com",
        username="smith",
        deleted_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
    )
    for user_credentials_entity in (active_entity, deleted_entity):
        await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.get(
        _PATH,
        params={"ids": [str(active_entity.user_id), str(deleted_entity.user_id), str(uuid4())]},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    accounts = response.json()["accounts"]
    assert sorted(accounts, key=lambda account: account["email"]) == [
        {"id": str(active_entity.user_id), "email": "neo@example.com", "isDeleted": False},
        {"id": str(deleted_entity.user_id), "email": "smith@example.com", "isDeleted": True},
    ]


async def test_get_accounts_by_ids_user_token_returns_403(
    client: AsyncClient,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """403 ``permission_required`` у обычного пользователя."""
    token = issue_access_token(make_user_credentials())

    response = await client.get(_PATH, params={"ids": [str(uuid4())]}, headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["code"]) == (403, "permission_required")


async def test_get_accounts_by_ids_without_token_returns_401(client: AsyncClient) -> None:
    """401 без Bearer."""
    response = await client.get(_PATH, params={"ids": [str(uuid4())]})

    assert response.status_code == 401


@pytest.mark.parametrize(
    "ids",
    [
        pytest.param([], id="missing"),
        pytest.param([str(uuid4()) for _ in range(101)], id="over-limit"),
        pytest.param(["not-a-uuid"], id="malformed"),
    ],
)
async def test_get_accounts_by_ids_invalid_ids_returns_422(
    client: AsyncClient,
    issue_access_token: Callable[[UserCredentialsEntity], str],
    ids: list[str],
) -> None:
    """422 без id, больше 100 id или на id не в формате UUID."""
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.get(_PATH, params={"ids": ids}, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 422


async def test_get_account_options_admin_token_returns_200_roles_and_plans(
    client: AsyncClient,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """Админ получает все роли и тарифы значениями enum'ов в порядке объявления и переходы ролей."""
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.get(_OPTIONS_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {
        "roles": ["user", "admin"],
        "plans": ["free", "premium"],
        "roleTransitions": {"user": ["admin"], "admin": ["user"]},
    }


async def test_get_account_options_user_token_returns_403(
    client: AsyncClient,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """403 ``permission_required`` у обычного пользователя."""
    token = issue_access_token(make_user_credentials())

    response = await client.get(_OPTIONS_PATH, headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["code"]) == (403, "permission_required")


async def test_get_account_options_without_token_returns_401(client: AsyncClient) -> None:
    """401 без Bearer."""
    response = await client.get(_OPTIONS_PATH)

    assert response.status_code == 401


async def test_update_account_role_admin_token_returns_200_new_role_and_version(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """Админ меняет роль чужой учётной записи и получает её новую роль и версию."""
    admin_entity = make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN)
    await fake_user_credentials_repository.insert_user_credentials(admin_entity)
    await fake_user_credentials_repository.insert_user_credentials(make_user_credentials(user_id=TARGET_ACCOUNT_ID))

    response = await client.patch(
        _role_path(TARGET_ACCOUNT_ID),
        json={"role": "admin", "expectedVersion": 1},
        headers={"Authorization": f"Bearer {issue_access_token(admin_entity)}"},
    )

    assert (response.status_code, response.json()) == (200, {"role": "admin", "version": 2})


async def test_update_account_role_user_token_returns_403(
    client: AsyncClient,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """403 ``permission_required`` у обычного пользователя."""
    token = issue_access_token(make_user_credentials())

    response = await client.patch(
        _role_path(TARGET_ACCOUNT_ID),
        json={"role": "admin", "expectedVersion": 1},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert (response.status_code, response.json()["code"]) == (403, "permission_required")


async def test_update_account_role_without_token_returns_401(client: AsyncClient) -> None:
    """401 без Bearer."""
    response = await client.patch(_role_path(TARGET_ACCOUNT_ID), json={"role": "admin", "expectedVersion": 1})

    assert response.status_code == 401


async def test_update_account_role_own_account_returns_403(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """403 ``auth.own_role_change_forbidden`` на собственную учётную запись."""
    admin_entity = make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN)
    await fake_user_credentials_repository.insert_user_credentials(admin_entity)

    response = await client.patch(
        _role_path(ADMIN_ID),
        json={"role": "user", "expectedVersion": 1},
        headers={"Authorization": f"Bearer {issue_access_token(admin_entity)}"},
    )

    assert (response.status_code, response.json()["code"]) == (403, "auth.own_role_change_forbidden")


async def test_update_account_role_unknown_target_returns_404(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """404 ``auth.target_account_not_found``, когда учётной записи цели нет."""
    admin_entity = make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN)
    await fake_user_credentials_repository.insert_user_credentials(admin_entity)

    response = await client.patch(
        _role_path(TARGET_ACCOUNT_ID),
        json={"role": "admin", "expectedVersion": 1},
        headers={"Authorization": f"Bearer {issue_access_token(admin_entity)}"},
    )

    assert (response.status_code, response.json()["code"]) == (404, "auth.target_account_not_found")


async def test_update_account_role_stale_version_returns_409_with_current_role_and_version(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """409 ``auth.account_version_conflict``; ``details`` несут текущие роль и версию — по ним клиент чинит строку."""
    admin_entity = make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN)
    await fake_user_credentials_repository.insert_user_credentials(admin_entity)
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=TARGET_ACCOUNT_ID, role=UserRoleEnum.ADMIN, version=3),
    )

    response = await client.patch(
        _role_path(TARGET_ACCOUNT_ID),
        json={"role": "user", "expectedVersion": 2},
        headers={"Authorization": f"Bearer {issue_access_token(admin_entity)}"},
    )

    body = response.json()
    assert (response.status_code, body["code"]) == (409, "auth.account_version_conflict")
    assert body["details"] == {"role": "admin", "version": 3}


async def test_update_account_role_deleted_target_returns_410(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """410 ``auth.account_deleted``, когда учётная запись цели удалена."""
    admin_entity = make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN)
    await fake_user_credentials_repository.insert_user_credentials(admin_entity)
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=TARGET_ACCOUNT_ID, deleted_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC)),
    )

    response = await client.patch(
        _role_path(TARGET_ACCOUNT_ID),
        json={"role": "admin", "expectedVersion": 1},
        headers={"Authorization": f"Bearer {issue_access_token(admin_entity)}"},
    )

    assert (response.status_code, response.json()["code"]) == (410, "auth.account_deleted")


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"role": "admin", "expectedVersion": 0}, id="version-below-one"),
        pytest.param({"role": "owner", "expectedVersion": 1}, id="unknown-role"),
        pytest.param({"role": "admin"}, id="missing-version"),
        pytest.param({"role": "admin", "expectedVersion": 1, "plan": "premium"}, id="extra-field"),
    ],
)
async def test_update_account_role_invalid_body_returns_422(
    client: AsyncClient,
    issue_access_token: Callable[[UserCredentialsEntity], str],
    body: dict[str, object],
) -> None:
    """422 на версию меньше единицы, неизвестную роль, пропущенную версию или лишнее поле."""
    token = issue_access_token(make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN))

    response = await client.patch(
        _role_path(TARGET_ACCOUNT_ID), json=body, headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 422
