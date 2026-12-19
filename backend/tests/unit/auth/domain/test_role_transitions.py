from app.auth.domain.enums import UserRoleEnum
from app.auth.domain.role_transitions import ROLE_TRANSITIONS


def test_role_transitions_cover_every_role() -> None:
    """У каждой роли есть запись в карте переходов: новая роль без записи не уронит смену роли ``KeyError``."""
    assert set(ROLE_TRANSITIONS) == set(UserRoleEnum)


def test_role_transitions_never_lead_into_the_same_role() -> None:
    """Переход в ту же роль не объявлен: «смена» на текущую роль ничего не пишет и разрешения не требует."""
    assert all(role not in targets for role, targets in ROLE_TRANSITIONS.items())


def test_role_transitions_promote_user_and_demote_admin() -> None:
    """Пользователя можно сделать админом, админа — пользователем."""
    assert {
        UserRoleEnum.USER: frozenset({UserRoleEnum.ADMIN}),
        UserRoleEnum.ADMIN: frozenset({UserRoleEnum.USER}),
    } == ROLE_TRANSITIONS
