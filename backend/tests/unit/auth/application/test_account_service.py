import datetime as dt
from typing import Final
from uuid import UUID, uuid4

import pytest

from app.auth.application.schemas.commands import GetAccountsByIdsCommand, UpdateAccountRoleCommand
from app.auth.application.schemas.results import (
    Account,
    GetAccountOptionsResult,
    GetCurrentAccountResult,
    UpdateAccountRoleResult,
)
from app.auth.application.services.account import AccountService
from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.auth.exceptions import (
    AccountDeletedError,
    AccountNotFoundError,
    AccountVersionConflictError,
    OwnRoleChangeForbiddenError,
    TargetAccountNotFoundError,
)
from app.shared.events import AccountChangedEvent
from app.shared.infra.jwt import PermissionRequiredError
from tests.builders import ADMIN_ID, TARGET_ACCOUNT_ID, make_user_credentials
from tests.fakes import FakeAuthUnitOfWork, FakeEventPublisher, FakeTaskBus, FakeUserCredentialsRepository

_PROMOTE: Final[UpdateAccountRoleCommand] = UpdateAccountRoleCommand(role=UserRoleEnum.ADMIN, expected_version=1)


@pytest.mark.parametrize(
    ("email_verified_at", "expected_email_verified", "role"),
    [
        (None, False, UserRoleEnum.USER),
        (dt.datetime(2026, 1, 1, tzinfo=dt.UTC), True, UserRoleEnum.ADMIN),
    ],
)
async def test_get_current_account_returns_account(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    email_verified_at: dt.datetime | None,
    expected_email_verified: bool,
    role: UserRoleEnum,
) -> None:
    """Email, username, статус подтверждения email и роль учётной записи."""
    user_credentials_entity = make_user_credentials(
        email="neo@example.com",
        username="neo",
        email_verified_at=email_verified_at,
        role=role,
    )
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    result = await account_service.get_current_account(user_credentials_entity.user_id)

    assert result == GetCurrentAccountResult(
        email="neo@example.com",
        username="neo",
        email_verified=expected_email_verified,
        role=role,
    )


