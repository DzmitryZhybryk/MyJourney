"""
Пределы конфига media живут в request-схеме правки администратором; тип хранения несёт только форму.

Начальные значения seed'а пишут конфиг в обход HTTP, поэтому их прогоняет через ту же request-схему тест.
"""

import dataclasses
import datetime as dt

import pytest
from pydantic import ValidationError

from app.media.application.schemas.results import GetMediaConfigResult
from app.media.presentation.admin.schemas import (
    AdminGetMediaConfigResponse,
    AdminUpdateMediaConfigRequest,
    MediaConfigSnapshot,
)
from app.media.scripts.seed_config import DEFAULT_SNAPSHOT
from app.shared.types import DictStrAny
from tests.builders import make_media_config_snapshot


def test_config_defaults_pass_admin_request_schema() -> None:
    """Начальные значения деплоя подчиняются пределам правки."""
    MediaConfigSnapshot.model_validate(dataclasses.asdict(DEFAULT_SNAPSHOT))


def test_admin_update_media_config_request_valid_body_accepted(update_media_config_body: DictStrAny) -> None:
    """Тело со всеми видами и разумными значениями проходит схему."""
    request = AdminUpdateMediaConfigRequest.model_validate(update_media_config_body)

    assert request.snapshot.avatar.min_side == 512


@pytest.mark.parametrize(
    ("kind", "field", "value"),
    [
        ("avatar", "maxSizeBytes", 0),
        ("avatar", "minSide", 0),
        ("avatar", "formats", []),
        ("journeyVideo", "maxSizeBytes", -1),
        ("journeyVideo", "formats", []),
        ("avatar", "formats", ["video/mp4"]),
        ("journeyVideo", "formats", ["image/jpeg"]),
    ],
    ids=[
        "zero-size",
        "zero-side",
        "no-image-formats",
        "negative-video-size",
        "no-video-formats",
        "video-format-for-image",
        "image-format-for-video",
    ],
)
def test_admin_update_media_config_request_out_of_limits_rejected(
    update_media_config_body: DictStrAny, kind: str, field: str, value: object
) -> None:
    """Каждый предел правки проверяется схемой запроса."""
    update_media_config_body["snapshot"][kind][field] = value

    with pytest.raises(ValidationError):
        AdminUpdateMediaConfigRequest.model_validate(update_media_config_body)


@pytest.mark.parametrize(
    "path",
    [(), ("snapshot",), ("snapshot", "avatar")],
    ids=["body", "snapshot", "kind"],
)
def test_admin_update_media_config_request_extra_key_rejected(
    update_media_config_body: DictStrAny, path: tuple[str, ...]
) -> None:
    """Лишний ключ на любом уровне — опечатка администратора, а не молча проигнорированное поле."""
    target = update_media_config_body
    for key in path:
        target = target[key]
    target["typo"] = 1

    with pytest.raises(ValidationError):
        AdminUpdateMediaConfigRequest.model_validate(update_media_config_body)


def test_admin_update_media_config_request_missing_kind_rejected(update_media_config_body: DictStrAny) -> None:
    """Конфиг сохраняется только целиком: без одного вида запрос не проходит."""
    del update_media_config_body["snapshot"]["journeyVideo"]

    with pytest.raises(ValidationError):
        AdminUpdateMediaConfigRequest.model_validate(update_media_config_body)


def test_admin_get_media_config_response_saved_value_below_edit_limits_rendered() -> None:
    """Ответ отдаёт сохранённое как есть: пределы правки, ужесточённые позже, не превращают чтение в 500."""
    result = GetMediaConfigResult(
        version=1,
        snapshot=make_media_config_snapshot(avatar_min_side=0),
        created_at=dt.datetime(2026, 11, 21, tzinfo=dt.UTC),
        created_by=None,
    )

    response = AdminGetMediaConfigResponse.model_validate(result, from_attributes=True)

    assert response.snapshot.avatar.min_side == 0
