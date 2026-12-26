import datetime as dt

import sqlalchemy as sa
from procrastinate import JobContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.users.infra.models import UsersOutboxEvent
from app.users.infra.tasks import delete_sent_events
from tests.builders import THRESHOLD_MARGIN, make_outbox_event


async def test_delete_sent_events_deletes_only_events_sent_before_retention(
    job_context: JobContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Удалено отправленное больше недели назад; недавно отправленное и неотправленное остались."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=7)
    async with session_factory() as writer:
        for event_key, sent_at in (
            ("past-retention", threshold - THRESHOLD_MARGIN),
            ("within-retention", threshold + THRESHOLD_MARGIN),
            ("unsent", None),
        ):
            writer.add(make_outbox_event(model=UsersOutboxEvent, event_key=event_key, sent_at=sent_at))

        await writer.commit()

    await delete_sent_events(job_context, timestamp=0)

    async with session_factory() as reader:
        remaining_keys = set(await reader.scalars(sa.select(UsersOutboxEvent.event_key)))

    assert remaining_keys == {"within-retention", "unsent"}
