from collections.abc import AsyncIterator, Callable

import pytest
from procrastinate import JobContext

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.centrifugo_client import CentrifugoClient
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.http.config import HTTPClientConfig
from tests.builders import make_job_context
from tests.fakes import FakeBrowserChannelTransport


@pytest.fixture
async def make_centrifugo_client() -> AsyncIterator[Callable[[str], CentrifugoClient]]:
    """Фабрика ``CentrifugoClient``; звать после ``install_mock_transport``, каждый клиент закрывается в teardown."""
    clients: list[CentrifugoClient] = []

    def _make(base_url: str) -> CentrifugoClient:
        client = CentrifugoClient(config=HTTPClientConfig(base_url=base_url))
        clients.append(client)
        return client

    yield _make

    for client in clients:
        await client.aclose()


@pytest.fixture
def fake_browser_channel_transport() -> FakeBrowserChannelTransport:
    return FakeBrowserChannelTransport()


@pytest.fixture
def job_context(fake_browser_channel_transport: FakeBrowserChannelTransport) -> JobContext:
    registry = ComponentRegistry()
    registry.set(key=BrowserChannelTransportPort, value=fake_browser_channel_transport)
    return make_job_context(registry=registry)
