from enum import StrEnum
from typing import Literal

from app.shared.infra.centrifugo import Signal


class AuthSignalTypeEnum(StrEnum):
    """Типы сигналов auth открытым вкладкам пользователя; значение — ``auth.<имя>``."""

    TOKEN_STALE = "auth.token_stale"  # noqa: S105


class TokenStaleSignal(Signal):
    """Учётная запись изменилась: claims в access-токене пользователя устарели, вкладке пора перевыпустить токен."""

    type: Literal[AuthSignalTypeEnum.TOKEN_STALE]
