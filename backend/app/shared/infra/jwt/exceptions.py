from app.shared.exceptions import PermissionDeniedError, UnauthenticatedError


class PermissionRequiredError(PermissionDeniedError):
    """Нет права, которого требует действие: его нет в access-токене, или его уже отняли, а токен ещё не истёк."""

    code = "permission_required"
    message = "Недостаточно прав"


class InvalidAccessTokenError(UnauthenticatedError):
    """
    Bearer access-токен отсутствует или не прошёл валидацию.

    Код сохраняет исторический префикс ``auth.`` — это стабильный внешний контракт
    (фронт маппит его в текст, api-тесты пиннят), и менять его вместе с переездом
    класса из домена auth в shared нельзя.
    """

    code = "auth.invalid_access_token"
    message = "Невалидный или истёкший access-токен"


class JWTDecodeError(Exception):
    """Access-токен не прошёл проверку — подпись/exp/издатель/аудитория/формат."""
