"""Обработчики событий других модулей: применяют их к строкам списка аккаунтов."""

from app.backoffice.application.ports.account_repository import AccountAuthPart, AccountProfilePart
from app.backoffice.application.schemas.commands import ApplyAccountChangedCommand, ApplyProfileChangedCommand
from app.backoffice.application.services.account import AccountService
from app.backoffice.contracts.consumed_events import ConsumedAccountChangedEvent, ConsumedProfileChangedEvent
from app.backoffice.infra.uow import BackofficeUnitOfWork
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry


async def apply_account_changed(event: ConsumedAccountChangedEvent, registry: ComponentRegistry) -> None:
    """
    Применяет снимок учётной записи к строке списка аккаунтов.

    Повтор безопасен: снимок не новее записанного не применяется.

    Scenarios:
        - обновление списка аккаунтов после регистрации, подтверждения email или смены роли

    Args:
        event: Снимок учётной записи
        registry: Компоненты процесса, из них берётся сессия БД
    """
    command = ApplyAccountChangedCommand(
        auth_part=AccountAuthPart(
            email=event.email,
            username=event.username,
            role=event.role,
            plan=event.plan,
            email_verified_at=event.email_verified_at,
            registered_at=event.registered_at,
            deleted_at=event.deleted_at,
            version=event.version,
        ),
    )
    async with registry.get(SessionMaker)() as session:
        account_service = AccountService(BackofficeUnitOfWork(session))
        await account_service.apply_account_changed(user_id=event.user_id, command=command)


async def apply_profile_changed(event: ConsumedProfileChangedEvent, registry: ComponentRegistry) -> None:
    """
    Применяет снимок профиля к строке списка аккаунтов.

    Повтор безопасен: снимок не новее записанного не применяется.

    Scenarios:
        - обновление списка аккаунтов после регистрации или правки профиля

    Args:
        event: Снимок профиля
        registry: Компоненты процесса, из них берётся сессия БД
    """
    command = ApplyProfileChangedCommand(
        profile_part=AccountProfilePart(
            display_name=event.display_name,
            marketing_emails_consent=event.marketing_emails_consent,
            terms_accepted_at=event.terms_accepted_at,
            version=event.version,
        ),
    )
    async with registry.get(SessionMaker)() as session:
        account_service = AccountService(BackofficeUnitOfWork(session))
        await account_service.apply_profile_changed(user_id=event.user_id, command=command)
