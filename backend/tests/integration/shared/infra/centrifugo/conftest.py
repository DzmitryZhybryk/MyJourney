"""
Integration-харнес Centrifugo: образ и ``config.json`` — те же, с которыми сервер работает в стеке.

Образ читается из compose, а не дублируется: иначе после обновления стека тесты проверяли бы старую версию.
"""

import re
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Final

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.component import CentrifugoComponent
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import CentrifugoSettings
from tests.builders import make_pem_key_pair

# tests/integration/shared/infra/centrifugo/<этот файл> → корень репозитория
_OPS_DIR: Final[Path] = Path(__file__).resolve().parents[6] / "ops"
_CENTRIFUGO_PORT: Final[int] = 8000
_HTTP_API_KEY: Final[str] = "integration-api-key"


def _stack_image() -> str:
    compose = (_OPS_DIR / "docker-compose.base.yaml").read_text(encoding="utf-8")
    match = re.search(r"^\s+image: (centrifugo/centrifugo:\S+)$", compose, flags=re.MULTILINE)
    assert match is not None, "образ Centrifugo не найден в docker-compose.base.yaml"
    return match.group(1)


@pytest.fixture(scope="session")
def centrifugo_container() -> Iterator[DockerContainer]:
    _, public_key_pem = make_pem_key_pair(ec.generate_private_key(ec.SECP256R1()))
    container = (
        DockerContainer(image=_stack_image())
        .with_volume_mapping(
            host=str(_OPS_DIR / "centrifugo" / "config.json"),
            container="/centrifugo/config.json",
            mode="ro",
        )
        .with_env(key="CENTRIFUGO_CLIENT_TOKEN_ECDSA_PUBLIC_KEY", value=public_key_pem)
        .with_env(key="CENTRIFUGO_HTTP_API_KEY", value=_HTTP_API_KEY)
        .with_exposed_ports(_CENTRIFUGO_PORT)
        .waiting_for(HttpWaitStrategy(port=_CENTRIFUGO_PORT, path="/health").for_status_code(200))
    )
    with container:
        yield container


@pytest.fixture
async def browser_channel_transport(
    centrifugo_container: DockerContainer,
) -> AsyncIterator[BrowserChannelTransportPort]:
    """Транспорт из боевого компонента: с адресом контейнера и его ключом API."""
    host = centrifugo_container.get_container_host_ip()
    port = centrifugo_container.get_exposed_port(_CENTRIFUGO_PORT)
    component = CentrifugoComponent(
        CentrifugoSettings(
            CENTRIFUGO_API_URL=f"http://{host}:{port}/api",
            CENTRIFUGO_HTTP_API_KEY=SecretStr(_HTTP_API_KEY),
        ),
    )
    registry = ComponentRegistry()
    await component.startup(registry)
    yield registry.get(BrowserChannelTransportPort)
    await component.shutdown()
