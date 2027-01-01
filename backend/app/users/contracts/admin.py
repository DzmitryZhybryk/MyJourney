import datetime as dt
from typing import Annotated
from uuid import UUID

from pydantic import ConfigDict, Field

from app.shared.schemas.base import CamelModel
from app.shared.schemas.types import RetentionDays


class UsersOutboxEventRules(CamelModel):
    """Изменяемые правила событий users для других модулей: хранение строки уже отправленного."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    retention_days: RetentionDays


class UsersConfigSnapshot(CamelModel):
    """
    Весь изменяемый конфиг домена users: события для других модулей.

    Запрос админа, поэтому с пределами значений; ответ без них — ``SavedUsersConfig``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    outbox_event: UsersOutboxEventRules


class AdminUpdateUsersConfigRequest(CamelModel):
    """Новый конфиг целиком и версия, с которой его правили: правка не последней версии — 409."""

    model_config = ConfigDict(extra="forbid")

    edited_version: Annotated[int, Field(ge=1)]
    snapshot: UsersConfigSnapshot


class SavedUsersOutboxEventRules(CamelModel):
    """Сохранённые правила событий users для других модулей: только форма, без пределов формы правки."""

    model_config = ConfigDict(frozen=True)

    retention_days: int


class SavedUsersConfig(CamelModel):
    """
    Сохранённый конфиг домена users как он лежит в хранилище: ответ админу, без пределов значений.

    Отделён от ``UsersConfigSnapshot`` намеренно. Пределы правки со временем сужаются, а в базе остаются значения,
    сохранённые при прежних: с пределами здесь чтение ответило бы на них 500, и экран, где их можно исправить, не
    открылся бы. Поля и типы у обеих схем одни и те же: новое поле добавляется в обе.
    """

    model_config = ConfigDict(frozen=True)

    outbox_event: SavedUsersOutboxEventRules


class AdminGetUsersConfigResponse(CamelModel):
    """Последняя версия конфига: значения, номер версии, когда и кем записана (`createdBy` пуст у записи деплоя)."""

    model_config = ConfigDict(frozen=True)

    version: int
    snapshot: SavedUsersConfig
    created_at: dt.datetime
    created_by: UUID | None
