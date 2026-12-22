from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.browser_channel_publisher import (
    AuthBrowserChannelPublisherPort,
    SessionBoundAuthBrowserChannelPublisherPort,
)
from app.shared.infra.centrifugo import (
    BrowserChannelPublisherPort,
    PersonalSignal,
    SessionBoundBrowserChannelPublisherPort,
    TokenStaleSignal,
)


class SessionBoundAuthBrowserChannelPublisher(SessionBoundAuthBrowserChannelPublisherPort):
    """Реализация ``SessionBoundAuthBrowserChannelPublisherPort``: переводит сообщения auth в публикации каналов."""

    def __init__(self, browser_channel_publisher: SessionBoundBrowserChannelPublisherPort) -> None:
        self._browser_channel_publisher = browser_channel_publisher

    async def publish_token_stale(self, user_id: UUID) -> None:
        await self._browser_channel_publisher.publish(
            PersonalSignal(user_id=user_id, signal=TokenStaleSignal(type="auth.token_stale")),
        )


class AuthBrowserChannelPublisher(AuthBrowserChannelPublisherPort):
    """Реализация ``AuthBrowserChannelPublisherPort`` поверх общего издателя в каналы браузеров."""

    def __init__(self, browser_channel_publisher: BrowserChannelPublisherPort) -> None:
        self._browser_channel_publisher = browser_channel_publisher

    def bind_to(self, session: AsyncSession) -> SessionBoundAuthBrowserChannelPublisherPort:
        return SessionBoundAuthBrowserChannelPublisher(self._browser_channel_publisher.bind_to(session))
