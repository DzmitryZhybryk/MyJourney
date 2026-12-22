from typing import Literal

from app.shared.infra.centrifugo.signals import Signal


class TokenStaleSignal(Signal):
    """Учётная запись изменилась: claims в access-токене пользователя устарели, вкладке пора перевыпустить токен."""

    type: Literal["auth.token_stale"]
