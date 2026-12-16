from typing import ClassVar

from app.shared.exceptions import (
    ConflictError,
    GoneError,
    InvalidInputError,
    InvariantViolationError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    UnauthenticatedError,
)
from app.shared.types import OptionalDict


class TermsNotAcceptedError(InvalidInputError):
    code = "auth.terms_not_accepted"
    message = "Необходимо принять пользовательское соглашение"
    default_details: ClassVar[OptionalDict] = {"field": "terms_accepted"}


class ResendCooldownTooLongError(InvalidInputError):
    code = "auth.resend_cooldown_too_long"
    message = "Пауза между отправками кода должна быть меньше срока жизни кода"


class InvalidCredentialsError(UnauthenticatedError):
    code = "auth.invalid_credentials"
    message = "Неверный логин или пароль"


class InvalidRefreshTokenError(UnauthenticatedError):
    code = "auth.invalid_refresh_token"
    message = "Невалидный или истёкший refresh-токен"


class AccountNotFoundError(UnauthenticatedError):
    """Токен валиден, но учётной записи по его ``sub`` нет: токен никого не идентифицирует."""

    code = "auth.account_not_found"
    message = "Учётная запись не найдена"


class OwnRoleChangeForbiddenError(PermissionDeniedError):
    code = "auth.own_role_change_forbidden"
    message = "Нельзя менять собственную роль"


class TargetAccountNotFoundError(NotFoundError):
    """Учётной записи, которой управляют из админки, нет; сессия управляющего тут ни при чём."""

    code = "auth.target_account_not_found"
    message = "Учётная запись не найдена"


class AccountDeletedError(GoneError):
    code = "auth.account_deleted"
    message = "Учётная запись удалена"


class AccountVersionConflictError(ConflictError):
    """Учётную запись изменили после того, как её прочитали для правки; ``details`` несёт её текущее состояние."""

    code = "auth.account_version_conflict"
    message = "Учётную запись уже изменили — перечитайте её"


class RoleTransitionForbiddenError(ConflictError):
    code = "auth.role_transition_forbidden"
    message = "Из текущей роли нельзя перейти в выбранную"


class EmailAlreadyExistError(ConflictError):
    code = "auth.email_already_registered"
    message = "Пользователь с таким email уже существует"
    default_details: ClassVar[OptionalDict] = {"field": "email"}


class UsernameAlreadyExistError(ConflictError):
    code = "auth.username_already_taken"
    message = "Пользователь с таким username уже существует"
    default_details: ClassVar[OptionalDict] = {"field": "username"}


class EmailAlreadyVerifiedError(ConflictError):
    code = "auth.email_already_verified"
    message = "Email уже подтверждён"


class VerificationCodeInvalidError(InvalidInputError):
    code = "auth.verification_code_invalid"
    message = "Неверный код подтверждения"
    default_details: ClassVar[OptionalDict] = {"field": "code"}


class ChallengeNotFoundError(NotFoundError):
    code = "auth.challenge_not_found"
    message = "Код подтверждения не запрошен или больше недоступен"


class ChallengeExpiredError(GoneError):
    code = "auth.challenge_expired"
    message = "Срок действия кода подтверждения истёк"


class ChallengeAttemptsExceededError(RateLimitedError):
    code = "auth.challenge_attempts_exceeded"
    message = "Превышено количество попыток ввода кода"


class ChallengeResendCooldownError(RateLimitedError):
    code = "auth.challenge_resend_cooldown"
    message = "Слишком частая отправка кода, повторите попытку позже"


class RefreshTokenWithoutSessionError(InvariantViolationError):
    """Refresh-токен найден, а его сессии нет."""

    message = "Refresh-токен без сессии"


class ChallengeExpiryWithoutTimezoneError(InvariantViolationError):
    """Срок кода пришёл в задачу без часового пояса: его не с чем сравнить с текущим моментом в UTC."""

    message = "Срок кода в аргументах задачи без часового пояса"
