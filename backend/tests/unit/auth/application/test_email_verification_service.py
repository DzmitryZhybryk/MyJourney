import datetime as dt
import math
from typing import Final
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.auth.application.ports.tasks import SEND_VERIFICATION_EMAIL_TASK
from app.auth.application.schemas.commands import VerifyEmailCommand
from app.auth.application.services.email_verification import EmailVerificationService
from app.auth.domain.enums import ChallengeTypeEnum
from app.auth.domain.value_objects import AuthConfigSnapshot
from app.auth.exceptions import (
    AccountNotFoundError,
    ChallengeAttemptsExceededError,
    ChallengeExpiredError,
    ChallengeNotFoundError,
    ChallengeResendCooldownError,
    EmailAlreadyVerifiedError,
    VerificationCodeInvalidError,
)
from app.shared.events import AccountChangedEvent
from app.shared.infra.crypto.fernet import FernetSecretCipher
from app.shared.versioned_config import ConfigMissingError
from tests.builders import (
    ADMIN_ID,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_challenge,
    make_user_credentials,
)
from tests.fakes import (
    FakeAuthConfigRepository,
    FakeAuthUnitOfWork,
    FakeChallengeRepository,
    FakeEventPublisher,
    FakeTaskBus,
    FakeUserCredentialsRepository,
)

_VERIFICATION_CODE_LENGTH: Final[int] = 6
_CLOCK_MARGIN: Final[dt.timedelta] = dt.timedelta(seconds=5)


# --- send_email_verification -----------------------------------------------


async def test_send_email_verification_creates_challenge_and_defers_email_atomically(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_task_bus: FakeTaskBus,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Challenge с шифротекстом кода и задача письма с самим кодом ставятся в сессии UoW одним коммитом."""
    user_credentials_entity = make_user_credentials(email="neo@example.com", email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    assert len(fake_challenge_repository.challenges) == 1
    challenge_entity = fake_challenge_repository.challenges[0]
    assert challenge_entity.user_id == user_credentials_entity.user_id
    assert challenge_entity.challenge_type is ChallengeTypeEnum.EMAIL_VERIFICATION

    assert len(fake_task_bus.bound.deferred) == 1
    deferred = fake_task_bus.bound.deferred[0]
    assert deferred.task_name == SEND_VERIFICATION_EMAIL_TASK
    assert deferred.lock == f"email_verification:user:{user_credentials_entity.user_id}"
    assert deferred.kwargs["email"] == "neo@example.com"
    assert deferred.kwargs["user_id"] == str(user_credentials_entity.user_id)

    assert deferred.kwargs["code_ciphertext"] == challenge_entity.code_ciphertext
    assert deferred.kwargs["expires_at"] == challenge_entity.expires_at.isoformat()
    code = secret_cipher.decrypt(challenge_entity.code_ciphertext)
    assert code.isdigit()
    assert len(code) == _VERIFICATION_CODE_LENGTH

    assert fake_task_bus.bound_session is fake_auth_uow.session
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_send_email_verification_new_code_lives_ttl_of_latest_config(
    email_verification_service: EmailVerificationService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Новый код живёт столько минут, сколько задано в последней версии конфига."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(version=2, snapshot=make_auth_config_snapshot(ttl_minutes=20), created_by=ADMIN_ID)
    )
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    sent_after = dt.datetime.now(tz=dt.UTC)

    await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    sent_before = dt.datetime.now(tz=dt.UTC)
    ttl = dt.timedelta(minutes=20)
    assert sent_after + ttl <= fake_challenge_repository.challenges[0].expires_at <= sent_before + ttl


async def test_send_email_verification_new_code_returns_cooldown_of_latest_config(
    email_verification_service: EmailVerificationService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
) -> None:
    """Сразу после отправки следующая разрешена через всю паузу из последней версии конфига."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2,
            snapshot=make_auth_config_snapshot(resend_cooldown_seconds=90),
            created_by=ADMIN_ID,
        )
    )
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    result = await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    assert result.resend_after_seconds == 90


