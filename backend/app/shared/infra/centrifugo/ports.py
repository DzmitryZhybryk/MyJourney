from typing import Protocol

from app.shared.types import DictStrAny


class BrowserChannelTransportPort(Protocol):
    """
    Абстракция доставки в каналы, на которые подписаны браузеры.

    Отправляет сразу, вне транзакции use case'а. Реализация регистрируется в ComponentRegistry процесса под ключом
    ``BrowserChannelTransportPort``.
    """

    async def send(self, *, channel: str, data: DictStrAny) -> None:
        """
        Отправляет содержимое в канал.

        Scenarios:
            - отправка сообщений из outbox браузерам

        Args:
            channel: Имя канала
            data: Содержимое сообщения в JSON

        Raises:
            ExternalAPITemporaryError: временный сбой сервера каналов — повтор позже может пройти
            ExternalAPIPersistentError: постоянный сбой — повтор не поможет
        """
        ...
