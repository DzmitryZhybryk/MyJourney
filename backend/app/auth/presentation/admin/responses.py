from typing import Final

from app.auth.exceptions import (
    AccountDeletedError,
    AccountNotFoundError,
    AccountVersionConflictError,
    OwnRoleChangeForbiddenError,
    ResendCooldownTooLongError,
    RoleTransitionForbiddenError,
    TargetAccountNotFoundError,
)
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

UPDATE_ACCOUNT_ROLE_RESPONSES: Final[OpenAPIResponses] = {
    401: {
        "description": "Невалидный или истёкший access-токен, или учётной записи админа нет",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "examples": {
                    "invalid_access_token": {
                        "summary": "Невалидный или истёкший access-токен",
                        "value": error_response_example(InvalidAccessTokenError),
                    },
                    "auth.account_not_found": {
                        "summary": "Учётной записи админа нет",
                        "value": error_response_example(AccountNotFoundError),
                    },
                },
            }
        },
    },
    403: {
        "description": "Нет права на смену ролей — в токене или уже в текущей роли админа, или админ меняет свою роль",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "examples": {
                    "permission_required": {
                        "summary": "Нет права на смену ролей",
                        "value": error_response_example(PermissionRequiredError),
                    },
                    "auth.own_role_change_forbidden": {
                        "summary": "Своя роль",
                        "value": error_response_example(OwnRoleChangeForbiddenError),
                    },
                },
            }
        },
    },
    404: {
        "description": "Учётной записи нет",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(TargetAccountNotFoundError),
            }
        },
    },
    409: {
        "description": (
            "Учётную запись изменили, пока админ её смотрел (`details`: текущие `role` и `version`), "
            "или из текущей роли в выбранную перейти нельзя"
        ),
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "examples": {
                    "auth.account_version_conflict": {
                        "summary": "Учётную запись уже изменили",
                        "value": error_response_example(AccountVersionConflictError),
                    },
                    "auth.role_transition_forbidden": {
                        "summary": "Переход между ролями запрещён",
                        "value": error_response_example(RoleTransitionForbiddenError),
                    },
                },
            }
        },
    },
    410: {
        "description": "Учётная запись удалена",
        "model": ErrorResponse,
        "content": {
            "application/json": {
                "example": error_response_example(AccountDeletedError),
            }
        },
    },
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
