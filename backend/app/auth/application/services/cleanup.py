import datetime as dt

from app.auth.application.config import CleanupConfig
from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.shared.logging import get_logger

logger = get_logger(__name__)


class CleanupService:
    """Хранилище auth: удаляет отработавшие строки, когда срок их хранения вышел."""

    def __init__(self, *, uow: AuthUnitOfWorkPort, config: CleanupConfig) -> None:
        self._uow = uow
        self._config = config

    async def delete_expired_refresh_tokens(self) -> None:
        """
        Удаляет refresh-токены, истёкшие раньше, чем срок хранения назад.

        Строка истёкшего токена держится ещё срок хранения: пока она есть, повторно предъявленный
        отозванный токен отзывает все сессии пользователя. Без строки тот же запрос получает тот же
        отказ, но уже без отзыва.

        Scenarios:
            - чистка истёкших сессий
        """
        async with self._uow.transaction():
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=self._config.refresh_token_retention_days)
            deleted_count = await self._uow.refresh_token_repository.delete_refresh_tokens_expired_before(moment)
            await self._uow.commit()

        logger.info("auth.refresh_tokens.deleted", count=deleted_count)

    async def delete_expired_challenges(self) -> None:
        """
        Удаляет коды, истёкшие раньше, чем срок хранения назад.

        Строка истёкшего кода держится ещё срок хранения, чтобы ввод такого кода получал «код истёк», а
        не «кода нет». Живой код не удаляется.

        Scenarios:
            - чистка истёкших кодов
        """
        async with self._uow.transaction():
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=self._config.challenge_retention_days)
            deleted_count = await self._uow.challenge_repository.delete_challenges_expired_before(moment)
            await self._uow.commit()

        logger.info("auth.challenges.deleted", count=deleted_count)
