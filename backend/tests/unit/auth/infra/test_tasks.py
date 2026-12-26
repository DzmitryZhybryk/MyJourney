import datetime as dt
from typing import Final

import pytest
from procrastinate import JobContext
from structlog.testing import capture_logs

from app.auth.exceptions import ChallengeExpiryWithoutTimezoneError
from app.auth.infra.tasks import send_verification_email
from app.shared.exceptions import TemporaryError
from app.shared.infra.crypto.fernet import FernetSecretCipher
from app.shared.infra.http.exceptions import ExternalAPIPersistentError, ExternalAPITemporaryError
from tests.fakes import FakeEmailTransport

_FUTURE_EXPIRES_AT: Final[str] = (dt.datetime.now(tz=dt.UTC) + dt.timedelta(hours=1)).isoformat()


async def test_send_verification_email_renders_and_sends(
    job_context: JobContext,
    fake_email_transport: FakeEmailTransport,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Письмо отрендерено и отдано транспорту: получатель — email учётки, код — в html и text."""
    await send_verification_email(
        job_context,
        user_id="user-1",
        email="user@example.com",
        code_ciphertext=secret_cipher.encrypt("123456"),
        expires_at=_FUTURE_EXPIRES_AT,
    )

    assert len(fake_email_transport.sent) == 1
    message = fake_email_transport.sent[0]
    assert message.to == "user@example.com"
    assert message.subject
    assert "123456" in message.html
    assert "123456" in message.text


async def test_send_verification_email_logs_sending_without_personal_data(
    job_context: JobContext,
    fake_email_transport: FakeEmailTransport,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Отправка пишется в лог с user_id; ни адреса, ни кода в строке нет."""
    with capture_logs() as logs:
        await send_verification_email(
            job_context,
            user_id="user-1",
            email="user@example.com",
            code_ciphertext=secret_cipher.encrypt("123456"),
            expires_at=_FUTURE_EXPIRES_AT,
        )

    assert len(fake_email_transport.sent) == 1
    assert logs == [{"event": "auth.verification_email.sent", "user_id": "user-1", "log_level": "info"}]


async def test_send_verification_email_skips_expired_code(
    job_context: JobContext,
    fake_email_transport: FakeEmailTransport,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Код истёк к моменту отправки → письма нет, в логе пропуск с user_id."""
    expired_at = (dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=1)).isoformat()

    with capture_logs() as logs:
        await send_verification_email(
            job_context,
            user_id="user-1",
            email="user@example.com",
            code_ciphertext=secret_cipher.encrypt("123456"),
            expires_at=expired_at,
        )

    assert fake_email_transport.sent == []
    assert logs == [{"event": "auth.verification_email.skipped_expired", "user_id": "user-1", "log_level": "info"}]


async def test_send_verification_email_expires_at_without_timezone_raises_challenge_expiry_without_timezone_error(
    job_context: JobContext,
    fake_email_transport: FakeEmailTransport,
    secret_cipher: FernetSecretCipher,
) -> None:
    """Срок без часового пояса → ``ChallengeExpiryWithoutTimezoneError``, письма нет."""
    naive_expires_at = (dt.datetime.now(tz=dt.UTC) + dt.timedelta(hours=1)).replace(tzinfo=None).isoformat()

    with pytest.raises(ChallengeExpiryWithoutTimezoneError):
        await send_verification_email(
            job_context,
            user_id="user-1",
            email="user@example.com",
            code_ciphertext=secret_cipher.encrypt("123456"),
            expires_at=naive_expires_at,
        )

    assert fake_email_transport.sent == []


async def test_send_verification_email_propagates_temporary_error(
    job_context: JobContext,
    fake_email_transport: FakeEmailTransport,
    secret_cipher: FernetSecretCipher,
) -> None:
    """temporary-ошибка транспорта пробрасывается (не глотается → сработает retry); письмо не отправлено."""
    fake_email_transport.error = ExternalAPITemporaryError(
        method="POST",
        url="https://api.resend.com/emails",
        status=503,
        message="upstream unavailable",
    )

    with pytest.raises(ExternalAPITemporaryError):
        await send_verification_email(
            job_context,
            user_id="user-1",
            email="user@example.com",
            code_ciphertext=secret_cipher.encrypt("123456"),
            expires_at=_FUTURE_EXPIRES_AT,
        )

    assert fake_email_transport.sent == []


@pytest.mark.parametrize(
    ("error", "is_retried"),
    [
        (ExternalAPITemporaryError(method="POST", url="u", status=503, message="m"), True),
        (TemporaryError(), True),
        (ExternalAPIPersistentError(method="POST", url="u", status=400, message="m"), False),
    ],
)
def test_send_verification_email_retries_any_temporary_error(
    job_context: JobContext, error: Exception, is_retried: bool
) -> None:
    """Повтор задачи — на любой временный сбой, а не только HTTP-провайдера; постоянный не повторяется."""
    retry_strategy = send_verification_email.retry_strategy
    assert retry_strategy is not None

    decision = retry_strategy.get_retry_decision(exception=error, job=job_context.job)

    assert (decision is not None) is is_retried


def test_send_verification_email_retries_after_provider_delay(job_context: JobContext) -> None:
    """Провайдер назвал срок — повтор не раньше него, а не по своей короткой паузе."""
    retry_strategy = send_verification_email.retry_strategy
    assert retry_strategy is not None
    error = ExternalAPITemporaryError(
        method="POST", url="u", status=429, message="m", retry_after=dt.timedelta(seconds=60)
    )

    before = dt.datetime.now(tz=dt.UTC)
    decision = retry_strategy.get_retry_decision(exception=error, job=job_context.job)
    after = dt.datetime.now(tz=dt.UTC)

    assert decision is not None
    assert decision.retry_at is not None
    assert before + dt.timedelta(seconds=60) <= decision.retry_at <= after + dt.timedelta(seconds=60)


async def test_send_verification_email_propagates_persistent_error(
    job_context: JobContext,
    fake_email_transport: FakeEmailTransport,
    secret_cipher: FernetSecretCipher,
) -> None:
    """persistent-ошибка транспорта пробрасывается, не глотается (retry по ней не делается); письмо не отправлено."""
    fake_email_transport.error = ExternalAPIPersistentError(
        method="POST",
        url="https://api.resend.com/emails",
        status=400,
        message="bad request",
    )

    with pytest.raises(ExternalAPIPersistentError):
        await send_verification_email(
            job_context,
            user_id="user-1",
            email="user@example.com",
            code_ciphertext=secret_cipher.encrypt("123456"),
            expires_at=_FUTURE_EXPIRES_AT,
        )

    assert fake_email_transport.sent == []