async def test_send_email_verification_no_config_raises_config_missing(
    email_verification_service: EmailVerificationService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_task_bus: FakeTaskBus,
) -> None:
    """Без конфига правила кода неизвестны → ``ConfigMissingError``; ни challenge, ни письма, ни коммита."""
    fake_auth_config_repository.versions.clear()
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    with pytest.raises(ConfigMissingError):
        await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    assert fake_challenge_repository.challenges == []
    assert fake_task_bus.bound.deferred == []
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_send_email_verification_unknown_user_raises_account_not_found(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_challenge_repository: FakeChallengeRepository,
    fake_task_bus: FakeTaskBus,
) -> None:
    """Нет учётной записи → ``AccountNotFoundError``; ни challenge, ни письма, ни коммита."""
    with pytest.raises(AccountNotFoundError):
        await email_verification_service.send_email_verification(uuid4())

    assert fake_challenge_repository.challenges == []
    assert fake_task_bus.bound.deferred == []
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_send_email_verification_verified_email_raises_email_already_verified(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Email уже подтверждён → ``EmailAlreadyVerifiedError``; ни challenge, ни коммита."""
    user_credentials_entity = make_user_credentials(email_verified_at=dt.datetime.now(tz=dt.UTC))
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    with pytest.raises(EmailAlreadyVerifiedError):
        await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    assert fake_challenge_repository.challenges == []
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_send_email_verification_within_cooldown_raises_resend_cooldown(
    email_verification_service: EmailVerificationService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Код отправлен чуть меньше паузы назад → ``ChallengeResendCooldownError``; ни нового challenge, ни коммита."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    cooldown = dt.timedelta(seconds=auth_config_snapshot.email_verification.resend_cooldown_seconds)
    existing = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        last_sent_at=dt.datetime.now(tz=dt.UTC) - cooldown + _CLOCK_MARGIN,
    )
    await fake_challenge_repository.insert_challenge(existing)

    with pytest.raises(ChallengeResendCooldownError):
        await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    [stored_challenge] = fake_challenge_repository.challenges
    assert stored_challenge.used_at is None
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_send_email_verification_live_code_resends_it_and_extends_expiry(
    email_verification_service: EmailVerificationService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_task_bus: FakeTaskBus,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Живой код с последней попыткой после паузы уходит тот же, срок и пауза отсчитываются заново, нового нет."""
    email_verification_rules = auth_config_snapshot.email_verification
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    now = dt.datetime.now(tz=dt.UTC)
    previous = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        attempts=email_verification_rules.max_attempts - 1,
        code_ciphertext=secret_cipher.encrypt("123456"),
        last_sent_at=now - dt.timedelta(seconds=email_verification_rules.resend_cooldown_seconds) - _CLOCK_MARGIN,
        expires_at=now + dt.timedelta(minutes=1),
    )
    await fake_challenge_repository.insert_challenge(previous)

    result = await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    assert result.resend_after_seconds == email_verification_rules.resend_cooldown_seconds
    [stored_challenge] = fake_challenge_repository.challenges
    assert stored_challenge.challenge_id == previous.challenge_id
    assert stored_challenge.used_at is None
    assert stored_challenge.last_sent_at >= now
    assert stored_challenge.expires_at == (
        stored_challenge.last_sent_at + dt.timedelta(minutes=email_verification_rules.ttl_minutes)
    )
    deferred = fake_task_bus.bound.deferred[0]
    assert secret_cipher.decrypt(deferred.kwargs["code_ciphertext"]) == "123456"
    assert deferred.kwargs["expires_at"] == stored_challenge.expires_at.isoformat()
    fake_auth_uow.commit_mock.assert_awaited_once()


