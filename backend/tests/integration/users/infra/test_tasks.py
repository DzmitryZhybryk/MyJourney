import datetime as dt

import sqlalchemy as sa
from procrastinate import JobContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.users.infra.models import UsersOutboxEvent
from app.users.infra.repositories import UsersConfigRepository
from app.users.infra.tasks import delete_sent_outbox_events
from tests.builders import (
    THRESHOLD_MARGIN,
    make_outbox_event,
    make_users_config_entity,
    make_users_config_snapshot,
)


async def test_delete_sent_outbox_events_deletes_events_past_stored_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Срок хранения событий берётся из записанного конфига: старое отправленное удалено, неотправленное осталось."""
    snapshot = make_users_config_snapshot()
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=snapshot.outbox_event.retention_days)
    async with session_factory() as writer:
        await UsersConfigRepository(writer).insert_users_config(make_users_config_entity(snapshot=snapshot))
        for event_key, sent_at in (
            ("past-retention", threshold - THRESHOLD_MARGIN),
            ("within-retention", threshold + THRESHOLD_MARGIN),
            ("unsent", None),
        ):
            writer.add(make_outbox_event(model=UsersOutboxEvent, event_key=event_key, sent_at=sent_at))

        await writer.commit()

    await delete_sent_outbox_events(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_keys = set(await reader.scalars(sa.select(UsersOutboxEvent.event_key)))

    assert remaining_keys == {"within-retention", "unsent"}
