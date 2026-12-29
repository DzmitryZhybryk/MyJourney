from app.shared.outbox.events.models import BaseOutboxEventModel
from app.users.infra.models.base import UsersBaseDBModel


class UsersOutboxEvent(BaseOutboxEventModel, UsersBaseDBModel):
    """Событие users, ждущее отправки или уже отправленное."""
