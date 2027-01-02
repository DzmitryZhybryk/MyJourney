import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from uuid import UUID

import pytest
import websockets

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.shared.heartbeat import Heartbeat
from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.outbox.browser_messages.sender import OutboxBrowserMessageSender
from app.shared.types import DictStrAny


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
    heartbeat: Heartbeat,
    run_until_pause: Callable[..., Awaitable[None]],
) -> Callable[[BrowserChannelTransportPort], Awaitable[None]]:
    """``await send_until_pause(transport)`` — отправитель сообщений auth работает до паузы (``run_until_pause``)."""

    async def _send(transport: BrowserChannelTransportPort) -> None:
        outbox_browser_message_sender = OutboxBrowserMessageSender(
            session_maker=component_registry.get(SessionMaker),
            transport=transport,
            outbox_model=AuthOutboxBrowserMessage,
            heartbeat=heartbeat,
        )
        await run_until_pause(outbox_browser_message_sender.run)

    return _send
