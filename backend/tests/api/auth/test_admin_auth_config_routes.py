"""Токены админа выпускает настоящий ``TokenIssuer`` (``issue_access_token``): права приходят из карты ролей."""

import copy
from collections.abc import Callable
from typing import Final
from uuid import uuid4

from httpx import AsyncClient

from app.auth.domain.entities import UserCredentialsEntity
from app.auth.domain.enums import UserRoleEnum
from app.shared.infra.jwt import PermissionEnum
from app.shared.types import DictStrAny
from tests.builders import ADMIN_ID, make_auth_config_entity, make_auth_config_snapshot, make_user_credentials
from tests.fakes import FakeAuthConfigRepository

_ADMIN_PATH: Final[str] = "/v1/admin/auth/config/"

_EDIT_BODY: Final[DictStrAny] = {
    "editedVersion": 1,
    "snapshot": {
        "emailVerification": {
            "ttlMinutes": 20,
            "maxAttempts": 4,
            "resendCooldownSeconds": 90,
            "retentionDays": 0,
        },
        "refreshToken": {"ttlDays": 14, "retentionDays": 2, "reuseWindowSeconds": 45},
    },
}


async def test_get_auth_config_admin_token_returns_200_version_and_author(
    client: AsyncClient,
    fake_auth_config_repository: FakeAuthConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """Админ получает последнюю версию с номером, автором и значениями в camelCase."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(version=2, snapshot=make_auth_config_snapshot(max_attempts=7), created_by=ADMIN_ID)
    )
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.get(_ADMIN_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert (body["version"], body["createdBy"]) == (2, str(ADMIN_ID))
    assert body["snapshot"]["emailVerification"]["maxAttempts"] == 7
    assert set(body["snapshot"]["refreshToken"]) == {"ttlDays", "retentionDays", "reuseWindowSeconds"}


async def test_update_auth_config_admin_token_returns_204_and_writes_next_version_by_caller(
    client: AsyncClient,
    fake_auth_config_repository: FakeAuthConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """204: новая версия записана с автором из токена и каждым значением из тела."""
    admin = make_user_credentials(role=UserRoleEnum.ADMIN)

    response = await client.put(
        _ADMIN_PATH, json=_EDIT_BODY, headers={"Authorization": f"Bearer {issue_access_token(admin)}"}
    )

    assert response.status_code == 204
    stored = fake_auth_config_repository.versions[2]
    assert stored.created_by == admin.user_id
    assert stored.snapshot == make_auth_config_snapshot(
        ttl_minutes=20,
        max_attempts=4,
        resend_cooldown_seconds=90,
        code_retention_days=0,
        session_ttl_days=14,
        session_retention_days=2,
        reuse_window_seconds=45,
    )


async def test_update_auth_config_stale_version_returns_409(
    client: AsyncClient,
    fake_auth_config_repository: FakeAuthConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """409 ``config_version_conflict``, когда правили не последнюю версию."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(version=2, snapshot=make_auth_config_snapshot(max_attempts=7), created_by=ADMIN_ID)
    )
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.put(_ADMIN_PATH, json=_EDIT_BODY, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 409
    assert response.json()["code"] == "config_version_conflict"
    assert list(fake_auth_config_repository.versions) == [1, 2]


async def test_update_auth_config_out_of_limits_returns_422(
    client: AsyncClient,
    fake_auth_config_repository: FakeAuthConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """422 на значение вне пределов; ничего не записано."""
    body = copy.deepcopy(_EDIT_BODY)
    body["snapshot"]["emailVerification"]["maxAttempts"] = 11
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.put(_ADMIN_PATH, json=body, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 422
    assert list(fake_auth_config_repository.versions) == [1]


async def test_update_auth_config_cooldown_not_shorter_than_code_ttl_returns_400(
    client: AsyncClient,
    fake_auth_config_repository: FakeAuthConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """400 ``auth.resend_cooldown_too_long``: пауза не короче срока жизни кода; ничего не записано."""
    body = copy.deepcopy(_EDIT_BODY)
    body["snapshot"]["emailVerification"].update(ttlMinutes=5, resendCooldownSeconds=300)
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.put(_ADMIN_PATH, json=body, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json()["code"] == "auth.resend_cooldown_too_long"
    assert list(fake_auth_config_repository.versions) == [1]


async def test_get_auth_config_edit_permission_only_returns_403(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """Чтение проверяет своё право: одного права на правку мало."""
    token = mint_access_token(user_id=uuid4(), permissions=frozenset({PermissionEnum.AUTH_CONFIG_EDIT.value}))

    response = await client.get(_ADMIN_PATH, headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["code"]) == (403, "permission_required")


async def test_update_auth_config_read_permission_only_returns_403(
    client: AsyncClient,
    fake_auth_config_repository: FakeAuthConfigRepository,
    mint_access_token: Callable[..., str],
) -> None:
    """Право на чтение не даёт править; ничего не записано."""
    token = mint_access_token(user_id=uuid4(), permissions=frozenset({PermissionEnum.AUTH_CONFIG_READ.value}))

    response = await client.put(_ADMIN_PATH, json=_EDIT_BODY, headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["code"]) == (403, "permission_required")
    assert list(fake_auth_config_repository.versions) == [1]


async def test_admin_auth_config_without_token_returns_401(client: AsyncClient) -> None:
    """401 без Bearer — и на чтение, и на правку."""
    read = await client.get(_ADMIN_PATH)
    write = await client.put(_ADMIN_PATH, json=_EDIT_BODY)

    assert (read.status_code, write.status_code) == (401, 401)
