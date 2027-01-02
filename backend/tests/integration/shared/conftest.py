"""Образ и ``config.json`` Centrifugo — те же, с которыми сервер работает в стеке."""

from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Final

import pytest
import sqlalchemy as sa
from pydantic import SecretStr
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.component import CentrifugoComponent
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import CentrifugoSettings, PostgresSettings, settings

_CENTRIFUGO_PORT: Final[int] = 8000
_EMPTY_DATABASE: Final[str] = "empty_database"
_HTTP_API_KEY: Final[str] = "integration-api-key"


@pytest.fixture(scope="session")
def centrifugo_container(stack_image: Callable[[str], str], ops_dir: Path) -> Iterator[DockerContainer]:
    container = (
        DockerContainer(image=stack_image("centrifugo/centrifugo"))
        .with_volume_mapping(
            host=str(ops_dir / "centrifugo" / "config.json"),
            container="/centrifugo/config.json",
            mode="ro",
        )
        .with_env(key="CENTRIFUGO_CLIENT_TOKEN_ECDSA_PUBLIC_KEY", value=settings.JWT_PUBLIC_KEY)
        .with_env(key="CENTRIFUGO_HTTP_API_KEY", value=_HTTP_API_KEY)
        .with_exposed_ports(_CENTRIFUGO_PORT)
        .waiting_for(HttpWaitStrategy(port=_CENTRIFUGO_PORT, path="/health").for_status_code(200))
    )
    with container:
        yield container


@pytest.fixture
def centrifugo_address(centrifugo_container: DockerContainer) -> str:
    """``хост:порт``, по которому сервер контейнера доступен с хоста."""
    host = centrifugo_container.get_container_host_ip()
    return f"{host}:{centrifugo_container.get_exposed_port(_CENTRIFUGO_PORT)}"


@pytest.fixture
async def browser_channel_transport(centrifugo_address: str) -> AsyncIterator[BrowserChannelTransportPort]:
    """Транспорт из боевого компонента: с адресом контейнера и его ключом API."""
    component = CentrifugoComponent(
        CentrifugoSettings(
            CENTRIFUGO_API_URL=f"http://{centrifugo_address}/api",
            CENTRIFUGO_HTTP_API_KEY=SecretStr(_HTTP_API_KEY),
        ),
    )
    registry = ComponentRegistry()
    await component.startup(registry)
    yield registry.get(BrowserChannelTransportPort)
    await component.shutdown()


@pytest.fixture
def empty_database_settings(
    _postgres_container: PostgresContainer,
    postgres_settings: PostgresSettings,
) -> Iterator[PostgresSettings]:
    """
    ``PostgresSettings`` на пустую базу в том же контейнере, свою на каждый тест.

    На общей базе миграции уже накатаны, а схеме procrastinate там не место: её таблицы не входят в очистку
    между тестами и пережили бы тест, который их создал.
    """
    admin_engine = sa.create_engine(_postgres_container.get_connection_url(), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            connection.execute(sa.text(f"CREATE DATABASE {_EMPTY_DATABASE}"))

        yield postgres_settings.model_copy(update={"POSTGRES_DB": _EMPTY_DATABASE})

        with admin_engine.connect() as connection:
            connection.execute(sa.text(f"DROP DATABASE {_EMPTY_DATABASE} WITH (FORCE)"))
    finally:
        admin_engine.dispose()
