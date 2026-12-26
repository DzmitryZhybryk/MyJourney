import datetime as dt

from structlog.testing import capture_logs

from app.users.application.services.cleanup import CleanupService
from tests.builders import THRESHOLD_MARGIN
from tests.fakes import FakeUsersOutboxRepository, FakeUserUnitOfWork


async def test_delete_sent_events_deletes_events_sent_before_retention(
    cleanup_service: CleanupService,
    fake_user_uow: FakeUserUnitOfWork,
    fake_users_outbox_repository: FakeUsersOutboxRepository,
) -> None:
    """Удаляется событие, отправленное больше недели назад; отправленное позже остаётся, коммит, число в логе."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=7)
    sent_within_retention = threshold + THRESHOLD_MARGIN
    fake_users_outbox_repository.sent_moments = [threshold - THRESHOLD_MARGIN, sent_within_retention]

    with capture_logs() as logs:
        await cleanup_service.delete_sent_events()

    assert fake_users_outbox_repository.sent_moments == [sent_within_retention]
    fake_user_uow.commit_mock.assert_awaited_once()
    assert logs == [{"event": "users.sent_events.deleted", "count": 1, "log_level": "info"}]
