import datetime as dt

from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.shared.logging import get_logger
from app.shared.versioned_config import ConfigMissingError

logger = get_logger(__name__)


class CleanupService:
    """Хранилище auth: удаляет отработавшие строки, когда срок их хранения вышел."""

    def __init__(self, uow: AuthUnitOfWorkPort) -> None:
        self._uow = uow

    async def delete_expired_sessions(self) -> None:
        """
        Удаляет refresh-токены и сессии, истёкшие раньше, чем срок хранения назад.

        Строка истёкшего токена держится ещё срок хранения: пока она есть, повторно предъявленный
        использованный токен завершает свою сессию. Без строки тот же запрос получает тот же отказ,
        но уже без отзыва.

        Scenarios:
            - чистка истёкших сессий

        Raises:
            ConfigMissingError: Конфиг auth ещё не записан
        """
        async with self._uow.transaction():
            auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()
            if auth_config_entity is None:
                raise ConfigMissingError(domain="auth")

            retention_days = auth_config_entity.snapshot.refresh_token.retention_days
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=retention_days)
            deleted_token_count = await self._uow.refresh_token_repository.delete_refresh_tokens_expired_before(moment)
            deleted_session_count = await self._uow.auth_session_repository.delete_auth_sessions_expired_before(moment)
            await self._uow.commit()

        logger.info("auth.refresh_tokens.deleted", count=deleted_token_count)
        logger.info("auth.sessions.deleted", count=deleted_session_count)

    async def delete_expired_challenges(self) -> None:
        """
        Удаляет коды, истёкшие раньше, чем срок хранения назад.

        Строка истёкшего кода держится ещё срок хранения, чтобы ввод такого кода получал «код истёк», а
        не «кода нет». Живой код не удаляется.

        Scenarios:
            - чистка истёкших кодов

        Raises:
            ConfigMissingError: Конфиг auth ещё не записан
        """
        async with self._uow.transaction():
            auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()
            if auth_config_entity is None:
                raise ConfigMissingError(domain="auth")

            retention_days = auth_config_entity.snapshot.email_verification.retention_days
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=retention_days)
            deleted_count = await self._uow.challenge_repository.delete_challenges_expired_before(moment)
            await self._uow.commit()

        logger.info("auth.challenges.deleted", count=deleted_count)

    async def delete_sent_events(self) -> None:
        """
        Удаляет из outbox события, отправленные раньше, чем срок хранения назад.

        Отправленная строка держится ещё срок хранения для отладки: по ней видно, что и когда ушло.
        Неотправленная не удаляется, даже если она старая: её событие никто не получил.

        Scenarios:
            - чистка outbox
        """
        async with self._uow.transaction():
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=7)
            deleted_count = await self._uow.outbox_repository.delete_events_sent_before(moment)
            await self._uow.commit()

        logger.info("auth.sent_events.deleted", count=deleted_count)
