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
        Удаляет старые сессии и refresh-токены, срок которых давно истёк.

        Сколько дней хранить истёкшие, админ задаёт в настройках. Хранятся они ради защиты от кражи: пока
        токен есть в базе, повторный запрос с уже использованным токеном завершает его сессию. Когда токен
        удалён, такой запрос получит отказ, но сессию не завершит.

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
        Удаляет старые коды подтверждения, срок которых давно истёк.

        Сколько дней хранить истёкшие, админ задаёт в настройках. Пока код есть в базе, на его ввод сервер
        отвечает «код истёк», а после удаления — «кода нет». Действующие коды не удаляются.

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

    async def delete_sent_outbox_events(self) -> None:
        """
        Удаляет старые события, которые уже отправлены другим модулям.

        Сколько дней их хранить, админ задаёт в настройках. Они нужны на случай сбоя: посмотреть, что и когда
        ушло, или отправить ещё раз после восстановления базы. Неотправленные события не удаляются, сколько бы
        ни пролежали.

        Scenarios:
            - ночная чистка отправленных событий

        Raises:
            ConfigMissingError: Конфиг auth ещё не записан
        """
        async with self._uow.transaction():
            auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()
            if auth_config_entity is None:
                raise ConfigMissingError(domain="auth")

            retention_days = auth_config_entity.snapshot.outbox_event.retention_days
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=retention_days)
            deleted_count = await self._uow.outbox_event_repository.delete_events_sent_before(moment)
            await self._uow.commit()

        logger.info("auth.outbox_events.deleted", count=deleted_count)
