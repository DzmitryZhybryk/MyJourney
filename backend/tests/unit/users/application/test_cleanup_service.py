import datetime as dt

import pytest
from structlog.testing import capture_logs

from app.shared.versioned_config import ConfigMissingError
from app.users.application.services.cleanup import CleanupService
from app.users.domain.value_objects import UsersConfigSnapshot
from tests.builders import ADMIN_ID, THRESHOLD_MARGIN, make_users_config_entity, make_users_config_snapshot
from tests.fakes import FakeUsersConfigRepository, FakeUsersOutboxEventRepository, FakeUserUnitOfWork


async def test_delete_sent_outbox_events_deletes_events_sent_before_retention(
    cleanup_service: CleanupService,
    users_config_snapshot: UsersConfigSnapshot,
    fake_user_uow: FakeUserUnitOfWork,
    fake_users_outbox_event_repository: FakeUsersOutboxEventRepository,
) -> None:
    """Удаляется событие, отправленное раньше срока хранения; отправленное позже остаётся, коммит, число в логе."""
    threshold = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=users_config_snapshot.outbox_event.retention_days)
    sent_within_retention = threshold + THRESHOLD_MARGIN
    fake_users_outbox_event_repository.sent_moments = [threshold - THRESHOLD_MARGIN, sent_within_retention]

    with capture_logs() as logs:
        await cleanup_service.delete_sent_outbox_events()

    assert fake_users_outbox_event_repository.sent_moments == [sent_within_retention]
    fake_user_uow.commit_mock.assert_awaited_once()
    assert logs == [{"event": "users.outbox_events.deleted", "count": 1, "log_level": "info"}]


async def test_delete_sent_outbox_events_edited_config_uses_latest_retention(
    cleanup_service: CleanupService,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_users_outbox_event_repository: FakeUsersOutboxEventRepository,
) -> None:
    """Админ сократил срок до дня — удаляется событие, которое по прежнему сроку ещё хранилось бы."""
    await fake_users_config_repository.insert_users_config(
        make_users_config_entity(
            version=2, snapshot=make_users_config_snapshot(event_retention_days=1), created_by=ADMIN_ID
        )
    )
    fake_users_outbox_event_repository.sent_moments = [dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=2)]

    await cleanup_service.delete_sent_outbox_events()

    assert fake_users_outbox_event_repository.sent_moments == []


async def test_delete_sent_outbox_events_no_config_raises_config_missing(
    cleanup_service: CleanupService,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_user_uow: FakeUserUnitOfWork,
    fake_users_outbox_event_repository: FakeUsersOutboxEventRepository,
) -> None:
    """Без конфига срок хранения неизвестен — ничего не удаляется."""
    fake_users_config_repository.versions.clear()
    long_sent = dt.datetime(2000, 1, 1, tzinfo=dt.UTC)
    fake_users_outbox_event_repository.sent_moments = [long_sent]

    with pytest.raises(ConfigMissingError, match="users"):
        await cleanup_service.delete_sent_outbox_events()

    assert fake_users_outbox_event_repository.sent_moments == [long_sent]
    fake_user_uow.commit_mock.assert_not_awaited()
