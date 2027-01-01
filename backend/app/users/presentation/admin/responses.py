from typing import Final

from app.shared.access import PermissionRequiredError
from app.shared.exceptions import InternalError
from app.shared.infra.fastapi.errors.examples import error_response_example
from app.shared.infra.fastapi.errors.schemas import ErrorResponse
from app.shared.infra.jwt import InvalidAccessTokenError
from app.shared.types import DictStrAny, OpenAPIResponses
from app.shared.versioned_config import ConfigVersionConflictError

_UNAUTHENTICATED_RESPONSE: Final[DictStrAny] = {
    "description": "Невалидный или истёкший access-токен",
    "model": ErrorResponse,
    "content": {
        "application/json": {
            "example": error_response_example(InvalidAccessTokenError),
        }
    },
}

_INTERNAL_ERROR_RESPONSE: Final[DictStrAny] = {
    "description": "Внутренняя ошибка сервера",
    "model": ErrorResponse,
    "content": {
        "application/json": {
            "example": error_response_example(InternalError),
        }
    },
}

GET_USERS_CONFIG_RESPONSES: Final[OpenAPIResponses] = {
    401: _UNAUTHENTICATED_RESPONSE,
    403: {
        "description": "В токене нет права на просмотр конфига",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(PermissionRequiredError),
            }
        },
    },
    500: _INTERNAL_ERROR_RESPONSE,
}

UPDATE_USERS_CONFIG_RESPONSES: Final[OpenAPIResponses] = {
    401: _UNAUTHENTICATED_RESPONSE,
    403: {
        "description": "В токене нет права на правку конфига",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(PermissionRequiredError),
            }
        },
    },
    409: {
        "description": "Правили не последнюю версию конфига — его изменили, пока правили",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(ConfigVersionConflictError),
            }
        },
    },
    500: _INTERNAL_ERROR_RESPONSE,
}
