from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.auth.application.schemas.commands import (
    GetAccountsByIdsCommand,
    UpdateAccountRoleCommand,
    UpdateAuthConfigCommand,
)
from app.auth.application.services.account import AccountService
from app.auth.application.services.auth_config import AuthConfigService
from app.auth.contracts.admin import (
    AdminGetAccountOptionsResponse,
    AdminGetAccountsByIdsRequest,
    AdminGetAccountsByIdsResponse,
    AdminGetAuthConfigResponse,
    AdminUpdateAccountRoleRequest,
    AdminUpdateAccountRoleResponse,
    AdminUpdateAuthConfigRequest,
)
from app.auth.domain.value_objects import (
    AuthConfigSnapshot,
    EmailVerificationRules,
    OutboxEventRules,
    RefreshTokenRules,
)
from app.auth.presentation.admin.responses import (
    GET_ACCOUNT_OPTIONS_RESPONSES,
    GET_ACCOUNTS_BY_IDS_RESPONSES,
    GET_AUTH_CONFIG_RESPONSES,
    UPDATE_ACCOUNT_ROLE_RESPONSES,
    UPDATE_AUTH_CONFIG_RESPONSES,
)
from app.auth.presentation.dependencies import account_service_dependency, auth_config_service_dependency
from app.shared.access import AccessTokenClaims, PermissionEnum
from app.shared.infra.jwt.permission_checker import PermissionChecker

auth_admin_router = APIRouter()


@auth_admin_router.get(
    "/accounts/",
    response_model=AdminGetAccountsByIdsResponse,
    responses=GET_ACCOUNTS_BY_IDS_RESPONSES,
    dependencies=[Depends(PermissionChecker(PermissionEnum.AUTH_ACCOUNTS_READ))],
)
async def get_accounts_by_ids(
    *,
    query: Annotated[AdminGetAccountsByIdsRequest, Query()],
    account_service: Annotated[AccountService, Depends(account_service_dependency)],
) -> AdminGetAccountsByIdsResponse:
    """Учётные записи по id, удалённые с `isDeleted: true`; id без записи пропускается."""
    result = await account_service.get_accounts_by_ids(GetAccountsByIdsCommand(user_ids=query.ids))
    return AdminGetAccountsByIdsResponse.model_validate(result, from_attributes=True)


@auth_admin_router.get(
    "/account-options/",
    response_model=AdminGetAccountOptionsResponse,
    responses=GET_ACCOUNT_OPTIONS_RESPONSES,
    dependencies=[Depends(PermissionChecker(PermissionEnum.AUTH_ACCOUNTS_READ))],
)
async def get_account_options(
    account_service: Annotated[AccountService, Depends(account_service_dependency)],
) -> AdminGetAccountOptionsResponse:
    """Все роли и тарифы учётной записи в порядке объявления и разрешённые переходы ролей."""
    result = account_service.get_account_options()
    return AdminGetAccountOptionsResponse.model_validate(result, from_attributes=True)


@auth_admin_router.patch(
    "/accounts/{account_id}/role/",
    response_model=AdminUpdateAccountRoleResponse,
    responses=UPDATE_ACCOUNT_ROLE_RESPONSES,
)
async def update_account_role(
    *,
    account_id: UUID,
    body: AdminUpdateAccountRoleRequest,
    claims: Annotated[AccessTokenClaims, Depends(PermissionChecker(PermissionEnum.AUTH_ROLES_EDIT))],
    account_service: Annotated[AccountService, Depends(account_service_dependency)],
) -> AdminUpdateAccountRoleResponse:
    """Меняет роль чужой учётной записи и отвечает её ролью и версией."""
    result = await account_service.update_account_role(
        user_id=claims.user_id,
        account_id=account_id,
        command=UpdateAccountRoleCommand(role=body.role, expected_version=body.expected_version),
    )
    return AdminUpdateAccountRoleResponse.model_validate(result, from_attributes=True)


@auth_admin_router.get(
    "/config/",
    response_model=AdminGetAuthConfigResponse,
    responses=GET_AUTH_CONFIG_RESPONSES,
    dependencies=[Depends(PermissionChecker(PermissionEnum.AUTH_CONFIG_READ))],
)
async def get_auth_config(
    auth_config_service: Annotated[AuthConfigService, Depends(auth_config_service_dependency)],
) -> AdminGetAuthConfigResponse:
    """Последняя версия конфига для правки."""
    result = await auth_config_service.get_auth_config()
    return AdminGetAuthConfigResponse.model_validate(result, from_attributes=True)


@auth_admin_router.put(
    "/config/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=UPDATE_AUTH_CONFIG_RESPONSES,
)
async def update_auth_config(
    *,
    body: AdminUpdateAuthConfigRequest,
    claims: Annotated[AccessTokenClaims, Depends(PermissionChecker(PermissionEnum.AUTH_CONFIG_EDIT))],
    auth_config_service: Annotated[AuthConfigService, Depends(auth_config_service_dependency)],
) -> Response:
    """Записывает конфиг новой версией."""
    snapshot = body.snapshot
    command = UpdateAuthConfigCommand(
        edited_version=body.edited_version,
        snapshot=AuthConfigSnapshot(
            email_verification=EmailVerificationRules(
                ttl_minutes=snapshot.email_verification.ttl_minutes,
                max_attempts=snapshot.email_verification.max_attempts,
                resend_cooldown_seconds=snapshot.email_verification.resend_cooldown_seconds,
                retention_days=snapshot.email_verification.retention_days,
            ),
            refresh_token=RefreshTokenRules(
                ttl_days=snapshot.refresh_token.ttl_days,
                retention_days=snapshot.refresh_token.retention_days,
                reuse_window_seconds=snapshot.refresh_token.reuse_window_seconds,
            ),
            outbox_event=OutboxEventRules(retention_days=snapshot.outbox_event.retention_days),
        ),
    )
    await auth_config_service.update_auth_config(user_id=claims.user_id, command=command)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