async def test_get_current_account_unknown_user_raises_account_not_found(
    account_service: AccountService,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Нет учётной записи → ``AccountNotFoundError``, без коммита."""
    with pytest.raises(AccountNotFoundError):
        await account_service.get_current_account(uuid4())

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_get_accounts_by_ids_returns_found_and_deleted_and_skips_unknown(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Живые и удалённые учётные записи — с пометкой удаления; id без записи пропущен."""
    active_entity = make_user_credentials(email="neo@example.com", username="neo")
    deleted_entity = make_user_credentials(
        email="smith@example.com",
        username="smith",
        deleted_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
    )
    other_entity = make_user_credentials(email="trinity@example.com", username="trinity")
    for user_credentials_entity in (active_entity, deleted_entity, other_entity):
        await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    result = await account_service.get_accounts_by_ids(
        GetAccountsByIdsCommand(user_ids=frozenset({active_entity.user_id, deleted_entity.user_id, uuid4()})),
    )

    assert result.accounts == frozenset(
        {
            Account(id=active_entity.user_id, email="neo@example.com", is_deleted=False),
            Account(id=deleted_entity.user_id, email="smith@example.com", is_deleted=True),
        }
    )
    fake_auth_uow.commit_mock.assert_not_awaited()


def test_get_account_options_returns_every_role_and_plan_in_declaration_order(account_service: AccountService) -> None:
    """Все роли и тарифы в порядке объявления enum'ов и для каждой роли — роли, в которые её можно сменить."""
    result = account_service.get_account_options()

    assert result == GetAccountOptionsResult(
        roles=(UserRoleEnum.USER, UserRoleEnum.ADMIN),
        plans=(UserPlanEnum.FREE, UserPlanEnum.PREMIUM),
        role_transitions={
            UserRoleEnum.USER: (UserRoleEnum.ADMIN,),
            UserRoleEnum.ADMIN: (UserRoleEnum.USER,),
        },
    )


async def test_update_account_role_promotes_target_stores_publishes_and_commits(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_event_publisher: FakeEventPublisher,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Роль цели сменена и сохранена с версией +1, событие опубликовано в сессии UoW, коммит один."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )
    target_entity = make_user_credentials(user_id=TARGET_ACCOUNT_ID, email="neo@example.com", username="neo")
    await fake_user_credentials_repository.insert_user_credentials(target_entity)

    result = await account_service.update_account_role(user_id=ADMIN_ID, account_id=TARGET_ACCOUNT_ID, command=_PROMOTE)

    assert result == UpdateAccountRoleResult(role=UserRoleEnum.ADMIN, version=2)
    stored = fake_user_credentials_repository.by_user_id[TARGET_ACCOUNT_ID]
    assert (stored.role, stored.version) == (UserRoleEnum.ADMIN, 2)
    assert fake_event_publisher.bound_session is fake_auth_uow.session
    assert fake_event_publisher.bound.published == [
        AccountChangedEvent(
            user_id=TARGET_ACCOUNT_ID,
            email="neo@example.com",
            username="neo",
            role="admin",
            plan="free",
            email_verified_at=None,
            registered_at=stored.created_at,
            deleted_at=None,
            version=2,
        ),
    ]
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_update_account_role_signals_token_stale_to_target_account(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_task_bus: FakeTaskBus,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Сигнал «токен устарел» уходит тому, чью роль сменили, а не админу, и ставится в сессии UoW."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )
    await fake_user_credentials_repository.insert_user_credentials(make_user_credentials(user_id=TARGET_ACCOUNT_ID))

    await account_service.update_account_role(user_id=ADMIN_ID, account_id=TARGET_ACCOUNT_ID, command=_PROMOTE)

    assert fake_task_bus.bound_session is fake_auth_uow.session
    assert [deferred.kwargs for deferred in fake_task_bus.bound.deferred] == [
        {"channel": f"signals:#{TARGET_ACCOUNT_ID}", "data": {"type": "auth.token_stale"}},
    ]


@pytest.mark.parametrize(
    "target_id",
    [
        pytest.param(UUID(int=1), id="target-id-lower"),
        pytest.param(UUID(int=2**128 - 1), id="target-id-higher"),
    ],
)
async def test_update_account_role_locks_both_rows_in_ascending_id_order(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    target_id: UUID,
) -> None:
    """Строки админа и цели блокируются по возрастанию id, кто бы из них ни был меньше."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )
    await fake_user_credentials_repository.insert_user_credentials(make_user_credentials(user_id=target_id))

    await account_service.update_account_role(user_id=ADMIN_ID, account_id=target_id, command=_PROMOTE)

    assert fake_user_credentials_repository.locked_user_ids == sorted((ADMIN_ID, target_id))


async def test_update_account_role_own_account_raises_own_role_change_forbidden(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Своя учётная запись → ``OwnRoleChangeForbiddenError`` до любой блокировки, без коммита."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )

    with pytest.raises(OwnRoleChangeForbiddenError):
        await account_service.update_account_role(
            user_id=ADMIN_ID,
            account_id=ADMIN_ID,
            command=UpdateAccountRoleCommand(role=UserRoleEnum.USER, expected_version=1),
        )

    assert fake_user_credentials_repository.locked_user_ids == []
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_update_account_role_unknown_actor_raises_account_not_found(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Учётной записи админа нет → ``AccountNotFoundError``, без коммита."""
    await fake_user_credentials_repository.insert_user_credentials(make_user_credentials(user_id=TARGET_ACCOUNT_ID))

    with pytest.raises(AccountNotFoundError):
        await account_service.update_account_role(user_id=ADMIN_ID, account_id=TARGET_ACCOUNT_ID, command=_PROMOTE)

    fake_auth_uow.commit_mock.assert_not_awaited()


@pytest.mark.parametrize(
    ("actor_role", "actor_deleted_at"),
    [
        pytest.param(UserRoleEnum.USER, None, id="demoted"),
        pytest.param(UserRoleEnum.ADMIN, dt.datetime(2026, 1, 1, tzinfo=dt.UTC), id="deleted"),
    ],
)
async def test_update_account_role_actor_without_current_right_raises_permission_required(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    actor_role: UserRoleEnum,
    actor_deleted_at: dt.datetime | None,
) -> None:
    """Админа уже понизили или удалили, а токен ещё жив → ``PermissionRequiredError``, роль цели прежняя."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=actor_role, deleted_at=actor_deleted_at),
    )
    await fake_user_credentials_repository.insert_user_credentials(make_user_credentials(user_id=TARGET_ACCOUNT_ID))

    with pytest.raises(PermissionRequiredError):
        await account_service.update_account_role(user_id=ADMIN_ID, account_id=TARGET_ACCOUNT_ID, command=_PROMOTE)

    assert fake_user_credentials_repository.by_user_id[TARGET_ACCOUNT_ID].role is UserRoleEnum.USER
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_update_account_role_unknown_target_raises_target_account_not_found(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Учётной записи цели нет → ``TargetAccountNotFoundError``, без коммита."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )

    with pytest.raises(TargetAccountNotFoundError):
        await account_service.update_account_role(user_id=ADMIN_ID, account_id=TARGET_ACCOUNT_ID, command=_PROMOTE)

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_update_account_role_deleted_target_raises_account_deleted(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Учётная запись цели удалена → ``AccountDeletedError``, без коммита."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=TARGET_ACCOUNT_ID, deleted_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC)),
    )

    with pytest.raises(AccountDeletedError):
        await account_service.update_account_role(user_id=ADMIN_ID, account_id=TARGET_ACCOUNT_ID, command=_PROMOTE)

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_update_account_role_stale_version_raises_account_version_conflict_with_current_state(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_event_publisher: FakeEventPublisher,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Админ видел старую версию → ``AccountVersionConflictError`` с текущими ролью и версией; ничего не записано."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=TARGET_ACCOUNT_ID, role=UserRoleEnum.ADMIN, version=3),
    )

    with pytest.raises(AccountVersionConflictError) as exc_info:
        await account_service.update_account_role(
            user_id=ADMIN_ID,
            account_id=TARGET_ACCOUNT_ID,
            command=UpdateAccountRoleCommand(role=UserRoleEnum.USER, expected_version=2),
        )

    assert exc_info.value.details == {"role": "admin", "version": 3}
    stored = fake_user_credentials_repository.by_user_id[TARGET_ACCOUNT_ID]
    assert (stored.role, stored.version) == (UserRoleEnum.ADMIN, 3)
    assert fake_event_publisher.bound.published == []
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_update_account_role_same_role_returns_current_state_without_write(
    account_service: AccountService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_event_publisher: FakeEventPublisher,
    fake_task_bus: FakeTaskBus,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Цель уже в этой роли → её роль и версия как есть: версия не растёт, нет ни события, ни сигнала, ни коммита."""
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=ADMIN_ID, role=UserRoleEnum.ADMIN),
    )
    await fake_user_credentials_repository.insert_user_credentials(
        make_user_credentials(user_id=TARGET_ACCOUNT_ID, role=UserRoleEnum.ADMIN, version=4),
    )

    result = await account_service.update_account_role(
        user_id=ADMIN_ID,
        account_id=TARGET_ACCOUNT_ID,
        command=UpdateAccountRoleCommand(role=UserRoleEnum.ADMIN, expected_version=4),
    )

    assert result == UpdateAccountRoleResult(role=UserRoleEnum.ADMIN, version=4)
    assert fake_user_credentials_repository.by_user_id[TARGET_ACCOUNT_ID].version == 4
    assert fake_event_publisher.bound.published == []
    assert fake_task_bus.bound.deferred == []
    fake_auth_uow.commit_mock.assert_not_awaited()
