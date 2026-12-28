"""
Что показывает только настоящий сервер: он принимает наш конфиг и ключ API, знает namespace ``signals`` и отдаёт
ошибку HTTP-статусом. Доставку до вкладки проверяет ``test_outbox_browser_message_sender.py``.
"""

from uuid import uuid4

import pytest
from testcontainers.core.container import DockerContainer

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.http.exceptions import ExternalAPIPersistentError


def test_checkconfig_strict_accepts_stack_config(centrifugo_container: DockerContainer) -> None:
    """В конфиге стека нет ключей, которых эта версия Centrifugo не знает: при старте она их молча пропускает."""
    result = centrifugo_container.exec(["centrifugo", "checkconfig", "--strict", "--config", "/centrifugo/config.json"])

    assert result.exit_code == 0, result.output.decode()


async def test_send_to_signals_channel_is_accepted(browser_channel_transport: BrowserChannelTransportPort) -> None:
    """Публикация в личный канал сигналов проходит с ключом API из настроек."""
    await browser_channel_transport.send(channel=f"signals:#{uuid4()}", data={"type": "auth.token_stale"})


async def test_send_to_unknown_namespace_raises_persistent_error(
    browser_channel_transport: BrowserChannelTransportPort,
) -> None:
    """Канал с неизвестным namespace → постоянная ошибка, а не ответ 200 с ошибкой в теле."""
    with pytest.raises(ExternalAPIPersistentError):
        await browser_channel_transport.send(channel="missing:channel", data={"type": "auth.token_stale"})
