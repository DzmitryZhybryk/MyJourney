import datetime as dt
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.auth_session_repository import AuthSessionRepositoryPort
from app.auth.domain.entities import AuthSessionEntity
from app.auth.infra.models import AuthSession
from app.shared.infra.db.postgres.repository import BaseDBRepository
from app.shared.types import DictStrAny


class AuthSessionRepository(BaseDBRepository[AuthSession], AuthSessionRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        """
        Инициализирует репозиторий сессий входа.

        Args:
            session: Асинхронная SQLAlchemy-сессия, привязанная к UnitOfWork
        """
        super().__init__(session=session, model=AuthSession)

    async def insert_auth_session(self, auth_session_entity: AuthSessionEntity) -> None:
        await self.insert(AuthSession(**self._to_columns(auth_session_entity)))

    async def find_auth_session_by_id_for_update(self, session_id: UUID) -> AuthSessionEntity | None:
        query = sa.select(AuthSession).where(AuthSession.id == session_id).with_for_update(key_share=True)
        auth_session_model = await self._fetch_one(query)
        return self._to_entity(auth_session_model) if auth_session_model else None

    async def update_auth_session_by_id(self, auth_session_entity: AuthSessionEntity) -> None:
        values = self._to_columns(auth_session_entity)
        del values["id"]
        query = sa.update(AuthSession).where(AuthSession.id == auth_session_entity.session_id).values(**values)
        await self._session.execute(query)

    async def delete_auth_sessions_expired_before(self, moment: dt.datetime) -> int:
        query = sa.delete(AuthSession).where(AuthSession.expires_at < moment)
        return await self._delete_and_count(query)

    def _to_columns(self, auth_session_entity: AuthSessionEntity) -> DictStrAny:
        """
        Маппинг сессии в колонки ORM-модели, включая PK ``id``: из него строятся и INSERT, и UPDATE.

        Scenarios:
            - регистрация и вход
            - обновление сессии
            - выход из аккаунта

        Args:
            auth_session_entity: Доменная сущность сессии

        Returns:
            Словарь ``column -> value`` со всеми колонками, включая PK
        """
        return {
            "id": auth_session_entity.session_id,
            "user_id": auth_session_entity.user_id,
            "created_at": auth_session_entity.created_at,
            "expires_at": auth_session_entity.expires_at,
            "revoked_at": auth_session_entity.revoked_at,
        }

    def _to_entity(self, auth_session_model: AuthSession) -> AuthSessionEntity:
        """
        Конвертирует ORM-модель в доменную сущность.

        Scenarios:
            - обновление сессии
            - выход из аккаунта

        Args:
            auth_session_model: ORM-модель из БД

        Returns:
            Доменная сущность сессии
        """
        return AuthSessionEntity(
            session_id=auth_session_model.id,
            user_id=auth_session_model.user_id,
            created_at=auth_session_model.created_at,
            expires_at=auth_session_model.expires_at,
            revoked_at=auth_session_model.revoked_at,
        )
