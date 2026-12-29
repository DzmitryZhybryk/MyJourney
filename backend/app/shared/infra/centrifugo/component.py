"""
CentrifugoComponent — lifecycle обёртка над CentrifugoClient.

Создаёт клиент из настроек, регистрирует в registry под ключом BrowserChannelTransportPort (отправитель зависит
только от Protocol). На shutdown закрывает httpx-пул.
"""

from app.shared.infra.centrifugo.centrifugo_client import CentrifugoClient
from app.shared.infra.centrifugo.ports import BrowserChannelTransportPort
from app.shared.infra.di.base import BaseComponent
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.http.config import HTTPClientConfig
from app.shared.settings import CentrifugoSettings


class CentrifugoComponent(BaseComponent):
    def __init__(self, settings: CentrifugoSettings) -> None:
        self._client = CentrifugoClient(
            config=HTTPClientConfig(
                base_url=settings.CENTRIFUGO_API_URL,
                timeout=settings.CENTRIFUGO_TIMEOUT_SECONDS,
                headers={"X-API-Key": settings.CENTRIFUGO_HTTP_API_KEY.get_secret_value()},
            ),
        )

    async def startup(self, registry: ComponentRegistry) -> None:
        registry.set(key=BrowserChannelTransportPort, value=self._client)

    async def shutdown(self) -> None:
        await self._client.aclose()
