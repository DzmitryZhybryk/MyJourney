"""
Маппинг категорий ошибок приложения в HTTP-статус.

Это HTTP-транспортный адаптер: единственное место, где `ErrorCategoryEnum`
превращается в HTTP-код. Для другого транспорта (gRPC и т.п.) заводится отдельный
аналогичный маппинг.
"""

from typing import Final

from app.shared.exceptions import AppError, ErrorCategoryEnum

# Категория не найдена в маппинге / исключение вне AppError — отдаём 500.
_DEFAULT_HTTP_STATUS: Final[int] = 500

_CATEGORY_HTTP_STATUS: Final[dict[ErrorCategoryEnum, int]] = {
    ErrorCategoryEnum.INVALID_INPUT: 400,
    ErrorCategoryEnum.UNAUTHENTICATED: 401,
    ErrorCategoryEnum.PERMISSION_DENIED: 403,
    ErrorCategoryEnum.NOT_FOUND: 404,
    ErrorCategoryEnum.CONFLICT: 409,
    ErrorCategoryEnum.GONE: 410,
    ErrorCategoryEnum.RATE_LIMITED: 429,
    ErrorCategoryEnum.TEMPORARY: 503,
    ErrorCategoryEnum.INTERNAL: 500,
}


def resolve_http_status(exc: Exception) -> int:
    """
    Возвращает HTTP-статус для исключения по его категории.

    Scenarios:
        - любой запрос, завершившийся ошибкой приложения

    Args:
        exc: Исключение. Исключения вне AppError трактуются как внутренняя ошибка.

    Returns:
        HTTP статус-код (по умолчанию 500).
    """
    if isinstance(exc, AppError):
        return _CATEGORY_HTTP_STATUS.get(exc.category, _DEFAULT_HTTP_STATUS)

    return _DEFAULT_HTTP_STATUS
