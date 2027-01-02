import httpx
import pytest
from pydantic import SecretStr

from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.email import EmailTransportPort
from app.shared.infra.email.component import ResendComponent
from app.shared.infra.email.resend_client import ResendClient
from app.shared.infra.email.schemas import EmailMessage
from app.shared.settings import ResendSettings
from tests.builders import InstallTransport


async def test_startup_registers_resend_client_and_shutdown_closes_it(install_mock_transport: InstallTransport) -> None:
    """При старте ``ResendClient`` регистрируется под ``EmailTransportPort``, после остановки не отправляет."""
    install_mock_transport(lambda _: httpx.Response(200, json={}))
    component = ResendComponent(
        ResendSettings(RESEND_API_KEY=SecretStr("test-key"), RESEND_FROM_EMAIL="noreply@app.test"),
    )
    registry = ComponentRegistry()

    await component.startup(registry)
    client = registry.get(EmailTransportPort)
    assert isinstance(client, ResendClient)
    message = EmailMessage(to="neo@example.com", subject="Код", html="<p>1</p>", text="1")
    await client.send(message)

    await component.shutdown()

    with pytest.raises(RuntimeError, match="client has been closed"):
        await client.send(message)
