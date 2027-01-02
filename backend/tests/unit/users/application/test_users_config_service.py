import pytest
from structlog.testing import capture_logs

from app.shared.versioned_config import ConfigMissingError, ConfigVersionConflictError
from app.users.application.schemas.commands import SeedUsersConfigCommand, UpdateUsersConfigCommand
from app.users.application.services.users_config import UsersConfigService
from app.users.domain.entities import UsersConfigEntity
from app.users.domain.value_objects import UsersConfigSnapshot
from tests.builders import ADMIN_ID, make_users_config_entity, make_users_config_snapshot
from tests.fakes import (
    FakeUserRepository,
    FakeUsersConfigRepository,
    FakeUsersOutboxEventRepository,
    FakeUserUnitOfWork,
)


async def test_get_users_config_returns_latest_version_with_author(
    users_config_service: UsersConfigService,
    fake_users_config_repository: FakeUsersConfigRepository,
) -> None:
    """Админ видит последнюю версию целиком: номер, снапшот, когда и кто её записал."""
    latest = make_users_config_entity(
        version=2, snapshot=make_users_config_snapshot(event_retention_days=30), created_by=ADMIN_ID
    )
    await fake_users_config_repository.insert_users_config(latest)

    result = await users_config_service.get_users_config()

    assert (result.version, result.snapshot, result.created_at, result.created_by) == (
        2,
        latest.snapshot,
        latest.created_at,
        ADMIN_ID,
    )


async def test_get_users_config_no_config_raises_config_missing(
    users_config_service: UsersConfigService,
    fake_users_config_repository: FakeUsersConfigRepository,
) -> None:
    """Админский экран без записанного конфига — сбой развёртывания, а не пустой ответ."""
    fake_users_config_repository.versions.clear()

    with pytest.raises(ConfigMissingError, match="users"):
        await users_config_service.get_users_config()


async def test_seed_users_config_empty_store_writes_version_one_by_deploy(
    users_config_service: UsersConfigService,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_user_uow: FakeUserUnitOfWork,
) -> None:
    """Пустая таблица получает версию 1 без автора, запись фиксируется и попадает в лог."""
    fake_users_config_repository.versions.clear()
    snapshot = make_users_config_snapshot()

    with capture_logs() as logs:
        await users_config_service.seed_users_config(SeedUsersConfigCommand(snapshot))

    stored = fake_users_config_repository.versions[1]
    assert (stored.snapshot, stored.created_by) == (snapshot, None)
    fake_user_uow.commit_mock.assert_awaited_once()
    assert logs == [{"event": "users.config_seeded", "version": 1, "log_level": "info"}]


async def test_seed_users_config_existing_config_left_untouched(
    users_config_service: UsersConfigService,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_user_uow: FakeUserUnitOfWork,
) -> None:
    """Повторный деплой не трогает конфиг, который админ уже правил."""
    edited = make_users_config_snapshot(event_retention_days=30)
    await fake_users_config_repository.insert_users_config(
        make_users_config_entity(version=2, snapshot=edited, created_by=ADMIN_ID)
    )

    with capture_logs() as logs:
        await users_config_service.seed_users_config(SeedUsersConfigCommand(make_users_config_snapshot()))

    assert list(fake_users_config_repository.versions) == [1, 2]
    assert fake_users_config_repository.versions[2].snapshot == edited
    fake_user_uow.commit_mock.assert_not_awaited()
    assert logs == [{"event": "users.config_seed_skipped", "reason": "config_exists", "log_level": "info"}]


async def test_seed_users_config_concurrent_seed_conflict_is_not_an_error(
    fake_user_repository: FakeUserRepository,
    fake_users_outbox_event_repository: FakeUsersOutboxEventRepository,
) -> None:
    """Параллельный запуск успел записать версию 1 между чтением и вставкой — seed тихо уступает."""

    class RacingUsersConfigRepository(FakeUsersConfigRepository):
        async def find_latest_users_config(self) -> UsersConfigEntity | None:
            return None

        async def insert_users_config(self, users_config_entity: UsersConfigEntity) -> None:
            raise ConfigVersionConflictError()

    uow = FakeUserUnitOfWork(
        user_repository=fake_user_repository,
        users_config_repository=RacingUsersConfigRepository(),
        outbox_event_repository=fake_users_outbox_event_repository,
    )

    with capture_logs() as logs:
        await UsersConfigService(uow).seed_users_config(SeedUsersConfigCommand(make_users_config_snapshot()))

    uow.commit_mock.assert_not_awaited()
    assert logs == [{"event": "users.config_seed_skipped", "reason": "concurrent_seed", "log_level": "info"}]


async def test_update_users_config_latest_version_writes_next_version_by_admin(
    users_config_service: UsersConfigService,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_user_uow: FakeUserUnitOfWork,
) -> None:
    """Правка последней версии записывается следующим номером с автором из токена."""
    edited = make_users_config_snapshot(event_retention_days=30)

    await users_config_service.update_users_config(
        user_id=ADMIN_ID, command=UpdateUsersConfigCommand(edited_version=1, snapshot=edited)
    )

    stored = fake_users_config_repository.versions[2]
    assert (stored.snapshot, stored.created_by) == (edited, ADMIN_ID)
    fake_user_uow.commit_mock.assert_awaited_once()


async def test_update_users_config_unchanged_snapshot_writes_no_version(
    users_config_service: UsersConfigService,
    users_config_snapshot: UsersConfigSnapshot,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_user_uow: FakeUserUnitOfWork,
) -> None:
    """Сохранение без изменений не плодит версию и не переписывает автора последней правки."""
    await users_config_service.update_users_config(
        user_id=ADMIN_ID, command=UpdateUsersConfigCommand(edited_version=1, snapshot=users_config_snapshot)
    )

    assert list(fake_users_config_repository.versions) == [1]
    fake_user_uow.commit_mock.assert_not_awaited()


@pytest.mark.parametrize("edited_version", [1, 3], ids=["stale", "future"])
async def test_update_users_config_not_latest_version_raises_conflict(
    users_config_service: UsersConfigService,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_user_uow: FakeUserUnitOfWork,
    edited_version: int,
) -> None:
    """Правка устаревшей или несуществующей версии не затирает текущую."""
    await fake_users_config_repository.insert_users_config(
        make_users_config_entity(
            version=2, snapshot=make_users_config_snapshot(event_retention_days=30), created_by=ADMIN_ID
        )
    )

    with pytest.raises(ConfigVersionConflictError):
        await users_config_service.update_users_config(
            user_id=ADMIN_ID,
            command=UpdateUsersConfigCommand(
                edited_version=edited_version, snapshot=make_users_config_snapshot(event_retention_days=60)
            ),
        )

    assert list(fake_users_config_repository.versions) == [1, 2]
    fake_user_uow.commit_mock.assert_not_awaited()


async def test_update_users_config_no_config_raises_config_missing(
    users_config_service: UsersConfigService,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_user_uow: FakeUserUnitOfWork,
) -> None:
    """Править нечего, пока конфиг не записан развёртыванием."""
    fake_users_config_repository.versions.clear()

    with pytest.raises(ConfigMissingError, match="users"):
        await users_config_service.update_users_config(
            user_id=ADMIN_ID,
            command=UpdateUsersConfigCommand(edited_version=1, snapshot=make_users_config_snapshot()),
        )

    assert fake_users_config_repository.versions == {}
    fake_user_uow.commit_mock.assert_not_awaited()
