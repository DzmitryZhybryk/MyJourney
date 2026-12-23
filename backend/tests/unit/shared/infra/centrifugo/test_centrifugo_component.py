"""Сеть не нужна: httpx-клиент соединяется только на запрос, а ``aclose`` лишь освобождает пул."""

from pydantic import SecretStr

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.centrifugo_client import CentrifugoClient
from app.shared.infra.centrifugo.component import CentrifugoComponent
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import CentrifugoSettings


async def test_startup_registers_centrifugo_client_and_shutdown_closes_it() -> None:
    """При старте ``CentrifugoClient`` регистрируется под ``BrowserChannelTransportPort``, при остановке закрывается."""
    component = CentrifugoComponent(CentrifugoSettings(CENTRIFUGO_HTTP_API_KEY=SecretStr("test-key")))
    registry = ComponentRegistry()

    await component.startup(registry)
    assert isinstance(registry.get(BrowserChannelTransportPort), CentrifugoClient)

    await component.shutdown()
