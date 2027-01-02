from typing import Final

from app.shared.access import PermissionRequiredError
from app.shared.exceptions import InternalError
from app.shared.infra.fastapi.errors.examples import error_response_example
from app.shared.infra.fastapi.errors.schemas import ErrorResponse
from app.shared.infra.jwt import InvalidAccessTokenError
from app.shared.types import OpenAPIResponses

GET_ACCOUNTS_RESPONSES: Final[OpenAPIResponses] = {
    401: {
        "description": "Невалидный или истёкший access-токен",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(InvalidAccessTokenError),
            }
        },
    },
    403: {
        "description": "В токене нет права на просмотр списка аккаунтов",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(PermissionRequiredError),
            }
        },
    },
    500: {
        "description": "Внутренняя ошибка сервера",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(InternalError),
            }
        },
    },
}
