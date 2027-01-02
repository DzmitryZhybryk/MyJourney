"""Фейк ``BrowserChannelTransportPort``: записывает отправленное для state-ассертов."""

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.types import DictStrAny


class FakeBrowserChannelTransport(BrowserChannelTransportPort):
    """
    Записывает каждую отправку в ``sent`` парой «канал, содержимое».

    Канал из ``error_by_channel`` поднимает свою ошибку вместо записи.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[str, DictStrAny]] = []
        self.error_by_channel: dict[str, Exception] = {}

    async def send(self, *, channel: str, data: DictStrAny) -> None:
        if channel in self.error_by_channel:
            raise self.error_by_channel[channel]

        self.sent.append((channel, data))
