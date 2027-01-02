import datetime as dt
from typing import Annotated, Self
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.auth.exceptions import ResendCooldownTooLongError
from app.shared.schemas.base import CamelModel
from app.shared.schemas.types import RetentionDays


class AdminGetAccountsByIdsRequest(CamelModel):
    """Id учётных записей (query-параметры): ``ids`` повторяется по разу на id, повторы схлопываются."""

    ids: Annotated[frozenset[UUID], Field(min_length=1, max_length=100)]


class AccountItem(CamelModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    email: str
    is_deleted: bool


class AdminGetAccountsByIdsResponse(CamelModel):
    """Найденные учётные записи; id без записи в ответе нет."""

    model_config = ConfigDict(frozen=True)

    accounts: frozenset[AccountItem]


class AdminGetAccountOptionsResponse(CamelModel):
    """
    Все роли и тарифы учётной записи в порядке объявления: варианты фильтра и ключи подписей.

    ``roleTransitions`` — для каждой роли роли, в которые из неё можно перейти, в порядке объявления.
    """

    model_config = ConfigDict(frozen=True)

    roles: tuple[UserRoleEnum, ...]
    plans: tuple[UserPlanEnum, ...]
    role_transitions: dict[UserRoleEnum, tuple[UserRoleEnum, ...]]


class AdminUpdateAccountRoleRequest(CamelModel):
    """Новая роль и версия учётной записи, с которой её видел админ: правка не последней версии — 409."""

    model_config = ConfigDict(extra="forbid")

    role: UserRoleEnum
    expected_version: Annotated[int, Field(ge=1)]


class AdminUpdateAccountRoleResponse(CamelModel):
    """Роль и версия учётной записи после правки."""

    model_config = ConfigDict(frozen=True)

    role: UserRoleEnum
    version: int


class EmailVerificationRules(CamelModel):
    """Изменяемые правила кода подтверждения email: срок жизни, попытки, пауза между отправками, хранение истёкшего."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ttl_minutes: Annotated[int, Field(ge=5, le=60)]
    max_attempts: Annotated[int, Field(ge=3, le=10)]
    resend_cooldown_seconds: Annotated[int, Field(ge=30, le=600)]
    retention_days: RetentionDays

    @model_validator(mode="after")
    def validate_resend_cooldown(self) -> Self:
        """
        Проверяет, что пауза между отправками короче срока жизни кода.

        Иначе код истекает раньше, чем разрешено запросить новый, и пользователь ждёт без кода.
        ``ResendCooldownTooLongError`` — не ``ValueError``: pydantic не заворачивает его в ошибку
        валидации, и клиент получает 400 с кодом правила, а не общий 422.

        Scenarios:
            - администратор сохраняет конфиг auth

        Returns:
            Те же правила

        Raises:
            ResendCooldownTooLongError: Пауза не короче срока жизни кода
        """
        if self.resend_cooldown_seconds >= self.ttl_minutes * 60:
            raise ResendCooldownTooLongError()

        return self


class RefreshTokenRules(CamelModel):
    """Изменяемые правила сессии: срок жизни refresh-токена, хранение строки истёкшего, окно прощения повтора."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ttl_days: Annotated[int, Field(ge=1, le=365)]
    retention_days: RetentionDays
    reuse_window_seconds: Annotated[
        int,
        Field(
            ge=0,
            le=60,
            description=(
                "Сколько секунд после обмена повтор того же refresh-токена из браузера, который его обменял, "
                "не считается кражей. 0 выключает окно: тогда refresh, идущий дольше, чем клиент ждёт ответа, "
                "завершает сессию. Клиент ждёт ответа дважды, на запрос и на его повтор; окно короче двух таких "
                "ожиданий — потерянный ответ снова может привести к повторному входу."
            ),
        ),
    ]


class OutboxEventRules(CamelModel):
    """Изменяемые правила событий для других модулей: хранение строки уже отправленного."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    retention_days: RetentionDays


class AuthConfigSnapshot(CamelModel):
    """
    Весь изменяемый конфиг auth: код подтверждения, сессии и события для других модулей.

    Запрос админа, поэтому с пределами значений; ответ без них — ``SavedAuthConfig``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    email_verification: EmailVerificationRules
    refresh_token: RefreshTokenRules
    outbox_event: OutboxEventRules


class AdminUpdateAuthConfigRequest(CamelModel):
    """Новый конфиг целиком и версия, с которой его правили: правка не последней версии — 409."""

    model_config = ConfigDict(extra="forbid")

    edited_version: Annotated[int, Field(ge=1)]
    snapshot: AuthConfigSnapshot


class SavedEmailVerificationRules(CamelModel):
    """Сохранённые правила кода подтверждения: только форма, без пределов формы правки."""

    model_config = ConfigDict(frozen=True)

    ttl_minutes: int
    max_attempts: int
    resend_cooldown_seconds: int
    retention_days: int


class SavedRefreshTokenRules(CamelModel):
    """Сохранённые правила сессии: только форма, без пределов формы правки."""

    model_config = ConfigDict(frozen=True)

    ttl_days: int
    retention_days: int
    reuse_window_seconds: int


class SavedOutboxEventRules(CamelModel):
    """Сохранённые правила событий для других модулей: только форма, без пределов формы правки."""

    model_config = ConfigDict(frozen=True)

    retention_days: int


class SavedAuthConfig(CamelModel):
    """
    Сохранённый конфиг auth как он лежит в хранилище: ответ админу, без пределов значений.

    Отделён от ``AuthConfigSnapshot`` намеренно. Пределы правки со временем сужаются, а в базе остаются значения,
    сохранённые при прежних: с пределами здесь чтение ответило бы на них 500, и экран, где их можно исправить, не
    открылся бы. Поля и типы у обеих схем одни и те же: новое поле добавляется в обе.
    """

    model_config = ConfigDict(frozen=True)

    email_verification: SavedEmailVerificationRules
    refresh_token: SavedRefreshTokenRules
    outbox_event: SavedOutboxEventRules


class AdminGetAuthConfigResponse(CamelModel):
    """Последняя версия конфига: значения, номер версии, когда и кем записана (`createdBy` пуст у записи деплоя)."""

    model_config = ConfigDict(frozen=True)

    version: int
    snapshot: SavedAuthConfig
    created_at: dt.datetime
    created_by: UUID | None
