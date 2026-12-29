"""Integration-харнес Centrifugo: образ и ``config.json`` — те же, с которыми сервер работает в стеке."""

import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Iterator
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Final
from uuid import UUID

import pytest
import websockets
from pydantic import SecretStr
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.component import CentrifugoComponent
from app.shared.infra.centrifugo.outbox_browser_message_sender import OutboxBrowserMessageSender
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import CentrifugoSettings, settings
from app.shared.types import DictStrAny

_CENTRIFUGO_PORT: Final[int] = 8000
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
def open_browser_tab(
    centrifugo_address: str,
    mint_access_token: Callable[..., str],
) -> Callable[[UUID], AbstractAsyncContextManager[Callable[[], Awaitable[DictStrAny]]]]:
    """
    ``async with open_browser_tab(user_id) as receive_message`` — вкладка, подписанная на сигналы пользователя.

    ``await receive_message()`` — содержимое следующего сообщения; нет его за пять секунд — ``TimeoutError``.
    """

    @contextlib.asynccontextmanager
    async def _open(user_id: UUID) -> AsyncGenerator[Callable[[], Awaitable[DictStrAny]]]:
        async with websockets.connect(f"ws://{centrifugo_address}/connection/websocket", ping_interval=None) as socket:
            for command in (
                {"id": 1, "connect": {"token": mint_access_token(user_id=user_id)}},
                {"id": 2, "subscribe": {"channel": f"signals:#{user_id}"}},
            ):
                await socket.send(json.dumps(command))
                reply = json.loads(await socket.recv())
                assert "error" not in reply, reply

            async def _receive_message() -> DictStrAny:
                async with asyncio.timeout(5):
                    return json.loads(await socket.recv())["push"]["pub"]["data"]

            yield _receive_message

    return _open


@pytest.fixture
def send_until_pause(
    component_registry: ComponentRegistry,
    run_until_pause: Callable[..., Awaitable[list[float]]],
) -> Callable[..., Awaitable[list[float]]]:
    """
    ``await send_until_pause(transport)`` — отправитель сообщений домена auth работает до паузы (``run_until_pause``).

    ``sender_kwargs`` уходят в конструктор отправителя.
    """

    async def _send(
        transport: BrowserChannelTransportPort,
        *,
        pause_count: int = 1,
        **sender_kwargs: float,
    ) -> list[float]:
        outbox_browser_message_sender = OutboxBrowserMessageSender(
            session_maker=component_registry.get(SessionMaker),
            transport=transport,
            outbox_model=AuthOutboxBrowserMessage,
            **sender_kwargs,
        )
        return await run_until_pause(run=outbox_browser_message_sender.run, pause_count=pause_count)

    return _send
