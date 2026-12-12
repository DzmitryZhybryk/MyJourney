import datetime as dt
import math
from collections.abc import Callable
from typing import Final
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.auth.domain.value_objects import AuthConfigSnapshot
from app.shared.infra.crypto.fernet import FernetSecretCipher
from tests.builders import make_challenge, make_user_credentials
from tests.fakes import (
    FakeChallengeRepository,
    FakeTaskBus,
    FakeUserCredentialsRepository,
)

_SEND_VERIFICATION_URL: Final[str] = "/v1/auth/email/send-verification/"
_VERIFY_URL: Final[str] = "/v1/auth/email/verify/"


# --- send-verification -------------------------------------------------------


async def test_send_verification_returns_202_and_defers_email(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_task_bus: FakeTaskBus,
    auth_config_snapshot: AuthConfigSnapshot,
    mint_access_token: Callable[..., str],
) -> None:
    """Неподтверждённая учётка → 202 с паузой до следующей отправки, таска на письмо поставлена в очередь."""
    user_credentials_entity = make_user_credentials()
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(_SEND_VERIFICATION_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 202
    assert response.json() == {
        "resendAfterSeconds": auth_config_snapshot.email_verification.resend_cooldown_seconds,
    }
    assert len(fake_task_bus.bound.deferred) == 1


async def test_send_verification_without_token_returns_401(client: AsyncClient) -> None:
    """Без ``Authorization`` → 401 ``auth.invalid_access_token``."""
    response = await client.post(_SEND_VERIFICATION_URL)

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_access_token"


async def test_send_verification_malformed_bearer_returns_401(client: AsyncClient) -> None:
    """Битый Bearer-токен → 401 ``auth.invalid_access_token``."""
    response = await client.post(_SEND_VERIFICATION_URL, headers={"Authorization": "Bearer not-a-jwt"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_access_token"


async def test_send_verification_unknown_user_returns_401(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """Токен без учётки в БД → 401 ``auth.account_not_found``."""
    token = mint_access_token(user_id=uuid4())

    response = await client.post(_SEND_VERIFICATION_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.account_not_found"


async def test_send_verification_already_verified_returns_409(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    mint_access_token: Callable[..., str],
    past: dt.datetime,
) -> None:
    """Email уже подтверждён → 409 ``auth.email_already_verified``."""
    user_credentials_entity = make_user_credentials(email_verified_at=past)
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(_SEND_VERIFICATION_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 409
    assert response.json()["code"] == "auth.email_already_verified"


async def test_send_verification_within_cooldown_returns_429_with_retry_after(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    auth_config_snapshot: AuthConfigSnapshot,
    mint_access_token: Callable[..., str],
) -> None:
    """Код отправлен 10 с назад → 429 ``auth.challenge_resend_cooldown`` с остатком паузы в ``details``."""
    user_credentials_entity = make_user_credentials()
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    last_sent_at = dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=10)
    fake_challenge_repository.challenges.append(
        make_challenge(user_id=user_credentials_entity.user_id, last_sent_at=last_sent_at)
    )
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(_SEND_VERIFICATION_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "auth.challenge_resend_cooldown"
    checked_at = dt.datetime.now(tz=dt.UTC)
    cooldown_seconds = auth_config_snapshot.email_verification.resend_cooldown_seconds
    resend_allowed_at = last_sent_at + dt.timedelta(seconds=cooldown_seconds)
    assert body["details"].keys() == {"retry_after_seconds"}
    seconds = body["details"]["retry_after_seconds"]
    assert math.ceil((resend_allowed_at - checked_at).total_seconds()) <= seconds <= cooldown_seconds - 10


async def test_send_verification_exhausted_live_code_returns_429_with_retry_after(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    auth_config_snapshot: AuthConfigSnapshot,
    mint_access_token: Callable[..., str],
) -> None:
    """Исчерпанный живой код → 429 ``auth.challenge_attempts_exceeded`` с секундами в ``details``."""
    user_credentials_entity = make_user_credentials()
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    expires_at = dt.datetime.now(tz=dt.UTC) + dt.timedelta(seconds=300)
    fake_challenge_repository.challenges.append(
        make_challenge(
            user_id=user_credentials_entity.user_id,
            attempts=auth_config_snapshot.email_verification.max_attempts,
            expires_at=expires_at,
        )
    )
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(_SEND_VERIFICATION_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "auth.challenge_attempts_exceeded"
    checked_at = dt.datetime.now(tz=dt.UTC)
    assert body["details"].keys() == {"retry_after_seconds"}
    seconds = body["details"]["retry_after_seconds"]
    assert math.ceil((expires_at - checked_at).total_seconds()) <= seconds <= 300


# --- verify ------------------------------------------------------------------


@pytest.mark.parametrize("submitted_code", ["123456", " 123456 "])
async def test_verify_valid_code_returns_204_and_marks_verified(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
    mint_access_token: Callable[..., str],
    submitted_code: str,
) -> None:
    """Верный код (в т.ч. с пробелами по краям) → 204, email подтверждён, challenge использован."""
    user_credentials_entity = make_user_credentials()
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id, code_ciphertext=secret_cipher.encrypt("123456")
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    fake_challenge_repository.challenges.append(challenge_entity)
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": submitted_code},
    )

    assert response.status_code == 204
    assert user_credentials_entity.is_email_verified
    assert challenge_entity.used_at is not None


@pytest.mark.parametrize("wrong_code", ["000000", "١٢٣٤٥٦"])
async def test_verify_wrong_code_returns_400_and_increments_attempts(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
    mint_access_token: Callable[..., str],
    wrong_code: str,
) -> None:
    """Неверный код (в т.ч. не-ASCII цифрами) → 400 ``auth.verification_code_invalid``, попытка +1."""
    user_credentials_entity = make_user_credentials()
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id, code_ciphertext=secret_cipher.encrypt("123456")
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    fake_challenge_repository.challenges.append(challenge_entity)
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": wrong_code},
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "auth.verification_code_invalid"
    assert body["details"] == {"field": "code"}
    assert challenge_entity.attempts == 1


async def test_verify_unknown_user_returns_401(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """Токен без учётки в БД → 401 ``auth.account_not_found``."""
    token = mint_access_token(user_id=uuid4())

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": "123456"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "auth.account_not_found"


async def test_verify_no_active_challenge_returns_404(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    mint_access_token: Callable[..., str],
) -> None:
    """Нет активного challenge → 404 ``auth.challenge_not_found``."""
    user_credentials_entity = make_user_credentials()
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": "123456"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "auth.challenge_not_found"


async def test_verify_already_verified_returns_409(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    mint_access_token: Callable[..., str],
    past: dt.datetime,
) -> None:
    """Email уже подтверждён → 409 ``auth.email_already_verified``."""
    user_credentials_entity = make_user_credentials(email_verified_at=past)
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": "123456"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "auth.email_already_verified"


async def test_verify_expired_challenge_returns_410(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
    mint_access_token: Callable[..., str],
    past: dt.datetime,
) -> None:
    """Challenge истёк → 410 ``auth.challenge_expired``."""
    code = "123456"
    user_credentials_entity = make_user_credentials()
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id,
        code_ciphertext=secret_cipher.encrypt(code),
        expires_at=past,
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    fake_challenge_repository.challenges.append(challenge_entity)
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": code},
    )

    assert response.status_code == 410
    assert response.json()["code"] == "auth.challenge_expired"


async def test_verify_attempts_exceeded_returns_429(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_challenge_repository: FakeChallengeRepository,
    secret_cipher: FernetSecretCipher,
    auth_config_snapshot: AuthConfigSnapshot,
    mint_access_token: Callable[..., str],
) -> None:
    """Лимит попыток выбран → 429 ``auth.challenge_attempts_exceeded`` с секундами в ``details``."""
    code = "123456"
    user_credentials_entity = make_user_credentials()
    expires_at = dt.datetime.now(tz=dt.UTC) + dt.timedelta(seconds=420)
    challenge_entity = make_challenge(
        user_id=user_credentials_entity.user_id,
        code_ciphertext=secret_cipher.encrypt(code),
        attempts=auth_config_snapshot.email_verification.max_attempts,
        expires_at=expires_at,
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    fake_challenge_repository.challenges.append(challenge_entity)
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": code},
    )

    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "auth.challenge_attempts_exceeded"
    checked_at = dt.datetime.now(tz=dt.UTC)
    assert body["details"].keys() == {"retry_after_seconds"}
    seconds = body["details"]["retry_after_seconds"]
    assert math.ceil((expires_at - checked_at).total_seconds()) <= seconds <= 420


async def test_verify_malformed_code_returns_422(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """Код не из 6 цифр → 422 ``validation_error`` (валидный Bearer, ошибка в теле)."""
    token = mint_access_token(user_id=uuid4())

    response = await client.post(
        _VERIFY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"code": "abc"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
