from typing import Any, Final

from app.backoffice.infra.events.handlers import apply_account_changed, apply_profile_changed
from app.shared.events import AccountChangedEvent, ProfileChangedEvent
from app.shared.infra.kafka import KafkaSubscription

BACKOFFICE_SUBSCRIPTIONS: Final[tuple[KafkaSubscription[Any], ...]] = (
    KafkaSubscription(
        topic=AccountChangedEvent.name,
        parse=AccountChangedEvent.model_validate_json,
        handle=apply_account_changed,
    ),
    KafkaSubscription(
        topic=ProfileChangedEvent.name,
        parse=ProfileChangedEvent.model_validate_json,
        handle=apply_profile_changed,
    ),
)
