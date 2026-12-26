"""Фейк ``BrowserChannelTransportPort``: записывает отправленное для state-ассертов."""

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.types import DictStrAny


class FakeBrowserChannelTransport(BrowserChannelTransportPort):
    """
    Записывает каждую отправку в ``sent`` парой «канал, содержимое».

    Тест может выставить ``error`` — тогда ``send`` поднимает его вместо записи.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[str, DictStrAny]] = []
        self.error: Exception | None = None

    async def send(self, *, channel: str, data: DictStrAny) -> None:
        if self.error is not None:
            raise self.error

        self.sent.append((channel, data))
