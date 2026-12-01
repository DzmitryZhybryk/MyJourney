from typing import Annotated

from pydantic import ConfigDict, StringConstraints
from pydantic.experimental.missing_sentinel import MISSING

from app.shared.schemas.base import CamelModel


class ProfileFields(CamelModel):
    """Профиль пользователя — общий для ответов чтения и правки."""

    model_config = ConfigDict(frozen=True)

    display_name: str
    marketing_emails_consent: bool


class GetCurrentUserResponse(ProfileFields):
    """Профиль текущего пользователя."""


class UpdateCurrentUserResponse(ProfileFields):
    """Профиль после правки."""


class UpdateCurrentUserRequest(CamelModel):
    """
    Поля профиля, которые меняются. Отсутствующее поле не меняется; ``null`` — 422.
    """

    display_name: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00-\x1F\x7F-\x9F]*$"),
        ]
        | MISSING
    ) = MISSING
    marketing_emails_consent: bool | MISSING = MISSING
