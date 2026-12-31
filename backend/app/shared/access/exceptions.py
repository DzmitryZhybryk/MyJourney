from app.shared.exceptions import PermissionDeniedError


class PermissionRequiredError(PermissionDeniedError):
    """Нет права, которого требует действие: его нет в access-токене, или его уже отняли, а токен ещё не истёк."""

    code = "permission_required"
    message = "Недостаточно прав"
