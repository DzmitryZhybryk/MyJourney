import datetime as dt

import pytest

from app.auth.domain.entities import UserCredentialsEntity
from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.auth.exceptions import AccountDeletedError, EmailAlreadyVerifiedError, RoleTransitionForbiddenError
from tests.builders import make_password, make_user_credentials


def test_create_defaults_to_user_role_free_plan_and_unverified() -> None:
    """Новая учётная запись — роль USER, тариф FREE, email не подтверждён."""
    user_credentials_entity = UserCredentialsEntity.create(
        email="user@example.com",
        username="user",
        password=make_password(),
    )

    assert user_credentials_entity.role is UserRoleEnum.USER
    assert user_credentials_entity.plan is UserPlanEnum.FREE
    assert user_credentials_entity.version == 1
    assert not user_credentials_entity.is_email_verified
    assert user_credentials_entity.email == "user@example.com"
    assert user_credentials_entity.username == "user"
    assert user_credentials_entity.user_id.version == 7


def test_create_lowercases_email_and_keeps_username_case() -> None:
    """Email приводится к нижнему регистру, username остаётся как ввели."""
    user_credentials_entity = UserCredentialsEntity.create(
        email="Alice@Example.COM",
        username="Alice",
        password=make_password(),
    )

    assert user_credentials_entity.email == "alice@example.com"
    assert user_credentials_entity.username == "Alice"


def test_is_email_verified_reflects_timestamp() -> None:
    """Email подтверждён тогда и только тогда, когда задан ``email_verified_at``."""
    verified = make_user_credentials(email_verified_at=dt.datetime.now(tz=dt.UTC))
    unverified = make_user_credentials(email_verified_at=None)
    assert verified.is_email_verified
    assert not unverified.is_email_verified


def test_ensure_not_verified_verified_email_raises() -> None:
    """Email уже подтверждён → ``EmailAlreadyVerifiedError``."""
    user_credentials_entity = make_user_credentials(email_verified_at=dt.datetime.now(tz=dt.UTC))
    with pytest.raises(EmailAlreadyVerifiedError):
        user_credentials_entity.ensure_not_verified()


def test_ensure_not_verified_unverified_email_passes() -> None:
    """Email не подтверждён — ошибки нет."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    user_credentials_entity.ensure_not_verified()


def test_mark_email_verified_sets_timestamp_and_marks_updated() -> None:
    """Ставит ``email_verified_at`` и обновляет ``updated_at``."""
    user_credentials_entity = make_user_credentials(email_verified_at=None, updated_at=None)

    user_credentials_entity.mark_email_verified()

    assert user_credentials_entity.is_email_verified
    assert user_credentials_entity.email_verified_at is not None
    assert user_credentials_entity.updated_at is not None


def test_mark_email_verified_bumps_version_by_one() -> None:
    """Версия растёт ровно на единицу от прочитанной."""
    user_credentials_entity = make_user_credentials(email_verified_at=None, version=4)

    user_credentials_entity.mark_email_verified()

    assert user_credentials_entity.version == 5


def test_ensure_not_deleted_deleted_account_raises_account_deleted() -> None:
    """Учётная запись удалена → ``AccountDeletedError``."""
    user_credentials_entity = make_user_credentials(deleted_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
    with pytest.raises(AccountDeletedError):
        user_credentials_entity.ensure_not_deleted()


def test_ensure_not_deleted_live_account_passes() -> None:
    """Учётная запись не удалена — ошибки нет."""
    user_credentials_entity = make_user_credentials(deleted_at=None)
    user_credentials_entity.ensure_not_deleted()


@pytest.mark.parametrize(
    ("role", "new_role"),
    [
        (UserRoleEnum.USER, UserRoleEnum.ADMIN),
        (UserRoleEnum.ADMIN, UserRoleEnum.USER),
    ],
)
def test_change_role_allowed_transition_sets_role_marks_updated_and_bumps_version(
    role: UserRoleEnum,
    new_role: UserRoleEnum,
) -> None:
    """Разрешённый переход меняет роль, обновляет ``updated_at`` и поднимает версию ровно на единицу."""
    user_credentials_entity = make_user_credentials(role=role, version=3, updated_at=None)

    user_credentials_entity.change_role(new_role)

    assert user_credentials_entity.role is new_role
    assert user_credentials_entity.updated_at is not None
    assert user_credentials_entity.version == 4


def test_change_role_forbidden_transition_raises_role_transition_forbidden_and_keeps_state() -> None:
    """Перехода нет в карте → ``RoleTransitionForbiddenError`` с обеими ролями, роль и версия прежние."""
    user_credentials_entity = make_user_credentials(role=UserRoleEnum.USER, version=3)

    with pytest.raises(RoleTransitionForbiddenError) as exc_info:
        user_credentials_entity.change_role(UserRoleEnum.USER)

    assert exc_info.value.details == {"role": "user", "requested_role": "user"}
    assert (user_credentials_entity.role, user_credentials_entity.version) == (UserRoleEnum.USER, 3)
