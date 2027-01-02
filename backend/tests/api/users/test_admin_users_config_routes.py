"""Токены админа выпускает настоящий ``TokenIssuer`` (``issue_access_token``): права приходят из карты ролей."""

from collections.abc import Callable
from typing import Final

from httpx import AsyncClient

from app.auth.domain.entities import UserCredentialsEntity
from app.auth.domain.enums import UserRoleEnum
from tests.builders import ADMIN_ID, make_user_credentials, make_users_config_entity, make_users_config_snapshot
from tests.fakes import FakeUsersConfigRepository

_ADMIN_PATH: Final[str] = "/v1/admin/users/config/"


async def test_get_users_config_admin_token_returns_200_version_and_author(
    client: AsyncClient,
    fake_users_config_repository: FakeUsersConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """Админ получает последнюю версию с номером, автором и значениями в camelCase."""
    await fake_users_config_repository.insert_users_config(
        make_users_config_entity(
            version=2, snapshot=make_users_config_snapshot(event_retention_days=30), created_by=ADMIN_ID
        )
    )
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.get(_ADMIN_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert (body["version"], body["createdBy"]) == (2, str(ADMIN_ID))
    assert body["snapshot"] == {"outboxEvent": {"retentionDays": 30}}


async def test_update_users_config_admin_token_returns_204_and_writes_next_version_by_caller(
    client: AsyncClient,
    fake_users_config_repository: FakeUsersConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """204: правка второй версии записана третьей — с автором из токена и значением из тела."""
    await fake_users_config_repository.insert_users_config(make_users_config_entity(version=2, created_by=ADMIN_ID))
    admin = make_user_credentials(role=UserRoleEnum.ADMIN)

    response = await client.put(
        _ADMIN_PATH,
        json={"editedVersion": 2, "snapshot": {"outboxEvent": {"retentionDays": 30}}},
        headers={"Authorization": f"Bearer {issue_access_token(admin)}"},
    )

    assert response.status_code == 204
    stored = fake_users_config_repository.versions[3]
    assert (stored.snapshot, stored.created_by) == (
        make_users_config_snapshot(event_retention_days=30),
        admin.user_id,
    )


async def test_update_users_config_stale_version_returns_409(
    client: AsyncClient,
    fake_users_config_repository: FakeUsersConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """409 ``config_version_conflict``, когда правили не последнюю версию."""
    await fake_users_config_repository.insert_users_config(make_users_config_entity(version=2, created_by=ADMIN_ID))
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.put(
        _ADMIN_PATH,
        json={"editedVersion": 1, "snapshot": {"outboxEvent": {"retentionDays": 30}}},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "config_version_conflict"
    assert list(fake_users_config_repository.versions) == [1, 2]
