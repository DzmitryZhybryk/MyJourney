"""Боевой путь ошибки до тела ответа покрыт api-тестами; здесь — ветки, до которых через приложение не дойти."""

import datetime as dt
import json

import pytest
from starlette.requests import Request

from app.shared.exceptions import (
    AppError,
    InternalError,
    InvariantViolationError,
    NotFoundError,
    TemporaryError,
)
from app.shared.infra.fastapi.errors.handlers import app_error_handler, global_exception_handler


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code", "expected_message"),
    [
        (
            TemporaryError(message="S3 503 for u1/f1", details={"key": "u1/f1"}),
            503,
            "temporary",
            TemporaryError.message,
        ),
        (InternalError(message="pool exhausted", details={"pool": "db"}), 500, "internal", InternalError.message),
    ],
)
def test_app_error_handler_server_fault_hides_instance_message_and_details(
    bare_request: Request, error: AppError, expected_status: int, expected_code: str, expected_message: str
) -> None:
    """Серверный сбой отдаёт code и сообщение класса, без details и сообщения экземпляра."""
    response = app_error_handler(bare_request, error)

    body = json.loads(bytes(response.body))
    assert response.status_code == expected_status
    assert (body["code"], body["message"], body["details"]) == (expected_code, expected_message, None)


def test_app_error_handler_temporary_error_with_retry_after_sets_header(bare_request: Request) -> None:
    """Временный сбой со сроком зависимости → ``Retry-After`` в целых секундах, округлённых вверх."""
    response = app_error_handler(bare_request, TemporaryError(retry_after=dt.timedelta(seconds=59.2)))

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"


@pytest.mark.parametrize("error", [TemporaryError(), InternalError(), NotFoundError()])
def test_app_error_handler_without_retry_after_omits_header(bare_request: Request, error: AppError) -> None:
    """Срок неизвестен или ошибка не временная — заголовка ``Retry-After`` нет."""
    response = app_error_handler(bare_request, error)

    assert "Retry-After" not in response.headers


def test_app_error_handler_client_error_keeps_instance_message_and_details(bare_request: Request) -> None:
    """Ошибка запроса отдаёт сообщение и детали экземпляра: по ``details.field`` фронт подсвечивает поле."""
    response = app_error_handler(bare_request, NotFoundError(message="Поездка не найдена", details={"field": "id"}))

    body = json.loads(bytes(response.body))
    assert response.status_code == 404
    assert (body["message"], body["details"]) == ("Поездка не найдена", {"field": "id"})


def test_app_error_handler_with_non_app_error_returns_internal(bare_request: Request) -> None:
    """Исключение вне ``AppError`` → 500 ``{code: internal}`` (страховка)."""
    response = app_error_handler(bare_request, ValueError("boom"))

    assert response.status_code == 500
    assert json.loads(bytes(response.body)) == {"code": "internal", "message": "Внутренняя ошибка сервера"}


def test_global_exception_handler_app_error_delegates_to_envelope(bare_request: Request) -> None:
    """``AppError`` уходит в ``app_error_handler`` (статус по категории)."""
    response = global_exception_handler(bare_request, NotFoundError())

    assert response.status_code == 404
    assert json.loads(bytes(response.body))["code"] == "not_found"


def test_global_exception_handler_invariant_violation_returns_internal_without_context(
    bare_request: Request,
) -> None:
    """Нарушение инварианта → 500 ``{code: internal}``, данные из сообщения клиенту не уходят."""
    response = global_exception_handler(bare_request, InvariantViolationError(key="secret-key"))

    assert response.status_code == 500
    assert json.loads(bytes(response.body)) == {"code": "internal", "message": "Внутренняя ошибка сервера"}
