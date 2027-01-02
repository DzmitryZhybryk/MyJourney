"""
CentrifugoClient — реализация BrowserChannelTransportPort поверх серверного HTTP API Centrifugo.

Использует общий BaseHTTPClient (httpx): ошибки мапятся в ExternalAPI*Error, по которым отправитель решает,
повторять ли отправку.
"""

from app.shared.infra.http.client import BaseHTTPClient
from app.shared.types import DictStrAny


class CentrifugoClient(BaseHTTPClient):
    """
    HTTP-клиент к серверному API Centrifugo.

    Реализует BrowserChannelTransportPort (structural typing — Protocol).
    """

    async def send(self, *, channel: str, data: DictStrAny) -> None:
        """
        Отправляет содержимое в канал.

        Args:
            channel: Имя канала
            data: Содержимое сообщения в JSON

        Raises:
            ExternalAPITemporaryError: временный сбой Centrifugo — повтор позже может пройти
            ExternalAPIPersistentError: постоянный сбой — повтор не поможет
        """
        await self.post(endpoint="/publish", headers=self._get_headers(), json={"channel": channel, "data": data})

    @staticmethod
    def _get_headers() -> dict[str, str]:
        """
        Возвращает заголовки запроса к серверному API Centrifugo.

        По умолчанию Centrifugo отвечает на ошибку статусом 200, а ошибку кладёт в тело — базовый клиент принял бы
        её за успех, и сообщение молча терялось бы. Режим ``transport`` возвращает настоящий HTTP-статус
        (internal → 500, unknown channel → 404, too many requests → 429), и ошибка классифицируется как у любого
        внешнего API.

        Scenarios:
            - отправка сообщений из outbox браузерам

        Returns:
            Заголовки запроса
        """
        return {"X-Centrifugo-Error-Mode": "transport"}
