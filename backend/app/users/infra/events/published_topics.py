from typing import Final

from app.shared.events import ProfileChangedEvent
from app.shared.infra.kafka import KafkaTopic

USERS_PUBLISHED_TOPICS: Final[tuple[KafkaTopic, ...]] = (KafkaTopic.compacted(ProfileChangedEvent.name),)
