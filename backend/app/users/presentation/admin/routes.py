from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.shared.access import AccessTokenClaims, PermissionEnum
from app.shared.infra.jwt.permission_checker import PermissionChecker
from app.users.application.schemas.commands import UpdateUsersConfigCommand
from app.users.application.services.users_config import UsersConfigService
from app.users.contracts.admin import AdminGetUsersConfigResponse, AdminUpdateUsersConfigRequest
from app.users.domain.value_objects import OutboxEventRules, UsersConfigSnapshot
from app.users.presentation.admin.responses import GET_USERS_CONFIG_RESPONSES, UPDATE_USERS_CONFIG_RESPONSES
from app.users.presentation.dependencies import users_config_service_dependency

users_admin_router = APIRouter()


@users_admin_router.get(
    "/config/",
    response_model=AdminGetUsersConfigResponse,
    responses=GET_USERS_CONFIG_RESPONSES,
    dependencies=[Depends(PermissionChecker(PermissionEnum.USERS_CONFIG_READ))],
)
async def get_users_config(
    users_config_service: Annotated[UsersConfigService, Depends(users_config_service_dependency)],
) -> AdminGetUsersConfigResponse:
    """Последняя версия конфига для правки."""
    result = await users_config_service.get_users_config()
    return AdminGetUsersConfigResponse.model_validate(result, from_attributes=True)


@users_admin_router.put(
    "/config/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=UPDATE_USERS_CONFIG_RESPONSES,
)
async def update_users_config(
    *,
    body: AdminUpdateUsersConfigRequest,
    claims: Annotated[AccessTokenClaims, Depends(PermissionChecker(PermissionEnum.USERS_CONFIG_EDIT))],
    users_config_service: Annotated[UsersConfigService, Depends(users_config_service_dependency)],
) -> Response:
    """Записывает конфиг новой версией."""
    command = UpdateUsersConfigCommand(
        edited_version=body.edited_version,
        snapshot=UsersConfigSnapshot(
            outbox_event=OutboxEventRules(retention_days=body.snapshot.outbox_event.retention_days),
        ),
    )
    await users_config_service.update_users_config(user_id=claims.user_id, command=command)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
