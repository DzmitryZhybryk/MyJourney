from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.outbox.events.models import BaseOutboxEventModel


class AuthOutboxEvent(BaseOutboxEventModel, AuthBaseDBModel):
    """Событие auth, ждущее отправки или уже отправленное."""