@pytest.mark.parametrize("attempts", [0, 5])
async def test_send_email_verification_expired_code_issues_new_code(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_task_bus: FakeTaskBus,
    attempts: int,
) -> None:
    """Истёкший код (с попытками или без) гасится, в письмо уходит новый."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    now = dt.datetime.now(tz=dt.UTC)
    previous = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        attempts=attempts,
        last_sent_at=now - dt.timedelta(minutes=20),
        expires_at=now - dt.timedelta(minutes=5),
    )
    await fake_challenge_repository.insert_challenge(previous)

    await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    stored_previous, issued = fake_challenge_repository.challenges
    assert stored_previous.challenge_id == previous.challenge_id
    assert stored_previous.used_at is not None
    assert issued.used_at is None
    assert fake_task_bus.bound.deferred[0].kwargs["code_ciphertext"] == issued.code_ciphertext
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_send_email_verification_exhausted_live_code_raises_attempts_exceeded(
    email_verification_service: EmailVerificationService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_task_bus: FakeTaskBus,
) -> None:
    """Живой код исчерпан → ``ChallengeAttemptsExceededError`` с секундами до его истечения; ни письма, ни коммита."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    now = dt.datetime.now(tz=dt.UTC)
    expires_at = now + dt.timedelta(seconds=300)
    previous = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        attempts=auth_config_snapshot.email_verification.max_attempts,
        last_sent_at=now - dt.timedelta(seconds=120),
        expires_at=expires_at,
    )
    await fake_challenge_repository.insert_challenge(previous)

    with pytest.raises(ChallengeAttemptsExceededError) as exc_info:
        await email_verification_service.send_email_verification(user_credentials_entity.user_id)

    checked_at = dt.datetime.now(tz=dt.UTC)
    details = exc_info.value.details
    assert details is not None
    assert details.keys() == {"retry_after_seconds"}
    assert math.ceil((expires_at - checked_at).total_seconds()) <= details["retry_after_seconds"] <= 300
    [stored_challenge] = fake_challenge_repository.challenges
    assert stored_challenge.expires_at == expires_at
    assert fake_task_bus.bound.deferred == []
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_send_email_verification_exhausted_code_within_cooldown_raises_attempts_exceeded(
    email_verification_service: EmailVerificationService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
) -> None:
    """Исчерпанный код внутри паузы → «попытки исчерпаны» со временем, а не «подождите»."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    previous = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        attempts=auth_config_snapshot.email_verification.max_attempts,
        last_sent_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=10),
    )
    await fake_challenge_repository.insert_challenge(previous)

    with pytest.raises(ChallengeAttemptsExceededError):
        await email_verification_service.send_email_verification(user_credentials_entity.user_id)


# --- verify_email -----------------------------------------------------------


async def test_verify_email_correct_code_marks_email_verified(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Верный код подтверждает email и закрывает challenge; учётка прочитана под блокировкой, коммит."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        code_ciphertext=secret_cipher.encrypt("123456"),
    )
    await fake_challenge_repository.insert_challenge(challenge_entity)

    await email_verification_service.verify_email(
        user_id=user_credentials_entity.user_id,
        command=VerifyEmailCommand(code=SecretStr("123456")),
    )

    assert fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id].is_email_verified
    [stored_challenge] = fake_challenge_repository.challenges
    assert stored_challenge.used_at is not None
    assert fake_user_credentials_repository.locked_user_ids == [user_credentials_entity.user_id]
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_verify_email_publishes_account_changed_with_verified_state_and_next_version(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_event_publisher: FakeEventPublisher,
    secret_cipher: FernetSecretCipher,
) -> None:
    """В сессии UoW публикуется снимок учётной записи с датой подтверждения и версией на единицу выше."""
    user_credentials_entity = make_user_credentials(email_verified_at=None, version=2)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    await fake_challenge_repository.insert_challenge(
        make_challenge(
            user_id=user_credentials_entity.user_id,
            used_at=None,
            code_ciphertext=secret_cipher.encrypt("123456"),
        ),
    )

    await email_verification_service.verify_email(
        user_id=user_credentials_entity.user_id,
        command=VerifyEmailCommand(code=SecretStr("123456")),
    )

    stored_credentials = fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id]
    assert stored_credentials.email_verified_at is not None
    assert fake_event_publisher.bound_session is fake_auth_uow.session
    assert fake_event_publisher.bound.published == [
        AccountChangedEvent(
            user_id=user_credentials_entity.user_id,
            email=user_credentials_entity.email,
            username=user_credentials_entity.username,
            role=user_credentials_entity.role.value,
            plan=user_credentials_entity.plan.value,
            email_verified_at=stored_credentials.email_verified_at,
            registered_at=user_credentials_entity.created_at,
            deleted_at=None,
            version=3,
        ),
    ]


async def test_verify_email_signals_token_stale_to_verified_user(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_task_bus: FakeTaskBus,
    secret_cipher: FernetSecretCipher,
) -> None:
    """В сессии UoW ставится один сигнал «токен устарел» в канал пользователя, подтвердившего email."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    await fake_challenge_repository.insert_challenge(
        make_challenge(
            user_id=user_credentials_entity.user_id,
            used_at=None,
            code_ciphertext=secret_cipher.encrypt("123456"),
        ),
    )

    await email_verification_service.verify_email(
        user_id=user_credentials_entity.user_id,
        command=VerifyEmailCommand(code=SecretStr("123456")),
    )

    assert fake_task_bus.bound_session is fake_auth_uow.session
    assert [deferred.kwargs for deferred in fake_task_bus.bound.deferred] == [
        {"channel": f"signals:#{user_credentials_entity.user_id}", "data": {"type": "auth.token_stale"}},
    ]


