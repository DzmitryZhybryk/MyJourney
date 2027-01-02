from typing import Final

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.shared.outbox.browser_messages.models import BaseOutboxBrowserMessageModel

OUTBOX_BROWSER_MESSAGE_MODELS: Final[tuple[type[BaseOutboxBrowserMessageModel], ...]] = (AuthOutboxBrowserMessage,)
