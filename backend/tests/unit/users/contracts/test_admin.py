"""
Пределы конфига users живут в request-схеме правки администратором; тип хранения несёт только форму.

Начальные значения seed'а пишут конфиг в обход HTTP, поэтому их прогоняет через ту же request-схему тест.
"""

import dataclasses
import datetime as dt

import pytest
from pydantic import ValidationError

from app.shared.types import DictStrAny
from app.users.application.schemas.results import GetUsersConfigResult
from app.users.contracts.admin import (
    AdminGetUsersConfigResponse,
    AdminUpdateUsersConfigRequest,
    UsersConfigSnapshot,
)
from app.users.scripts.seed_config import DEFAULT_SNAPSHOT
from tests.builders import make_users_config_snapshot


def test_config_defaults_pass_admin_request_schema() -> None:
    """Начальные значения деплоя подчиняются пределам правки."""
    UsersConfigSnapshot.model_validate(dataclasses.asdict(DEFAULT_SNAPSHOT))


@pytest.mark.parametrize("retention_days", [1, 1825])
def test_admin_update_users_config_request_limit_value_accepted(
    update_users_config_body: DictStrAny, retention_days: int
) -> None:
    """Каждая граница предела правки — допустимое значение."""
    update_users_config_body["snapshot"]["outboxEvent"]["retentionDays"] = retention_days

    request = AdminUpdateUsersConfigRequest.model_validate(update_users_config_body)

    assert request.snapshot.outbox_event.retention_days == retention_days


@pytest.mark.parametrize("retention_days", [0, 1826])
def test_admin_update_users_config_request_out_of_limits_rejected(
    update_users_config_body: DictStrAny, retention_days: int
) -> None:
    """Значение за границей предела правки не проходит схему запроса."""
    update_users_config_body["snapshot"]["outboxEvent"]["retentionDays"] = retention_days

    with pytest.raises(ValidationError):
        AdminUpdateUsersConfigRequest.model_validate(update_users_config_body)


@pytest.mark.parametrize(
    "path",
    [(), ("snapshot",), ("snapshot", "outboxEvent")],
    ids=["body", "snapshot", "outbox-event"],
)
def test_admin_update_users_config_request_extra_key_rejected(
    update_users_config_body: DictStrAny, path: tuple[str, ...]
) -> None:
    """Лишний ключ на любом уровне — опечатка администратора, а не молча проигнорированное поле."""
    target = update_users_config_body
    for key in path:
        target = target[key]

    target["typo"] = 1

    with pytest.raises(ValidationError):
        AdminUpdateUsersConfigRequest.model_validate(update_users_config_body)


def test_admin_update_users_config_request_missing_group_rejected(update_users_config_body: DictStrAny) -> None:
    """Конфиг сохраняется только целиком: без группы событий запрос не проходит."""
    del update_users_config_body["snapshot"]["outboxEvent"]

    with pytest.raises(ValidationError):
        AdminUpdateUsersConfigRequest.model_validate(update_users_config_body)


def test_admin_get_users_config_response_saved_value_outside_edit_limits_rendered() -> None:
    """Ответ отдаёт сохранённое как есть: пределы правки, ужесточённые позже, не превращают чтение в 500."""
    result = GetUsersConfigResult(
        version=1,
        snapshot=make_users_config_snapshot(event_retention_days=3_650),
        created_at=dt.datetime(2026, 12, 5, tzinfo=dt.UTC),
        created_by=None,
    )

    response = AdminGetUsersConfigResponse.model_validate(result, from_attributes=True)

    assert response.snapshot.outbox_event.retention_days == 3_650
