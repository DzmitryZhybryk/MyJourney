"""Токены выпускает настоящий ``TokenIssuer`` (``issue_access_token``): право приходит из карты ролей, а не руками."""

from collections.abc import Callable
from typing import Final

from httpx import AsyncClient

from app.auth.domain.entities import UserCredentialsEntity
from app.auth.domain.enums import UserRoleEnum
from app.media.domain.enums import ImageFormatEnum, VideoFormatEnum
from app.media.domain.value_objects import ImageKindRules, MediaConfigSnapshot, VideoKindRules
from app.shared.types import DictStrAny
from tests.builders import ADMIN_ID, make_media_config_entity, make_user_credentials
from tests.fakes import FakeMediaConfigRepository

_PUBLIC_PATH: Final[str] = "/v1/media/config/"
_ADMIN_PATH: Final[str] = "/v1/admin/media/config/"

_EDIT_BODY: Final[DictStrAny] = {
    "editedVersion": 1,
    "snapshot": {
        "avatar": {"maxSizeBytes": 1_000, "formats": ["image/jpeg"], "minSide": 640},
        "journeyPhoto": {"maxSizeBytes": 2_000, "formats": ["image/png"], "minSide": 1280},
        "journeyVideo": {"maxSizeBytes": 3_000, "formats": ["video/mp4"]},
    },
}


async def test_get_upload_rules_without_token_returns_200_camelcase_rules(
    client: AsyncClient,
    fake_media_config_repository: FakeMediaConfigRepository,
) -> None:
    """Публичные правила отдаются без токена, с осью стороны и без версии и автора."""
    await fake_media_config_repository.insert_media_config(make_media_config_entity(created_by=ADMIN_ID))

    response = await client.get(_PUBLIC_PATH)

    assert response.status_code == 200
    body = response.json()
    assert body["avatar"]["minSideAxis"] == "short"
    assert body["journeyPhoto"]["minSideAxis"] == "long"
    assert set(body) == {"avatar", "journeyPhoto", "journeyVideo"}


async def test_get_media_config_admin_token_returns_200_version_and_author(
    client: AsyncClient,
    fake_media_config_repository: FakeMediaConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """Админ получает последнюю версию с номером и автором."""
    await fake_media_config_repository.insert_media_config(make_media_config_entity(created_by=ADMIN_ID))
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.get(_ADMIN_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert (body["version"], body["createdBy"]) == (1, str(ADMIN_ID))
    assert body["snapshot"]["avatar"]["minSide"] == 512


async def test_update_media_config_admin_token_returns_204_and_writes_next_version_by_caller(
    client: AsyncClient,
    fake_media_config_repository: FakeMediaConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """204: правка второй версии записана третьей — с автором из токена и каждым значением из тела."""
    for version in (1, 2):
        await fake_media_config_repository.insert_media_config(make_media_config_entity(version=version))
    admin = make_user_credentials(role=UserRoleEnum.ADMIN)

    response = await client.put(
        _ADMIN_PATH,
        json={**_EDIT_BODY, "editedVersion": 2},
        headers={"Authorization": f"Bearer {issue_access_token(admin)}"},
    )

    assert response.status_code == 204
    stored = fake_media_config_repository.versions[3]
    assert stored.created_by == admin.user_id
    assert stored.snapshot == MediaConfigSnapshot(
        avatar=ImageKindRules(max_size_bytes=1_000, formats=frozenset({ImageFormatEnum.JPEG}), min_side=640),
        journey_photo=ImageKindRules(max_size_bytes=2_000, formats=frozenset({ImageFormatEnum.PNG}), min_side=1280),
        journey_video=VideoKindRules(max_size_bytes=3_000, formats=frozenset({VideoFormatEnum.MP4})),
    )


async def test_update_media_config_stale_version_returns_409(
    client: AsyncClient,
    fake_media_config_repository: FakeMediaConfigRepository,
    issue_access_token: Callable[[UserCredentialsEntity], str],
) -> None:
    """409 ``config_version_conflict``, когда правили не последнюю версию."""
    for version in (1, 2):
        await fake_media_config_repository.insert_media_config(make_media_config_entity(version=version))
    token = issue_access_token(make_user_credentials(role=UserRoleEnum.ADMIN))

    response = await client.put(_ADMIN_PATH, json=_EDIT_BODY, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 409
    assert response.json()["code"] == "config_version_conflict"
    assert list(fake_media_config_repository.versions) == [1, 2]