async def test_verify_email_wrong_code_publishes_nothing(
    email_verification_service: EmailVerificationService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_event_publisher: FakeEventPublisher,
    fake_task_bus: FakeTaskBus,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Неверный код не меняет учётную запись, поэтому нет ни события, ни сигнала вкладкам."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    await fake_challenge_repository.insert_challenge(
        make_challenge(
            user_id=user_credentials_entity.user_id,
            used_at=None,
            code_ciphertext=secret_cipher.encrypt("123456"),
        ),
    )

    with pytest.raises(VerificationCodeInvalidError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("000000")),
        )

    assert fake_event_publisher.bound.published == []
    assert fake_task_bus.bound.deferred == []


async def test_verify_email_wrong_code_counts_attempt_and_raises_code_invalid(
    email_verification_service: EmailVerificationService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Неверный код на последней попытке: попытка списана и закоммичена, ``VerificationCodeInvalidError``."""
    max_attempts = auth_config_snapshot.email_verification.max_attempts
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        attempts=max_attempts - 1,
        code_ciphertext=secret_cipher.encrypt("123456"),
    )
    await fake_challenge_repository.insert_challenge(challenge_entity)

    with pytest.raises(VerificationCodeInvalidError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("000000")),
        )

    [stored_challenge] = fake_challenge_repository.challenges
    assert stored_challenge.attempts == max_attempts
    assert not fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id].is_email_verified
    fake_auth_uow.commit_mock.assert_awaited_once()


async def test_verify_email_unknown_user_raises_account_not_found(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
) -> None:
    """Нет учётной записи → ``AccountNotFoundError``, без коммита."""
    with pytest.raises(AccountNotFoundError):
        await email_verification_service.verify_email(
            user_id=uuid4(), command=VerifyEmailCommand(code=SecretStr("123456"))
        )

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_verify_email_verified_email_raises_email_already_verified(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
) -> None:
    """Email уже подтверждён → ``EmailAlreadyVerifiedError``, без коммита."""
    user_credentials_entity = make_user_credentials(email_verified_at=dt.datetime.now(tz=dt.UTC))
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    with pytest.raises(EmailAlreadyVerifiedError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("123456")),
        )

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_verify_email_without_active_challenge_raises_challenge_not_found(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
) -> None:
    """Активного challenge нет → ``ChallengeNotFoundError``, без коммита."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)

    with pytest.raises(ChallengeNotFoundError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("123456")),
        )

    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_verify_email_attempts_limit_of_latest_config_raises_attempts_exceeded(
    email_verification_service: EmailVerificationService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Сниженный в последней версии лимит действует сразу — и для кода, отправленного до правки."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(version=2, snapshot=make_auth_config_snapshot(max_attempts=3), created_by=ADMIN_ID)
    )
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    await fake_challenge_repository.insert_challenge(
        make_challenge(
            user_id=user_credentials_entity.user_id,
            used_at=None,
            attempts=3,
            code_ciphertext=secret_cipher.encrypt("123456"),
        ),
    )

    with pytest.raises(ChallengeAttemptsExceededError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("123456")),
        )

    assert not fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id].is_email_verified


