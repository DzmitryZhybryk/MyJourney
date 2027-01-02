from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.outbox.browser_messages.models import BaseOutboxBrowserMessageModel


class AuthOutboxBrowserMessage(BaseOutboxBrowserMessageModel, AuthBaseDBModel):
    """Сообщение auth браузеру, ждущее отправки."""
