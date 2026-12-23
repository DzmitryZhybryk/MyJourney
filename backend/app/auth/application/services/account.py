from types import MappingProxyType
from uuid import UUID

from app.auth.application.ports.event_publisher import AuthEventPublisherPort
from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.auth.application.schemas.commands import GetAccountsByIdsCommand, UpdateAccountRoleCommand
from app.auth.application.schemas.results import (
    Account,
    GetAccountOptionsResult,
    GetAccountsByIdsResult,
    GetCurrentAccountResult,
    UpdateAccountRoleResult,
)
from app.auth.application.schemas.signals import AuthSignalTypeEnum, TokenStaleSignal
from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.auth.domain.permissions import expand_permissions
from app.auth.domain.role_transitions import ROLE_TRANSITIONS
from app.auth.exceptions import (
    AccountNotFoundError,
    AccountVersionConflictError,
    OwnRoleChangeForbiddenError,
    TargetAccountNotFoundError,
)
from app.shared.infra.centrifugo import BrowserChannelPublisherPort, PersonalSignal
from app.shared.infra.jwt import PermissionEnum, PermissionRequiredError


class AccountService:
    """Учётная запись: то, по чему пользователь входит в систему."""

    def __init__(
        self,
        *,
        uow: AuthUnitOfWorkPort,
        event_publisher: AuthEventPublisherPort,
        browser_channel_publisher: BrowserChannelPublisherPort,
    ) -> None:
        self._uow = uow
        self._event_publisher = event_publisher
        self._browser_channel_publisher = browser_channel_publisher

    async def get_current_account(self, user_id: UUID) -> GetCurrentAccountResult:
        """
        Возвращает email, username, статус подтверждения email и роль текущего пользователя.

        Scenarios:
            - username и email на странице профиля и email в меню профиля в шапке
            - открытая вкладка сверяет с ними свой access-токен: сигнал о смене мог до неё не дойти

        Args:
            user_id: Идентификатор пользователя из access-токена.

        Returns:
            Данные учётной записи.

        Raises:
            AccountNotFoundError: Если учётной записи с таким ``user_id`` не существует.
        """
        async with self._uow.transaction():
            user_credentials_entity = await self._uow.user_credentials_repository.find_user_credentials_by_user_id(
                user_id
            )
            if user_credentials_entity is None:
                raise AccountNotFoundError()

        return GetCurrentAccountResult(
            email=user_credentials_entity.email,
            username=user_credentials_entity.username,
            email_verified=user_credentials_entity.is_email_verified,
            role=user_credentials_entity.role,
        )

    async def get_accounts_by_ids(self, command: GetAccountsByIdsCommand) -> GetAccountsByIdsResult:
        """
        Возвращает учётные записи по их id; удалённые тоже возвращаются, с пометкой.

        Read-only use case: транзакция закрывается без ``commit()``.

        Scenarios:
            - подпись аккаунта по его id в админке: кто последним сохранил настройки

        Args:
            command: Id учётных записей.

        Returns:
            Найденные учётные записи; id без записи пропускаются.
        """
        async with self._uow.transaction():
            user_credentials_entities = await self._uow.user_credentials_repository.find_user_credentials_by_user_ids(
                command.user_ids
            )

        return GetAccountsByIdsResult(
            accounts=frozenset(
                Account(
                    id=user_credentials_entity.user_id,
                    email=user_credentials_entity.email,
                    is_deleted=user_credentials_entity.is_deleted,
                )
                for user_credentials_entity in user_credentials_entities
            ),
        )

    def get_account_options(self) -> GetAccountOptionsResult:
        """
        Возвращает все роли и тарифы, которые может иметь учётная запись, и разрешённые переходы ролей.

        Хранилище не нужно: значения — члены enum'ов и карта переходов, поэтому транзакции нет.

        Scenarios:
            - выбор роли в фильтре списка аккаунтов в админке и подписи ролей и тарифов в нём
            - меню ролей при смене роли аккаунта в админке

        Returns:
            Роли и тарифы в порядке объявления; для каждой роли — роли, в которые из неё можно перейти.
        """
        return GetAccountOptionsResult(
            roles=tuple(UserRoleEnum),
            plans=tuple(UserPlanEnum),
            role_transitions=MappingProxyType(
                {
                    role: tuple(target_role for target_role in UserRoleEnum if target_role in ROLE_TRANSITIONS[role])
                    for role in UserRoleEnum
                },
            ),
        )

    async def update_account_role(
        self,
        *,
        user_id: UUID,
        account_id: UUID,
        command: UpdateAccountRoleCommand,
    ) -> UpdateAccountRoleResult:
        """
        Меняет роль чужой учётной записи, если админ видел её последнюю версию.

        Право админа перепроверяется по его текущей роли: право в access-токене переживает понижение, пока
        токен не истёк. Та же роль ничего не пишет и события не публикует.

        Scenarios:
            - смена роли аккаунта в админке

        Args:
            user_id: Id админа из access-токена
            account_id: Id учётной записи, чью роль меняют
            command: Новая роль и версия, с которой админ видел учётную запись

        Returns:
            Роль и версия учётной записи после правки

        Raises:
            OwnRoleChangeForbiddenError: Админ меняет собственную роль
            AccountNotFoundError: Учётной записи админа нет
            PermissionRequiredError: Учётная запись админа удалена или её роль больше не даёт права менять роли
            TargetAccountNotFoundError: Учётной записи с ``account_id`` нет
            AccountDeletedError: Учётная запись с ``account_id`` удалена
            AccountVersionConflictError: Учётную запись изменили после того, как админ её увидел
            RoleTransitionForbiddenError: Из текущей роли в выбранную перейти нельзя
        """
        if user_id == account_id:
            raise OwnRoleChangeForbiddenError()

        async with self._uow.transaction():
            # По возрастанию id: два админа, одновременно меняющие роли друг другу, иначе блокируют строки
            # в разном порядке и попадают в deadlock.
            locked_user_credentials_entities = {
                locked_user_id: await self._uow.user_credentials_repository.find_user_credentials_by_user_id_for_update(
                    locked_user_id,
                )
                for locked_user_id in sorted((user_id, account_id))
            }
            actor_credentials_entity = locked_user_credentials_entities[user_id]
            target_account_credentials_entity = locked_user_credentials_entities[account_id]
            if actor_credentials_entity is None:
                raise AccountNotFoundError()

            actor_permissions = expand_permissions(
                role=actor_credentials_entity.role,
                plan=actor_credentials_entity.plan,
            )
            if actor_credentials_entity.is_deleted or PermissionEnum.AUTH_ROLES_EDIT not in actor_permissions:
                raise PermissionRequiredError()

            if target_account_credentials_entity is None:
                raise TargetAccountNotFoundError()

            target_account_credentials_entity.ensure_not_deleted()
            if target_account_credentials_entity.version != command.expected_version:
                raise AccountVersionConflictError(
                    details={
                        "role": target_account_credentials_entity.role.value,
                        "version": target_account_credentials_entity.version,
                    },
                )

            if target_account_credentials_entity.role == command.role:
                return UpdateAccountRoleResult(
                    role=target_account_credentials_entity.role,
                    version=target_account_credentials_entity.version,
                )

            target_account_credentials_entity.change_role(command.role)
            await self._uow.user_credentials_repository.update_user_credentials_by_user_id(
                target_account_credentials_entity,
            )
            await self._event_publisher.bind_to(self._uow.session).publish_account_changed(
                target_account_credentials_entity,
            )
            await self._browser_channel_publisher.bind_to(self._uow.session).publish(
                PersonalSignal(user_id=account_id, signal=TokenStaleSignal(type=AuthSignalTypeEnum.TOKEN_STALE)),
            )
            await self._uow.commit()

        return UpdateAccountRoleResult(
            role=target_account_credentials_entity.role,
            version=target_account_credentials_entity.version,
        )
