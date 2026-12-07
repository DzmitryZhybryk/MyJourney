from typing import Final

from app.auth.exceptions import ResendCooldownTooLongError
from app.shared.exceptions import InternalError
from app.shared.exceptions.examples import error_response_example
from app.shared.exceptions.schemas import ErrorResponse
from app.shared.infra.jwt import InvalidAccessTokenError, PermissionRequiredError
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

_ACCOUNTS_PERMISSION_REQUIRED_RESPONSE: Final[DictStrAny] = {
    "description": "В токене нет права на просмотр учётных записей",
    "model": ErrorResponse,
    "content": {
        "application/json": {
            "example": error_response_example(PermissionRequiredError),
        }
    },
}

_CONFIG_READ_PERMISSION_REQUIRED_RESPONSE: Final[DictStrAny] = {
    "description": "В токене нет права на просмотр конфига",
    "model": ErrorResponse,
    "content": {
        "application/json": {
            "example": error_response_example(PermissionRequiredError),
        }
    },
}

_CONFIG_EDIT_PERMISSION_REQUIRED_RESPONSE: Final[DictStrAny] = {
    "description": "В токене нет права на правку конфига",
    "model": ErrorResponse,
    "content": {
        "application/json": {
            "example": error_response_example(PermissionRequiredError),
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

GET_ACCOUNT_OPTIONS_RESPONSES: Final[OpenAPIResponses] = {
    401: _UNAUTHENTICATED_RESPONSE,
    403: _ACCOUNTS_PERMISSION_REQUIRED_RESPONSE,
    500: _INTERNAL_ERROR_RESPONSE,
}

GET_ACCOUNTS_BY_IDS_RESPONSES: Final[OpenAPIResponses] = {
    401: _UNAUTHENTICATED_RESPONSE,
    403: _ACCOUNTS_PERMISSION_REQUIRED_RESPONSE,
    500: _INTERNAL_ERROR_RESPONSE,
}

GET_AUTH_CONFIG_RESPONSES: Final[OpenAPIResponses] = {
    401: _UNAUTHENTICATED_RESPONSE,
    403: _CONFIG_READ_PERMISSION_REQUIRED_RESPONSE,
    500: _INTERNAL_ERROR_RESPONSE,
}

UPDATE_AUTH_CONFIG_RESPONSES: Final[OpenAPIResponses] = {
    400: {
        "description": "Пауза между отправками кода не короче срока жизни кода",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(ResendCooldownTooLongError),
            }
        },
    },
    401: _UNAUTHENTICATED_RESPONSE,
    403: _CONFIG_EDIT_PERMISSION_REQUIRED_RESPONSE,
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
