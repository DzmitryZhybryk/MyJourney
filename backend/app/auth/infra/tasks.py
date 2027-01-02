"""
Procrastinate-таски домена auth.

Локальный ``auth_blueprint`` коллекционирует декларации tasks этого домена
без зависимости от конкретного App-инстанса. Composition root собирает
blueprint'ы всех доменов и передаёт их в ``ProcrastinateComponent``,
который через ``add_tasks_from`` подключает их к App-инстансу.

Зависимости-ресурсы (пулы, клиенты) таска достаёт из реестра компонентов воркера — он лежит в
``context.additional_context`` под ``WORKER_REGISTRY_KEY`` — а не через module-level
синглтоны: воркер и API-процесс собирают registry по-разному. Stateless-объекты (шифратор)
берутся из своих ``@cache``-фабрик, как и в API-процессе.
"""

import datetime as dt

from procrastinate import Blueprint, JobContext, RetryStrategy

from app.auth.application.ports.tasks import SEND_VERIFICATION_EMAIL_TASK
from app.auth.application.services.cleanup import CleanupService
from app.auth.exceptions import ChallengeExpiryWithoutTimezoneError
from app.auth.infra.challenge_code_cipher import get_challenge_code_cipher
from app.auth.infra.email_renderer import render_verification_email
from app.auth.infra.uow import AuthUnitOfWork
from app.shared.exceptions import TemporaryError
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.email import EmailTransportPort
from app.shared.infra.procrastinate.component import WORKER_REGISTRY_KEY
from app.shared.infra.procrastinate.retry import RetryAfterStrategy
from app.shared.logging import get_logger

auth_blueprint = Blueprint()

logger = get_logger(__name__)


@auth_blueprint.task(
    name=SEND_VERIFICATION_EMAIL_TASK,
    pass_context=True,
    retry=RetryAfterStrategy(
        max_attempts=3,
        wait=10,
        exponential_wait=2,
        retry_exceptions={TemporaryError},
    ),
)
async def send_verification_email(
    context: JobContext,
    *,
    user_id: str,
    email: str,
    code_ciphertext: str,
    expires_at: str,
) -> None:
    """
    Отправляет письмо с одноразовым кодом подтверждения email.

    Временный сбой провайдера (``TemporaryError``) повторяется: до 3 повторов, экспоненциальный backoff
    от 10 сек; если провайдер назвал срок (до 5 мин) — через него. Постоянный падает сразу.
    Если к моменту отправки код истёк (повторы растянули доставку), письмо не уходит: вводить
    такой код бессмысленно.

    Scenarios:
        - фоновая отправка письма с кодом: после регистрации и по кнопке в диалоге «Подтвердите email»

    Args:
        context: Procrastinate JobContext с реестром компонентов воркера в
            ``additional_context``; из реестра берётся ``EmailTransportPort``
        user_id: ID пользователя; используется только для лога и lock'а
            (lock задаётся при defer'е в сервисе, не здесь)
        email: Адрес получателя; в лог не пишется
        code_ciphertext: Шифротекст кода; расшифровывается здесь, в аргументах задачи кода в открытом виде нет
        expires_at: Срок действия кода, ISO-8601 с часовым поясом; без пояса —
            ``ChallengeExpiryWithoutTimezoneError``
    """
    expiry = dt.datetime.fromisoformat(expires_at)
    if expiry.tzinfo is None:
        raise ChallengeExpiryWithoutTimezoneError(expires_at=expires_at)

    if expiry <= dt.datetime.now(tz=dt.UTC):
        logger.info("auth.verification_email.skipped_expired", user_id=user_id)
        return

    registry: ComponentRegistry = context.additional_context[WORKER_REGISTRY_KEY]
    transport = registry.get(EmailTransportPort)
    code = get_challenge_code_cipher().decrypt(code_ciphertext)
    message = render_verification_email(email=email, code=code)
    await transport.send(message)
    logger.info("auth.verification_email.sent", user_id=user_id)


@auth_blueprint.periodic(cron="0 3 * * *")
@auth_blueprint.task(
    name="auth.delete_expired_sessions",
    pass_context=True,
    retry=RetryStrategy(max_attempts=3, wait=10, exponential_wait=2),
)
async def delete_expired_sessions(context: JobContext, *, timestamp: int) -> None:
    """
    Каждую ночь удаляет старые сессии и refresh-токены, срок которых давно истёк.

    Если не получилось, пробует ещё до 3 раз с растущей паузой, начиная с 10 секунд. Повторять безопасно:
    удалённое второй раз не удалится.

    Scenarios:
        - ночная чистка истёкших сессий

    Args:
        context: Procrastinate JobContext с реестром компонентов воркера в ``additional_context``
        timestamp: Момент запуска по расписанию; procrastinate передаёт его каждой периодической задаче
    """
    registry: ComponentRegistry = context.additional_context[WORKER_REGISTRY_KEY]
    async with registry.get(SessionMaker)() as session:
        cleanup_service = CleanupService(AuthUnitOfWork(session))
        await cleanup_service.delete_expired_sessions()


@auth_blueprint.periodic(cron="0 3 * * *")
@auth_blueprint.task(
    name="auth.delete_expired_challenges",
    pass_context=True,
    retry=RetryStrategy(max_attempts=3, wait=10, exponential_wait=2),
)
async def delete_expired_challenges(context: JobContext, *, timestamp: int) -> None:
    """
    Каждую ночь удаляет старые коды подтверждения, срок которых давно истёк.

    Если не получилось, пробует ещё до 3 раз с растущей паузой, начиная с 10 секунд. Повторять безопасно:
    удалённое второй раз не удалится.

    Scenarios:
        - ночная чистка истёкших кодов

    Args:
        context: Procrastinate JobContext с реестром компонентов воркера в ``additional_context``
        timestamp: Момент запуска по расписанию; procrastinate передаёт его каждой периодической задаче
    """
    registry: ComponentRegistry = context.additional_context[WORKER_REGISTRY_KEY]
    async with registry.get(SessionMaker)() as session:
        cleanup_service = CleanupService(AuthUnitOfWork(session))
        await cleanup_service.delete_expired_challenges()


@auth_blueprint.periodic(cron="0 3 * * *")
@auth_blueprint.task(
    name="auth.delete_sent_outbox_events",
    pass_context=True,
    retry=RetryStrategy(max_attempts=3, wait=10, exponential_wait=2),
)
async def delete_sent_outbox_events(context: JobContext, *, timestamp: int) -> None:
    """
    Каждую ночь удаляет старые события, которые уже отправлены другим модулям.

    Если не получилось, пробует ещё до 3 раз с растущей паузой, начиная с 10 секунд. Повторять безопасно:
    удалённое второй раз не удалится.

    Scenarios:
        - ночная чистка отправленных событий

    Args:
        context: Procrastinate JobContext с реестром компонентов воркера в ``additional_context``
        timestamp: Момент запуска по расписанию; procrastinate передаёт его каждой периодической задаче
    """
    registry: ComponentRegistry = context.additional_context[WORKER_REGISTRY_KEY]
    async with registry.get(SessionMaker)() as session:
        cleanup_service = CleanupService(AuthUnitOfWork(session))
        await cleanup_service.delete_sent_outbox_events()
