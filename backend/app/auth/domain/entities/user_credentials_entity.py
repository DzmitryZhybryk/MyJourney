import datetime as dt
from typing import Self
from uuid import UUID, uuid7

from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.auth.domain.role_transitions import ROLE_TRANSITIONS
from app.auth.domain.value_objects import Password
from app.auth.exceptions import AccountDeletedError, EmailAlreadyVerifiedError, RoleTransitionForbiddenError
from app.shared.domain.domain_mixins import TimestampedEntityMixin, VersionedEntityMixin


class UserCredentialsEntity(TimestampedEntityMixin, VersionedEntityMixin):
    def __init__(
        self,
        *,
        user_id: UUID,
        email: str,
        username: str,
        password: Password,
        role: UserRoleEnum,
        plan: UserPlanEnum,
        version: int,
        email_verified_at: dt.datetime | None = None,
        **timestamp_kwargs: dt.datetime | None,
    ) -> None:
        TimestampedEntityMixin.__init__(self, **timestamp_kwargs)
        VersionedEntityMixin.__init__(self, version=version)
        self.user_id = user_id
        self.email = email
        self.username = username
        self.password = password
        self.role = role
        self.plan = plan
        self.email_verified_at = email_verified_at

    @classmethod
    def create(
        cls,
        *,
        email: str,
        username: str,
        password: Password,
        role: UserRoleEnum = UserRoleEnum.USER,
        plan: UserPlanEnum = UserPlanEnum.FREE,
    ) -> Self:
        return cls(
            user_id=uuid7(),
            email=email.lower(),
            username=username,
            password=password,
            role=role,
            plan=plan,
            version=1,
        )

    @property
    def is_email_verified(self) -> bool:
        """
        Признак того, что email пользователя подтверждён.

        Scenarios:
            - регистрация, вход и обновление сессии: флаг уходит в access-токен
            - отправка и ввод кода в диалоге «Подтвердите email»
            - данные входа текущего пользователя
        """
        return self.email_verified_at is not None

    def ensure_not_verified(self) -> None:
        """
        Проверяет, что email ещё не подтверждён: нельзя начать подтверждение на уже
        подтверждённом email.

        Scenarios:
            - отправка кода подтверждения email: после регистрации и из диалога «Подтвердите email»
            - ввод кода в диалоге «Подтвердите email»

        Raises:
            EmailAlreadyVerifiedError: Email уже подтверждён
        """
        if self.is_email_verified:
            raise EmailAlreadyVerifiedError()

    def mark_email_verified(self) -> None:
        """
        Помечает email пользователя как подтверждённый.

        Идемпотентно: повторный вызов перезапишет timestamp, но содержательно
        ничего не меняет.

        Scenarios:
            - верный код в диалоге «Подтвердите email»
        """
        self.email_verified_at = dt.datetime.now(tz=dt.UTC)
        self._mark_updated()
        self._bump_version()

    def ensure_not_deleted(self) -> None:
        """
        Проверяет, что учётная запись не удалена: удалённой не управляют.

        Scenarios:
            - смена роли аккаунта в админке

        Raises:
            AccountDeletedError: Учётная запись удалена
        """
        if self.is_deleted:
            raise AccountDeletedError()

    def change_role(self, role: UserRoleEnum) -> None:
        """
        Переводит учётную запись в другую роль, если переход из текущей роли разрешён.

        Scenarios:
            - смена роли аккаунта в админке

        Args:
            role: Новая роль

        Raises:
            RoleTransitionForbiddenError: Из текущей роли в эту перейти нельзя
        """
        if role not in ROLE_TRANSITIONS[self.role]:
            raise RoleTransitionForbiddenError(details={"role": self.role.value, "requested_role": role.value})

        self.role = role
        self._mark_updated()
        self._bump_version()
