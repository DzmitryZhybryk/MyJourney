from typing import Any, Final

from app.backoffice.contracts.consumed_events import ConsumedAccountChangedEvent, ConsumedProfileChangedEvent
from app.backoffice.infra.events.handlers import apply_account_changed, apply_profile_changed
from app.shared.infra.kafka import KafkaSubscription

BACKOFFICE_SUBSCRIPTIONS: Final[tuple[KafkaSubscription[Any], ...]] = (
    KafkaSubscription(
        topic=ConsumedAccountChangedEvent.name,
        parse=ConsumedAccountChangedEvent.model_validate_json,
        handle=apply_account_changed,
    ),
    KafkaSubscription(
        topic=ConsumedProfileChangedEvent.name,
        parse=ConsumedProfileChangedEvent.model_validate_json,
        handle=apply_profile_changed,
    ),
)
