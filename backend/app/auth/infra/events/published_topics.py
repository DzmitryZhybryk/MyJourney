from typing import Final

from app.shared.events import AccountChangedEvent
from app.shared.infra.kafka import KafkaTopic

AUTH_PUBLISHED_TOPICS: Final[tuple[KafkaTopic, ...]] = (KafkaTopic.compacted(AccountChangedEvent.name),)
