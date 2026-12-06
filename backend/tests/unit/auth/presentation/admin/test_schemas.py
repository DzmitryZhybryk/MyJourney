"""
Пределы конфига auth живут в request-схеме правки администратором; тип хранения несёт только форму.

Файл начальных значений пишет конфиг в обход HTTP, поэтому его прогоняет через ту же request-схему тест.
"""

import datetime as dt
from pathlib import Path
from typing import Final

import pytest
from pydantic import ValidationError

from app.auth.application.ports.auth_config_repository import AuthConfigSnapshot as StoredSnapshot
from app.auth.application.schemas.results import GetAuthConfigResult
from app.auth.exceptions import ResendCooldownTooLongError
from app.auth.presentation.admin.schemas import (
    AdminGetAuthConfigResponse,
    AdminUpdateAuthConfigRequest,
    AuthConfigSnapshot,
)
from app.shared.types import DictStrAny
from tests.builders import make_auth_config_snapshot

_DEFAULTS_PATH: Final[Path] = Path(__file__).resolve().parents[5] / "app" / "auth" / "scripts" / "config_defaults.json"


def test_config_defaults_file_passes_admin_request_schema() -> None:
    """Начальные значения деплоя читаются так же, как их читает сид, и подчиняются пределам правки."""
    stored_snapshot = StoredSnapshot.model_validate_json(_DEFAULTS_PATH.read_text(encoding="utf-8"))

    AuthConfigSnapshot.model_validate(stored_snapshot.model_dump(mode="json"))


@pytest.mark.parametrize(
    ("group", "field", "value"),
    [
        ("emailVerification", "ttlMinutes", 5),
        ("emailVerification", "ttlMinutes", 60),
        ("emailVerification", "maxAttempts", 3),
        ("emailVerification", "maxAttempts", 10),
        ("emailVerification", "resendCooldownSeconds", 30),
        ("emailVerification", "resendCooldownSeconds", 600),
        ("emailVerification", "retentionDays", 0),
        ("emailVerification", "retentionDays", 90),
        ("refreshToken", "ttlDays", 1),
        ("refreshToken", "ttlDays", 365),
        ("refreshToken", "retentionDays", 0),
        ("refreshToken", "retentionDays", 90),
    ],
)
def test_admin_update_auth_config_request_limit_value_accepted(
    update_auth_config_body: DictStrAny, group: str, field: str, value: int
) -> None:
    """Каждая граница предела правки — допустимое значение."""
    update_auth_config_body["snapshot"][group][field] = value

    request = AdminUpdateAuthConfigRequest.model_validate(update_auth_config_body)

    assert request.snapshot.model_dump(by_alias=True)[group][field] == value


@pytest.mark.parametrize(
    ("group", "field", "value"),
    [
        ("emailVerification", "ttlMinutes", 4),
        ("emailVerification", "ttlMinutes", 61),
        ("emailVerification", "maxAttempts", 2),
        ("emailVerification", "maxAttempts", 11),
        ("emailVerification", "resendCooldownSeconds", 29),
        ("emailVerification", "resendCooldownSeconds", 601),
        ("emailVerification", "retentionDays", -1),
        ("emailVerification", "retentionDays", 91),
        ("refreshToken", "ttlDays", 0),
        ("refreshToken", "ttlDays", 366),
        ("refreshToken", "retentionDays", -1),
        ("refreshToken", "retentionDays", 91),
    ],
)
def test_admin_update_auth_config_request_out_of_limits_rejected(
    update_auth_config_body: DictStrAny, group: str, field: str, value: int
) -> None:
    """Значение за границей предела правки не проходит схему запроса."""
    update_auth_config_body["snapshot"][group][field] = value

    with pytest.raises(ValidationError):
        AdminUpdateAuthConfigRequest.model_validate(update_auth_config_body)


@pytest.mark.parametrize(("ttl_minutes", "resend_cooldown_seconds"), [(5, 300), (5, 600), (10, 600)])
def test_admin_update_auth_config_request_cooldown_not_shorter_than_code_ttl_raises_cooldown_too_long(
    update_auth_config_body: DictStrAny, ttl_minutes: int, resend_cooldown_seconds: int
) -> None:
    """Пауза не короче срока жизни кода — кодированная ошибка правила, а не общая ошибка валидации."""
    rules = update_auth_config_body["snapshot"]["emailVerification"]
    rules["ttlMinutes"] = ttl_minutes
    rules["resendCooldownSeconds"] = resend_cooldown_seconds

    with pytest.raises(ResendCooldownTooLongError):
        AdminUpdateAuthConfigRequest.model_validate(update_auth_config_body)


def test_admin_update_auth_config_request_cooldown_just_shorter_than_code_ttl_accepted(
    update_auth_config_body: DictStrAny,
) -> None:
    """Пауза на секунду короче срока жизни кода допустима."""
    rules = update_auth_config_body["snapshot"]["emailVerification"]
    rules["ttlMinutes"] = 5
    rules["resendCooldownSeconds"] = 299

    request = AdminUpdateAuthConfigRequest.model_validate(update_auth_config_body)

    assert request.snapshot.email_verification.resend_cooldown_seconds == 299


@pytest.mark.parametrize(
    "path",
    [(), ("snapshot",), ("snapshot", "emailVerification"), ("snapshot", "refreshToken")],
    ids=["body", "snapshot", "email-verification", "refresh-token"],
)
def test_admin_update_auth_config_request_extra_key_rejected(
    update_auth_config_body: DictStrAny, path: tuple[str, ...]
) -> None:
    """Лишний ключ на любом уровне — опечатка администратора, а не молча проигнорированное поле."""
    target = update_auth_config_body
    for key in path:
        target = target[key]
    target["typo"] = 1

    with pytest.raises(ValidationError):
        AdminUpdateAuthConfigRequest.model_validate(update_auth_config_body)


@pytest.mark.parametrize("group", ["emailVerification", "refreshToken"])
def test_admin_update_auth_config_request_missing_group_rejected(
    update_auth_config_body: DictStrAny, group: str
) -> None:
    """Конфиг сохраняется только целиком: без одной группы запрос не проходит."""
    del update_auth_config_body["snapshot"][group]

    with pytest.raises(ValidationError):
        AdminUpdateAuthConfigRequest.model_validate(update_auth_config_body)


def test_admin_get_auth_config_response_saved_value_outside_edit_limits_rendered() -> None:
    """Ответ отдаёт сохранённое как есть: пределы правки, ужесточённые позже, не превращают чтение в 500."""
    result = GetAuthConfigResult(
        version=1,
        snapshot=make_auth_config_snapshot(max_attempts=1, resend_cooldown_seconds=3_600),
        created_at=dt.datetime(2026, 12, 5, tzinfo=dt.UTC),
        created_by=None,
    )

    response = AdminGetAuthConfigResponse.model_validate(result, from_attributes=True)

    assert response.snapshot.email_verification.max_attempts == 1
    assert response.snapshot.email_verification.resend_cooldown_seconds == 3_600


def test_stored_snapshot_extra_key_ignored_on_read() -> None:
    """Тип хранения читает строку с полем, которого код уже не знает: форма, а не пределы."""
    snapshot = StoredSnapshot.model_validate(
        {
            "email_verification": {
                "ttl_minutes": 1,
                "max_attempts": 1,
                "resend_cooldown_seconds": 1,
                "retention_days": 1,
                "retired_field": True,
            },
            "refresh_token": {"ttl_days": 1, "retention_days": 1, "retired_field": True},
        }
    )

    assert snapshot.refresh_token.ttl_days == 1
