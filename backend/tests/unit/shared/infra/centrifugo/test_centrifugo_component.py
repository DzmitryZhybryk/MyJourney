import httpx
import pytest
from pydantic import SecretStr

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.centrifugo_client import CentrifugoClient
from app.shared.infra.centrifugo.component import CentrifugoComponent
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import CentrifugoSettings
from tests.builders import InstallTransport


async def test_startup_registers_centrifugo_client_and_shutdown_closes_it(
    install_mock_transport: InstallTransport,
) -> None:
    """При старте ``CentrifugoClient`` ложится под ``BrowserChannelTransportPort``, после остановки не отправляет."""
    install_mock_transport(lambda _: httpx.Response(200, json={"result": {}}))
    component = CentrifugoComponent(CentrifugoSettings(CENTRIFUGO_HTTP_API_KEY=SecretStr("test-key")))
    registry = ComponentRegistry()

    await component.startup(registry)
    client = registry.get(BrowserChannelTransportPort)
    assert isinstance(client, CentrifugoClient)
    await client.send(channel="signals", data={})

    await component.shutdown()

    with pytest.raises(RuntimeError, match="client has been closed"):
        await client.send(channel="signals", data={})
