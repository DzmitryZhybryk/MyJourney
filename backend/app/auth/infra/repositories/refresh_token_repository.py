import datetime as dt
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.refresh_token_repository import RefreshTokenRepositoryPort
from app.auth.domain.entities import RefreshTokenEntity
from app.auth.infra.models import RefreshToken
from app.shared.infra.db.postgres.repository import BaseDBRepository
from app.shared.types import DictStrAny


class RefreshTokenRepository(BaseDBRepository[RefreshToken], RefreshTokenRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        """
        Инициализирует репозиторий refresh-токенов.

        Args:
            session: Асинхронная SQLAlchemy-сессия, привязанная к UnitOfWork
        """
        super().__init__(session=session, model=RefreshToken)

    async def insert_refresh_token(self, refresh_token_entity: RefreshTokenEntity) -> None:
        """
        Добавляет refresh-токен в сессию без коммита.

        Запись становится видимой другим транзакциям только после ``commit()``
        в UnitOfWork.

        Args:
            refresh_token_entity: Доменная сущность refresh-токена
        """
        await self.insert(RefreshToken(**self._to_columns(refresh_token_entity)))

    async def find_refresh_token_by_hash_for_update(self, token_hash: str) -> RefreshTokenEntity | None:
        """
        Находит refresh-токен по hash'у и блокирует строку до конца транзакции.

        ``SELECT ... FOR UPDATE`` нужен для refresh-флоу: гарантирует, что
        параллельные запросы /refresh с одним и тем же secret сериализуются
        и второй увидит токен уже использованным, что триггерит reuse detection.

        Args:
            token_hash: Детерминированный hash plaintext-секрета из cookie

        Returns:
            Доменная сущность refresh-токена либо ``None``, если запись не найдена
        """
        query = sa.select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        refresh_token_model = await self._fetch_one(query)
        return self._to_entity(refresh_token_model) if refresh_token_model else None

    async def find_last_used_refresh_token_by_session_id(self, session_id: UUID) -> RefreshTokenEntity | None:
        """
        Находит последний обменянный токен сессии по индексу ``session_id``.

        Предикат ``used_at IS NOT NULL`` обязателен: при сортировке по убыванию Postgres ставит NULL
        первым, и без него «последним» оказался бы ещё не обменянный преемник. ``FOR UPDATE`` не
        берётся: вызывающий уже держит блокировку сессии, а блокировка второй строки токена после
        сессии перевернула бы порядок блокировок обновления сессии и выхода (токен, затем сессия).

        Args:
            session_id: Сессия, чьи токены ищутся

        Returns:
            Доменная сущность токена с самым поздним ``used_at`` либо ``None``
        """
        query = (
            sa.select(RefreshToken)
            .where(RefreshToken.session_id == session_id, RefreshToken.used_at.is_not(None))
            .order_by(RefreshToken.used_at.desc())
            .limit(1)
        )
        refresh_token_model = await self._fetch_one(query)
        return self._to_entity(refresh_token_model) if refresh_token_model else None

    async def update_refresh_token_by_id(self, refresh_token_entity: RefreshTokenEntity) -> None:
        """
        Персистит изменённое состояние refresh-токена через atomic UPDATE по PK.

        Все non-PK-поля переписываются текущим состоянием refresh_token. Под ранее взятым
        ``FOR UPDATE``-локом параллельные апдейты сериализованы.

        Args:
            refresh_token_entity: Доменная сущность с уже обновлённым состоянием
        """
        values = self._to_columns(refresh_token_entity)
        del values["id"]  # PK не входит в SET
        query = sa.update(RefreshToken).where(RefreshToken.id == refresh_token_entity.token_id).values(**values)
        await self._session.execute(query)

    async def delete_refresh_tokens_expired_before(self, moment: dt.datetime) -> int:
        """
        Удаляет refresh-токены с ``expires_at`` раньше порога одним DELETE по индексу ``expires_at``.

        Args:
            moment: Порог: токены, истёкшие раньше него, удаляются

        Returns:
            Число удалённых токенов
        """
        query = sa.delete(RefreshToken).where(RefreshToken.expires_at < moment)
        return await self._delete_and_count(query)

    def _to_columns(self, refresh_token_entity: RefreshTokenEntity) -> DictStrAny:
        """
        Единый маппинг refresh_token → колонки ORM-модели (включая PK ``id``).

        Источник истины для обоих путей записи: INSERT (``RefreshToken(**columns)``)
        и UPDATE (те же колонки минус PK). Новое поле добавляется здесь один раз —
        и попадает и в INSERT, и в UPDATE, рассинхрон между ними невозможен.

        Scenarios:
            - регистрация и вход
            - обновление сессии

        Args:
            refresh_token_entity: Доменная сущность refresh-токена

        Returns:
            Словарь ``column -> value`` со всеми колонками, включая PK
        """
        return {
            "id": refresh_token_entity.token_id,
            "session_id": refresh_token_entity.session_id,
            "token_hash": refresh_token_entity.token_hash,
            "created_at": refresh_token_entity.created_at,
            "expires_at": refresh_token_entity.expires_at,
            "used_at": refresh_token_entity.used_at,
            "used_user_agent": refresh_token_entity.used_user_agent,
            "ip_address": refresh_token_entity.ip_address,
            "user_agent": refresh_token_entity.user_agent,
        }

    def _to_entity(self, refresh_token_model: RefreshToken) -> RefreshTokenEntity:
        """
        Конвертирует ORM-модель в доменную сущность.

        Scenarios:
            - выход из аккаунта
            - обновление сессии

        Args:
            refresh_token_model: ORM-модель из БД

        Returns:
            Доменная сущность refresh-токена
        """
        return RefreshTokenEntity(
            token_id=refresh_token_model.id,
            session_id=refresh_token_model.session_id,
            token_hash=refresh_token_model.token_hash,
            created_at=refresh_token_model.created_at,
            expires_at=refresh_token_model.expires_at,
            used_at=refresh_token_model.used_at,
            used_user_agent=refresh_token_model.used_user_agent,
            ip_address=refresh_token_model.ip_address,
            user_agent=refresh_token_model.user_agent,
        )
