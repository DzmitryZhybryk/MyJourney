from app.auth.application.ports.event_publisher import AuthEventPublisherPort
from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.auth.application.ports.users_client import CreateUserRequest, UsersClientPort
from app.auth.application.schemas.commands import LoginCommand, RegisterCommand
from app.auth.application.schemas.metadata import ClientMetadata
from app.auth.application.schemas.results import LoginResult, RefreshResult, RegisterResult
from app.auth.application.services.email_verification import EmailVerificationService
from app.auth.application.services.token_issuer import TokenIssuer
from app.auth.domain.entities import AuthSessionEntity, UserCredentialsEntity
from app.auth.domain.value_objects import Password
from app.auth.exceptions import (
    EmailAlreadyExistError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    RefreshTokenWithoutSessionError,
    UsernameAlreadyExistError,
)
from app.shared.infra.crypto import SaltedHasherPort
from app.shared.logging import get_logger
from app.shared.versioned_config import ConfigMissingError

logger = get_logger(__name__)


class AuthService:
    def __init__(
        self,
        *,
        uow: AuthUnitOfWorkPort,
        users_client: UsersClientPort,
        salted_hasher: SaltedHasherPort,
        token_issuer: TokenIssuer,
        email_verification_service: EmailVerificationService,
        event_publisher: AuthEventPublisherPort,
    ) -> None:
        self._uow = uow
        self._users_client = users_client
        self._salted_hasher = salted_hasher
        self._token_issuer = token_issuer
        self._email_verification_service = email_verification_service
        self._event_publisher = event_publisher

    async def register(
        self,
        *,
        command: RegisterCommand,
        client_metadata: ClientMetadata,
    ) -> RegisterResult:
        """
        Регистрирует пользователя.

        Учётные данные, профиль пользователя, сессия с первым refresh-токеном и событие об учётной записи
        сохраняются одной транзакцией; после неё запрашивается код подтверждения email.

        Scenarios:
            - регистрация на странице «Создать аккаунт»

        Args:
            command: Username, email, пароль и согласие на рассылку
            client_metadata: IP/user-agent для аудита refresh-токена

        Returns:
            Пара access + refresh для presentation-слоя

        Raises:
            EmailAlreadyExistError: email уже занят
            UsernameAlreadyExistError: username уже занят
            ConfigMissingError: Конфиг auth ещё не записан
        """
        async with self._uow.transaction():
            auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()
            if auth_config_entity is None:
                raise ConfigMissingError(domain="auth")

            await self._ensure_credentials_unique(email=command.email, username=command.username)
            password = Password(self._salted_hasher.hash(command.password.get_secret_value()))
            user_credentials_entity = UserCredentialsEntity.create(
                email=command.email,
                username=command.username,
                password=password,
            )
            await self._uow.user_credentials_repository.insert_user_credentials(user_credentials_entity)
            await self._uow.flush()
            await self._users_client.create_user(
                CreateUserRequest(
                    user_id=user_credentials_entity.user_id,
                    display_name=command.username,
                    marketing_emails_consent=command.marketing_emails_consent,
                    terms_accepted_at=user_credentials_entity.created_at,
                ),
            )

            auth_session_entity = AuthSessionEntity.create(
                user_id=user_credentials_entity.user_id,
                ttl_days=auth_config_entity.snapshot.refresh_token.ttl_days,
            )
            await self._uow.auth_session_repository.insert_auth_session(auth_session_entity)
            await self._uow.flush()
            refresh_secret, refresh_token_entity = self._token_issuer.issue_refresh_token(
                auth_session_entity=auth_session_entity,
                client_metadata=client_metadata,
            )
            await self._uow.refresh_token_repository.insert_refresh_token(refresh_token_entity)
            await self._event_publisher.bind_to(self._uow.session).publish_account_changed(user_credentials_entity)
            await self._uow.commit()

        # Вне транзакции register'а: own transaction()/commit (atomic-defer письма) — поэтому ПОСЛЕ блока.
        await self._email_verification_service.send_email_verification(user_credentials_entity.user_id)

        token_pair = self._token_issuer.build_token_pair(
            user_credentials_entity=user_credentials_entity,
            refresh_secret=refresh_secret,
            auth_session_entity=auth_session_entity,
        )
        return RegisterResult(token_pair)

    async def _ensure_credentials_unique(self, *, email: str, username: str) -> None:
        """
        Гарантирует, что email и username ещё не заняты другой учётной записью.

        Scenarios:
            - регистрация

        Args:
            email: Email новой учётной записи
            username: Username новой учётной записи

        Raises:
            EmailAlreadyExistError: email уже занят
            UsernameAlreadyExistError: username уже занят
        """
        email_owner_entity = await self._uow.user_credentials_repository.find_user_credentials_by_email(email)
        if email_owner_entity is not None:
            raise EmailAlreadyExistError()

        username_owner_entity = await self._uow.user_credentials_repository.find_user_credentials_by_username(
            username,
        )
        if username_owner_entity is not None:
            raise UsernameAlreadyExistError()

    async def login(self, *, command: LoginCommand, client_metadata: ClientMetadata) -> LoginResult:
        """
        Аутентифицирует пользователя по email/username и паролю.

        Любая ошибка (нет такого пользователя, неверный пароль) превращается
        в один и тот же ``InvalidCredentialsError`` — это не даёт атакующему
        отличить "несуществующий логин" от "неверный пароль" по коду ответа.

        Timing-attack mitigation: если по логину никого не найдено, введённый пароль
        всё равно хешируется — столько же работы, сколько у проверки найденного. Без
        этого юзер-enumeration был бы тривиален по разнице во времени ответа.

        Scenarios:
            - вход

        Args:
            command: Введённые логин и пароль
            client_metadata: IP/user-agent для аудита refresh-токена

        Returns:
            Пара access + refresh для presentation-слоя

        Raises:
            InvalidCredentialsError: Логин не найден или пароль не совпал
            ConfigMissingError: Конфиг auth ещё не записан
        """
        async with self._uow.transaction():
            auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()
            if auth_config_entity is None:
                raise ConfigMissingError(domain="auth")

            user_credentials_entity = await self._uow.user_credentials_repository.find_user_credentials_by_login(
                command.login,
            )
            if user_credentials_entity is None:
                # Результат не нужен: хеш стоит столько же, сколько verify ниже, и ответ по
                # несуществующему логину не приходит заметно быстрее, чем по существующему.
                self._salted_hasher.hash(command.password.get_secret_value())
                raise InvalidCredentialsError()

            if not self._salted_hasher.verify(
                secret=command.password.get_secret_value(),
                hashed=user_credentials_entity.password.hash,
            ):
                raise InvalidCredentialsError()

            auth_session_entity = AuthSessionEntity.create(
                user_id=user_credentials_entity.user_id,
                ttl_days=auth_config_entity.snapshot.refresh_token.ttl_days,
            )
            await self._uow.auth_session_repository.insert_auth_session(auth_session_entity)
            await self._uow.flush()
            refresh_secret, refresh_token_entity = self._token_issuer.issue_refresh_token(
                auth_session_entity=auth_session_entity,
                client_metadata=client_metadata,
            )
            await self._uow.refresh_token_repository.insert_refresh_token(refresh_token_entity)
            await self._uow.commit()

        token_pair = self._token_issuer.build_token_pair(
            user_credentials_entity=user_credentials_entity,
            refresh_secret=refresh_secret,
            auth_session_entity=auth_session_entity,
        )
        return LoginResult(token_pair)

    async def logout(self, refresh_secret: str | None) -> None:
        """
        Завершает сессию, которой принадлежит refresh-токен из cookie, даже уже использованный.

        Идемпотентная операция: отсутствие cookie / неизвестный секрет /
        уже завершённая сессия — все три случая завершаются молча, без ошибки.
        Это позволяет фронту звать /logout без предварительной проверки
        состояния и без боязни race с другим табом.

        Scenarios:
            - выход из аккаунта кнопкой в шапке

        Args:
            refresh_secret: Plaintext-секрет из cookie или ``None``, если cookie не пришла

        Raises:
            RefreshTokenWithoutSessionError: У найденного токена нет сессии
        """
        if refresh_secret is None:
            return

        async with self._uow.transaction():
            token_hash = self._token_issuer.hash_refresh_secret(refresh_secret)
            refresh_token_entity = await self._uow.refresh_token_repository.find_refresh_token_by_hash_for_update(
                token_hash,
            )
            if refresh_token_entity is None:
                return

            auth_session_entity = await self._uow.auth_session_repository.find_auth_session_by_id_for_update(
                refresh_token_entity.session_id,
            )
            if auth_session_entity is None:
                raise RefreshTokenWithoutSessionError()

            if auth_session_entity.is_revoked:
                return

            auth_session_entity.revoke()
            await self._uow.auth_session_repository.update_auth_session_by_id(auth_session_entity)
            await self._uow.commit()

    async def refresh(self, *, refresh_secret: str, client_metadata: ClientMetadata) -> RefreshResult:
        """
        Обменивает refresh-токен на следующий в той же сессии и продлевает сессию.

        Токен одноразовый: повторное предъявление значит, что секрет есть у двоих. Сессия токена
        завершается, другие сессии пользователя остаются; повтор пишется в лог предупреждением.
        Исключение — повтор, который прощает окно из конфига: тот же браузер не получил ответ с новой
        cookie. Он получает ещё один токен той же сессии, уже выданный не трогается.

        Scenarios:
            - восстановление сессии при открытии приложения
            - повтор запроса, получившего 401 из-за истёкшего access-токена
            - новый access-токен после подтверждения email

        Args:
            refresh_secret: Plaintext-секрет из cookie
            client_metadata: IP/user-agent для аудита нового refresh-токена

        Returns:
            Новая пара access + refresh

        Raises:
            InvalidRefreshTokenError: Секрет не найден / уже использован / сессия завершена или истекла /
                связанный аккаунт не существует
            RefreshTokenWithoutSessionError: У найденного токена нет сессии
            ConfigMissingError: Конфиг auth ещё не записан
        """
        async with self._uow.transaction():
            auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()
            if auth_config_entity is None:
                raise ConfigMissingError(domain="auth")

            token_hash = self._token_issuer.hash_refresh_secret(refresh_secret)
            refresh_token_entity = await self._uow.refresh_token_repository.find_refresh_token_by_hash_for_update(
                token_hash,
            )
            if refresh_token_entity is None:
                raise InvalidRefreshTokenError()

            auth_session_entity = await self._uow.auth_session_repository.find_auth_session_by_id_for_update(
                refresh_token_entity.session_id,
            )
            if auth_session_entity is None:
                raise RefreshTokenWithoutSessionError()

            is_replay = refresh_token_entity.is_used
            if is_replay:
                last_used_refresh_token_entity = (
                    await self._uow.refresh_token_repository.find_last_used_refresh_token_by_session_id(
                        auth_session_entity.session_id,
                    )
                )
                is_replay_forgiven = (
                    refresh_token_entity.is_replay_forgivable(
                        user_agent=client_metadata.user_agent,
                        reuse_window_seconds=auth_config_entity.snapshot.refresh_token.reuse_window_seconds,
                        last_used_refresh_token_entity=last_used_refresh_token_entity,
                    )
                    and not auth_session_entity.is_revoked
                    and not auth_session_entity.is_expired
                )
                if not is_replay_forgiven:
                    logger.warning(
                        "auth.refresh_token.reused",
                        session_id=auth_session_entity.session_id,
                        seconds_since_used=refresh_token_entity.seconds_since_used,
                        ip_address_matches=refresh_token_entity.ip_address == client_metadata.ip_address,
                        user_agent_matches=refresh_token_entity.user_agent == client_metadata.user_agent,
                        session_was_live=not auth_session_entity.is_revoked and not auth_session_entity.is_expired,
                    )
                    auth_session_entity.revoke()
                    await self._uow.auth_session_repository.update_auth_session_by_id(auth_session_entity)
                    await self._uow.commit()
                    raise InvalidRefreshTokenError()

            if auth_session_entity.is_revoked or auth_session_entity.is_expired:
                raise InvalidRefreshTokenError()

            user_credentials_entity = await self._uow.user_credentials_repository.find_user_credentials_by_user_id(
                auth_session_entity.user_id,
            )
            if user_credentials_entity is None:
                raise InvalidRefreshTokenError()

            if is_replay:
                logger.info(
                    "auth.refresh_token.reuse_forgiven",
                    session_id=auth_session_entity.session_id,
                    seconds_since_used=refresh_token_entity.seconds_since_used,
                    ip_address_matches=refresh_token_entity.ip_address == client_metadata.ip_address,
                )
            else:
                refresh_token_entity.mark_used()
                await self._uow.refresh_token_repository.update_refresh_token_by_id(refresh_token_entity)

            auth_session_entity.prolong(auth_config_entity.snapshot.refresh_token.ttl_days)
            await self._uow.auth_session_repository.update_auth_session_by_id(auth_session_entity)

            new_refresh_secret, new_refresh_token_entity = self._token_issuer.issue_refresh_token(
                auth_session_entity=auth_session_entity,
                client_metadata=client_metadata,
            )
            await self._uow.refresh_token_repository.insert_refresh_token(new_refresh_token_entity)
            await self._uow.commit()

        token_pair = self._token_issuer.build_token_pair(
            user_credentials_entity=user_credentials_entity,
            refresh_secret=new_refresh_secret,
            auth_session_entity=auth_session_entity,
        )
        return RefreshResult(token_pair)