async def test_verify_email_no_config_raises_config_missing(
    email_verification_service: EmailVerificationService,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Без конфига лимит попыток неизвестен → ``ConfigMissingError``; верный код не подтверждает email."""
    fake_auth_config_repository.versions.clear()
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    await fake_challenge_repository.insert_challenge(
        make_challenge(
            user_id=user_credentials_entity.user_id,
            used_at=None,
            code_ciphertext=secret_cipher.encrypt("123456"),
        ),
    )

    with pytest.raises(ConfigMissingError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("123456")),
        )

    assert not fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id].is_email_verified
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_verify_email_exhausted_attempts_raises_attempts_exceeded(
    email_verification_service: EmailVerificationService,
    auth_config_snapshot: AuthConfigSnapshot,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Лимит исчерпан → ``ChallengeAttemptsExceededError`` с секундами до нового кода ещё до сверки, без коммита."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    expires_at = dt.datetime.now(tz=dt.UTC) + dt.timedelta(seconds=420)
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        attempts=auth_config_snapshot.email_verification.max_attempts,
        code_ciphertext=secret_cipher.encrypt("123456"),
        expires_at=expires_at,
    )
    await fake_challenge_repository.insert_challenge(challenge_entity)

    with pytest.raises(ChallengeAttemptsExceededError) as exc_info:
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("123456")),
        )

    checked_at = dt.datetime.now(tz=dt.UTC)
    details = exc_info.value.details
    assert details is not None
    assert details.keys() == {"retry_after_seconds"}
    assert math.ceil((expires_at - checked_at).total_seconds()) <= details["retry_after_seconds"] <= 420
    fake_auth_uow.commit_mock.assert_not_awaited()


async def test_verify_email_non_ascii_digits_count_as_wrong_code(
    email_verification_service: EmailVerificationService,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Не-ASCII цифры — обычный неверный код (попытка списана), а не падение сравнения."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        code_ciphertext=secret_cipher.encrypt("123456"),
    )
    await fake_challenge_repository.insert_challenge(challenge_entity)

    with pytest.raises(VerificationCodeInvalidError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("١٢٣٤٥٦")),
        )

    [stored_challenge] = fake_challenge_repository.challenges
    assert stored_challenge.attempts == 1


async def test_verify_email_expired_challenge_raises_challenge_expired(
    email_verification_service: EmailVerificationService,
    fake_auth_uow: FakeAuthUnitOfWork,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Срок challenge истёк → ``ChallengeExpiredError``, без коммита."""
    user_credentials_entity = make_user_credentials(email_verified_at=None)
    await fake_user_credentials_repository.insert_user_credentials(user_credentials_entity)
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id,
        used_at=None,
        expires_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=1),
        code_ciphertext=secret_cipher.encrypt("123456"),
    )
    await fake_challenge_repository.insert_challenge(challenge_entity)

    with pytest.raises(ChallengeExpiredError):
        await email_verification_service.verify_email(
            user_id=user_credentials_entity.user_id,
            command=VerifyEmailCommand(code=SecretStr("123456")),
        )

    fake_auth_uow.commit_mock.assert_not_awaited()
