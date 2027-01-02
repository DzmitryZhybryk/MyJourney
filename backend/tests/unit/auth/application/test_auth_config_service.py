import pytest
from structlog.testing import capture_logs

from app.auth.application.schemas.commands import SeedAuthConfigCommand, UpdateAuthConfigCommand
from app.auth.application.services.auth_config import AuthConfigService
from app.auth.domain.entities import AuthConfigEntity
from app.auth.domain.value_objects import AuthConfigSnapshot
from app.shared.versioned_config import ConfigMissingError, ConfigVersionConflictError
from tests.builders import ADMIN_ID, make_auth_config_entity, make_auth_config_snapshot
from tests.fakes import (
    FakeAuthConfigRepository,
    FakeAuthOutboxBrowserMessageRepository,
    FakeAuthOutboxEventRepository,
    FakeAuthSessionRepository,
    FakeAuthUnitOfWork,
    FakeChallengeRepository,
    FakeRefreshTokenRepository,
    FakeUserCredentialsRepository,
)


async def test_get_auth_config_returns_latest_version_with_author(
    auth_config_service: AuthConfigService,
    fake_auth_config_repository: FakeAuthConfigRepository,
) -> None:
    """Админ видит последнюю версию: номер, снапшот и кто её записал."""
    snapshot = make_auth_config_snapshot(max_attempts=7)
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(version=2, snapshot=snapshot, created_by=ADMIN_ID)
    )

    result = await auth_config_service.get_auth_config()

    assert (result.version, result.snapshot, result.created_by) == (2, snapshot, ADMIN_ID)


async def test_get_auth_config_no_config_raises_config_missing(
    auth_config_service: AuthConfigService,
    fake_auth_config_repository: FakeAuthConfigRepository,
) -> None:
    """Админский экран без записанного конфига — сбой развёртывания, а не пустой ответ."""
    fake_auth_config_repository.versions.clear()

    with pytest.raises(ConfigMissingError):
        await auth_config_service.get_auth_config()


async def test_seed_auth_config_empty_store_writes_version_one_by_deploy(
    auth_config_service: AuthConfigService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Пустая таблица получает версию 1 без автора, запись фиксируется и попадает в лог."""
    fake_auth_config_repository.versions.clear()
    snapshot = make_auth_config_snapshot()

    with capture_logs() as logs:
        await auth_config_service.seed_auth_config(SeedAuthConfigCommand(snapshot))

    stored = fake_auth_config_repository.versions[1]
    assert (stored.snapshot, stored.created_by) == (snapshot, None)
    fake_auth_uow.commit_mock.assert_awaited_once()
    assert logs == [{"event": "auth.config_seeded", "version": 1, "log_level": "info"}]


async def test_seed_auth_config_existing_config_left_untouched(
    auth_config_service: AuthConfigService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Повторный деплой не трогает конфиг, который админ уже правил."""
    edited = make_auth_config_snapshot(max_attempts=7)
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(version=2, snapshot=edited, created_by=ADMIN_ID)
    )

    with capture_logs() as logs:
        await auth_config_service.seed_auth_config(SeedAuthConfigCommand(make_auth_config_snapshot()))

    assert list(fake_auth_config_repository.versions) == [1, 2]
    assert fake_auth_config_repository.versions[2].snapshot == edited
    fake_auth_uow.commit_mock.assert_not_awaited()
    assert logs == [{"event": "auth.config_seed_skipped", "reason": "config_exists", "log_level": "info"}]


async def test_seed_auth_config_concurrent_seed_conflict_is_not_an_error(
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_auth_outbox_event_repository: FakeAuthOutboxEventRepository,
    fake_auth_outbox_browser_message_repository: FakeAuthOutboxBrowserMessageRepository,
) -> None:
    """Параллельный запуск успел записать версию 1 между чтением и вставкой — seed тихо уступает."""

    class RacingAuthConfigRepository(FakeAuthConfigRepository):
        async def find_latest_auth_config(self) -> AuthConfigEntity | None:
            return None

        async def insert_auth_config(self, auth_config_entity: AuthConfigEntity) -> None:
            raise ConfigVersionConflictError()

    uow = FakeAuthUnitOfWork(
        user_credentials_repository=fake_user_credentials_repository,
        auth_session_repository=fake_auth_session_repository,
        refresh_token_repository=fake_refresh_token_repository,
        challenge_repository=fake_challenge_repository,
        auth_config_repository=RacingAuthConfigRepository(),
        outbox_event_repository=fake_auth_outbox_event_repository,
        outbox_browser_message_repository=fake_auth_outbox_browser_message_repository,
    )

    with capture_logs() as logs:
        await AuthConfigService(uow).seed_auth_config(SeedAuthConfigCommand(make_auth_config_snapshot()))

    uow.commit_mock.assert_not_awaited()
    assert logs == [{"event": "auth.config_seed_skipped", "reason": "concurrent_seed", "log_level": "info"}]


async def test_update_auth_config_latest_version_writes_next_version_by_admin(
    auth_config_service: AuthConfigService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Правка последней версии записывается следующим номером с автором из токена."""
    edited = make_auth_config_snapshot(resend_cooldown_seconds=120)

    await auth_config_service.update_auth_config(
        user_id=ADMIN_ID, command=UpdateAuthConfigCommand(edited_version=1, snapshot=edited)
    )

    stored = fake_auth_config_repository.versions[2]
    assert (stored.snapshot, stored.created_by) == (edited, ADMIN_ID)
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_update_auth_config_unchanged_snapshot_writes_no_version(
    auth_config_service: AuthConfigService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Сохранение без изменений не плодит версию и не переписывает автора последней правки."""
    await auth_config_service.update_auth_config(
        user_id=ADMIN_ID, command=UpdateAuthConfigCommand(edited_version=1, snapshot=auth_config_snapshot)
    )

    assert list(fake_auth_config_repository.versions) == [1]
    fake_auth_uow.commit_mock.assert_not_awaited()


@pytest.mark.parametrize("edited_version", [1, 3], ids=["stale", "future"])
async def test_update_auth_config_not_latest_version_raises_conflict(
    auth_config_service: AuthConfigService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    edited_version: int,
) -> None:
    """Правка устаревшей или несуществующей версии не затирает текущую."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(version=2, snapshot=make_auth_config_snapshot(max_attempts=7), created_by=ADMIN_ID)
    )

    with pytest.raises(ConfigVersionConflictError):
        await auth_config_service.update_auth_config(
            user_id=ADMIN_ID,
            command=UpdateAuthConfigCommand(
                edited_version=edited_version, snapshot=make_auth_config_snapshot(max_attempts=8)
            ),
        )

    assert list(fake_auth_config_repository.versions) == [1, 2]
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_update_auth_config_no_config_raises_config_missing(
    auth_config_service: AuthConfigService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Править нечего, пока конфиг не записан развёртыванием."""
    fake_auth_config_repository.versions.clear()

    with pytest.raises(ConfigMissingError):
        await auth_config_service.update_auth_config(
            user_id=ADMIN_ID,
            command=UpdateAuthConfigCommand(edited_version=1, snapshot=make_auth_config_snapshot()),
        )

    assert fake_auth_config_repository.versions == {}
    fake_auth_uow.commit_mock.assert_not_awaited()
