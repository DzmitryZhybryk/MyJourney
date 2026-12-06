from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.auth_config_repository import (
    AuthConfigRepositoryPort,
    AuthConfigSnapshot,
    StoredAuthConfig,
)
from app.auth.infra.models import AuthConfigVersion
from app.shared.versioned_config.repository import BaseVersionedConfigRepository


class AuthConfigRepository(BaseVersionedConfigRepository[AuthConfigVersion], AuthConfigRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=AuthConfigVersion)

    async def find_latest_auth_config(self) -> StoredAuthConfig | None:
        auth_config_model = await self._find_latest_config()
        return (
            StoredAuthConfig(
                version=auth_config_model.version,
                snapshot=auth_config_model.config,
                created_at=auth_config_model.created_at,
                created_by=auth_config_model.created_by,
            )
            if auth_config_model
            else None
        )

    async def insert_auth_config(self, *, version: int, snapshot: AuthConfigSnapshot, created_by: UUID | None) -> None:
        await self._insert_config(version=version, config=snapshot, created_by=created_by)
