from collections.abc import AsyncIterator, Callable

import pytest

from app.shared.infra.centrifugo.centrifugo_client import CentrifugoClient
from app.shared.infra.http.config import HTTPClientConfig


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
