import datetime as dt
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.shared.infra.crypto.sha256 import Sha256DeterministicHasher
from tests.builders import (
    ADMIN_ID,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_auth_session,
    make_password,
    make_refresh_token,
    make_user_credentials,
)
from tests.fakes import (
    FakeAuthConfigRepository,
    FakeAuthSessionRepository,
    FakeRefreshTokenRepository,
    FakeSaltedHasher,
    FakeUserCredentialsRepository,
    FakeUsersClient,
)

# --- register ---------------------------------------------------------------


async def test_register_valid_body_returns_201_with_token_and_cookie(
    client: AsyncClient,
    fake_users_client: FakeUsersClient,
    find_set_cookie: Callable[..., str | None],
) -> None:
    """Валидное тело → 201, access-токен в теле и refresh в HttpOnly-cookie."""
    response = await client.post(
        "/v1/auth/register/",
        json={
            "username": "newuser",
            "email": "new@example.com",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["accessToken"]
    assert body["tokenType"] == "bearer"
    assert len(fake_users_client.created) == 1

    set_cookie = find_set_cookie(response=response, name="refresh_token")
    assert set_cookie is not None
    assert "httponly" in set_cookie.lower()
    assert "secure" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()
    assert "path=/" in set_cookie.lower()


async def test_register_terms_not_accepted_returns_400(client: AsyncClient) -> None:
    """``terms_accepted=false`` → 400 ``auth.terms_not_accepted`` (доменная ошибка из валидатора схемы)."""
    response = await client.post(
        "/v1/auth/register/",
        json={
            "username": "newuser",
            "email": "new@example.com",
            "password": "password123",
            "terms_accepted": False,
            "marketing_emails_consent": False,
        },
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "auth.terms_not_accepted"
    assert body["details"] == {"field": "terms_accepted"}


async def test_register_email_already_registered_returns_409(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
) -> None:
    """Занятый email → 409 ``auth.email_already_registered`` (``details.field=email``)."""
    existing = make_user_credentials(email="taken@example.com", username="someoneelse")
    fake_user_credentials_repository.by_user_id[existing.user_id] = existing

    response = await client.post(
        "/v1/auth/register/",
        json={
            "username": "freshname",
            "email": "taken@example.com",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
    )

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "auth.email_already_registered"
    assert body["details"] == {"field": "email"}


async def test_register_username_already_taken_returns_409(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
) -> None:
    """Свободный email, но занятый username → 409 ``auth.username_already_taken`` (``details.field=username``)."""
    existing = make_user_credentials(email="someone@example.com", username="takenname")
    fake_user_credentials_repository.by_user_id[existing.user_id] = existing

    response = await client.post(
        "/v1/auth/register/",
        json={
            "username": "takenname",
            "email": "fresh@example.com",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
    )

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "auth.username_already_taken"
    assert body["details"] == {"field": "username"}


async def test_register_returns_201_and_normalizes_username_and_email(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_users_client: FakeUsersClient,
) -> None:
    """Username хранится без пробелов по краям и в своём регистре (и в ``display_name``), email — в нижнем."""
    response = await client.post(
        "/v1/auth/register/",
        json={
            "username": "  NewUser  ",
            "email": "New@Example.COM",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
    )

    assert response.status_code == 201
    stored = list(fake_user_credentials_repository.by_user_id.values())
    assert [(entity.username, entity.email) for entity in stored] == [("NewUser", "new@example.com")]
    assert [request.display_name for request in fake_users_client.created] == ["NewUser"]


@pytest.mark.parametrize(
    "invalid_body",
    [
        {
            "username": "ab",
            "email": "valid@example.com",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
        {
            "username": "  ab  ",
            "email": "valid@example.com",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
        {
            "username": "validname",
            "email": "not-an-email",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
        {
            "username": "validname",
            "email": "valid@example.com",
            "password": "short",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
    ],
)
async def test_register_invalid_field_returns_422(client: AsyncClient, invalid_body: dict[str, object]) -> None:
    """Короткий username (в т.ч. после обрезки пробелов) / битый email / короткий пароль → 422."""
    response = await client.post("/v1/auth/register/", json=invalid_body)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


@pytest.mark.parametrize("username", ["user\x00name", "user name", "юзер", "user@name", "user!"])
async def test_register_username_with_disallowed_character_returns_422(client: AsyncClient, username: str) -> None:
    """Username вне набора латиница/цифры/«_.-» (NUL, пробел внутри, кириллица, @) → 422."""
    response = await client.post(
        "/v1/auth/register/",
        json={
            "username": username,
            "email": "valid@example.com",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


async def test_register_username_with_allowed_punctuation_returns_201(client: AsyncClient) -> None:
    """Username с цифрами, «_», «.» и «-» проходит → 201."""
    response = await client.post(
        "/v1/auth/register/",
        json={
            "username": "John.Doe_42-x",
            "email": "valid@example.com",
            "password": "password123",
            "terms_accepted": True,
            "marketing_emails_consent": False,
        },
    )

    assert response.status_code == 201


# --- login -------------------------------------------------------------------


async def test_login_valid_credentials_returns_200_with_token_and_cookie(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_salted_hasher: FakeSaltedHasher,
    find_set_cookie: Callable[..., str | None],
) -> None:
    """Верные креды → 200, access-токен в теле и refresh в HttpOnly-cookie."""
    secret = "password123"
    user_credentials_entity = make_user_credentials(
        email="user@example.com",
        username="user",
        password=make_password(fake_salted_hasher.hash(secret)),
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity

    response = await client.post("/v1/auth/login/", json={"login": "user@example.com", "password": secret})

    assert response.status_code == 200
    body = response.json()
    assert body["accessToken"]
    assert body["tokenType"] == "bearer"
    assert find_set_cookie(response=response, name="refresh_token") is not None


async def test_login_refresh_cookie_expires_with_session_returns_200(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_salted_hasher: FakeSaltedHasher,
    find_set_cookie: Callable[..., str | None],
) -> None:
    """Refresh-cookie истекает в тот же момент, что и открытая входом сессия."""
    secret = "password123"
    user_credentials_entity = make_user_credentials(
        email="user@example.com",
        username="user",
        password=make_password(fake_salted_hasher.hash(secret)),
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity

    response = await client.post("/v1/auth/login/", json={"login": "user@example.com", "password": secret})

    assert response.status_code == 200
    (auth_session_entity,) = fake_auth_session_repository.by_id.values()
    set_cookie = find_set_cookie(response=response, name="refresh_token")
    assert set_cookie is not None
    attributes = dict(part.split("=", 1) for part in set_cookie.split("; ")[1:] if "=" in part)
    assert parsedate_to_datetime(attributes["expires"]) == auth_session_entity.expires_at.replace(microsecond=0)


async def test_login_with_surrounding_spaces_finds_account_returns_200(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_salted_hasher: FakeSaltedHasher,
) -> None:
    """Логин с пробелами по краям находит учётку без них → 200."""
    secret = "password123"
    user_credentials_entity = make_user_credentials(
        username="user",
        password=make_password(fake_salted_hasher.hash(secret)),
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity

    response = await client.post("/v1/auth/login/", json={"login": "  user  ", "password": secret})

    assert response.status_code == 200


async def test_login_wrong_password_returns_401(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_salted_hasher: FakeSaltedHasher,
) -> None:
    """Неверный пароль → 401 ``auth.invalid_credentials``."""
    user_credentials_entity = make_user_credentials(
        email="user@example.com",
        password=make_password(fake_salted_hasher.hash("correct-password")),
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity

    response = await client.post("/v1/auth/login/", json={"login": "user@example.com", "password": "wrong-password"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_credentials"


async def test_login_unknown_login_returns_401(client: AsyncClient) -> None:
    """Несуществующий логин → 401 ``auth.invalid_credentials`` (тот же код — анти-enumeration)."""
    response = await client.post("/v1/auth/login/", json={"login": "ghost@example.com", "password": "whatever123"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_credentials"


async def test_login_invalid_body_returns_422(client: AsyncClient) -> None:
    """Без обязательного ``password`` → 422 ``validation_error``."""
    response = await client.post("/v1/auth/login/", json={"login": "user@example.com"})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


async def test_login_with_control_character_returns_422(client: AsyncClient) -> None:
    """Управляющий символ (NUL) в логине → 422, до запроса в БД."""
    response = await client.post("/v1/auth/login/", json={"login": "user\x00", "password": "password123"})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


# --- logout ------------------------------------------------------------------


@pytest.mark.parametrize("used_at", [None, dt.datetime(2030, 1, 1, tzinfo=dt.UTC)], ids=["current", "stale"])
async def test_logout_returns_204_ends_session_and_clears_cookie(
    client: AsyncClient,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    deterministic_hasher: Sha256DeterministicHasher,
    find_set_cookie: Callable[..., str | None],
    used_at: dt.datetime | None,
) -> None:
    """Cookie с текущим или уже обменянным токеном → 204, сессия завершена, cookie очищена (``Max-Age=0``)."""
    secret = "active-refresh-secret"
    auth_session_entity = make_auth_session()
    fake_auth_session_repository.by_id[auth_session_entity.session_id] = auth_session_entity
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=deterministic_hasher.digest(secret),
        used_at=used_at,
    )
    fake_refresh_token_repository.by_hash[refresh_token_entity.token_hash] = refresh_token_entity

    response = await client.post("/v1/auth/logout/", headers={"Cookie": f"refresh_token={secret}"})

    assert response.status_code == 204
    assert fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked
    set_cookie = find_set_cookie(response=response, name="refresh_token")
    assert set_cookie is not None
    assert "max-age=0" in set_cookie.lower()


async def test_logout_without_cookie_returns_204(
    client: AsyncClient,
    find_set_cookie: Callable[..., str | None],
) -> None:
    """Без cookie → 204 (идемпотентно), всё равно отдаёт очищающую cookie."""
    response = await client.post("/v1/auth/logout/")

    assert response.status_code == 204
    assert find_set_cookie(response=response, name="refresh_token") is not None


async def test_logout_unknown_secret_returns_204(client: AsyncClient) -> None:
    """Неизвестный секрет → 204 (идемпотентно), без ошибки."""
    response = await client.post("/v1/auth/logout/", headers={"Cookie": "refresh_token=nonexistent-secret"})

    assert response.status_code == 204


# --- refresh -----------------------------------------------------------------


async def test_refresh_valid_token_returns_200_and_rotates_cookie(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    deterministic_hasher: Sha256DeterministicHasher,
    find_set_cookie: Callable[..., str | None],
) -> None:
    """Валидный токен → 200, старый токен использован, в cookie новый секрет той же сессии."""
    secret = "old-refresh-secret"
    user_credentials_entity = make_user_credentials()
    auth_session_entity = make_auth_session(user_id=user_credentials_entity.user_id)
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id, token_hash=deterministic_hasher.digest(secret)
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    fake_auth_session_repository.by_id[auth_session_entity.session_id] = auth_session_entity
    fake_refresh_token_repository.by_hash[refresh_token_entity.token_hash] = refresh_token_entity

    response = await client.post("/v1/auth/refresh/", headers={"Cookie": f"refresh_token={secret}"})

    assert response.status_code == 200
    assert response.json()["accessToken"]
    assert refresh_token_entity.is_used
    assert len(fake_refresh_token_repository.by_hash) == 2

    set_cookie = find_set_cookie(response=response, name="refresh_token")
    assert set_cookie is not None
    new_secret = set_cookie.split(";")[0].split("=", 1)[1]
    assert new_secret
    assert new_secret != secret
    assert fake_refresh_token_repository.by_hash[deterministic_hasher.digest(new_secret)].session_id == (
        auth_session_entity.session_id
    )


async def test_refresh_without_cookie_returns_401(client: AsyncClient) -> None:
    """Без cookie → 401 ``auth.invalid_refresh_token`` (ротация невозможна)."""
    response = await client.post("/v1/auth/refresh/")

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_refresh_token"


async def test_refresh_unknown_secret_returns_401(client: AsyncClient) -> None:
    """Неизвестный секрет → 401 ``auth.invalid_refresh_token``."""
    response = await client.post("/v1/auth/refresh/", headers={"Cookie": "refresh_token=ghost-secret"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_refresh_token"


async def test_refresh_used_token_returns_401_and_keeps_other_session(
    client: AsyncClient,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    deterministic_hasher: Sha256DeterministicHasher,
    past: dt.datetime,
) -> None:
    """Повтор обменянного токена → 401 ``auth.invalid_refresh_token``; его сессия завершена, другая жива."""
    secret = "used-refresh-secret"
    user_id = uuid4()
    leaked_session = make_auth_session(user_id=user_id)
    other_session = make_auth_session(user_id=user_id)
    for auth_session_entity in (leaked_session, other_session):
        fake_auth_session_repository.by_id[auth_session_entity.session_id] = auth_session_entity

    refresh_token_entity = make_refresh_token(
        session_id=leaked_session.session_id, token_hash=deterministic_hasher.digest(secret), used_at=past
    )
    fake_refresh_token_repository.by_hash[refresh_token_entity.token_hash] = refresh_token_entity

    response = await client.post("/v1/auth/refresh/", headers={"Cookie": f"refresh_token={secret}"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_refresh_token"
    assert fake_auth_session_repository.by_id[leaked_session.session_id].is_revoked
    assert not fake_auth_session_repository.by_id[other_session.session_id].is_revoked


async def test_refresh_replay_within_reuse_window_returns_200_and_sets_cookie(
    client: AsyncClient,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    deterministic_hasher: Sha256DeterministicHasher,
    find_set_cookie: Callable[..., str | None],
) -> None:
    """Повтор из браузера, обменявшего токен, в окне → 200, новый секрет в cookie; браузер — из ``User-Agent``."""
    await fake_auth_config_repository.insert_auth_config(
        make_auth_config_entity(
            version=2, snapshot=make_auth_config_snapshot(reuse_window_seconds=30), created_by=ADMIN_ID
        )
    )
    secret = "replayed-refresh-secret"
    user_agent = "Browser/1.0"
    user_credentials_entity = make_user_credentials()
    auth_session_entity = make_auth_session(user_id=user_credentials_entity.user_id)
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id,
        token_hash=deterministic_hasher.digest(secret),
        used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=5),
        used_user_agent=user_agent,
    )
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    fake_auth_session_repository.by_id[auth_session_entity.session_id] = auth_session_entity
    fake_refresh_token_repository.by_hash[refresh_token_entity.token_hash] = refresh_token_entity

    response = await client.post(
        "/v1/auth/refresh/", headers={"Cookie": f"refresh_token={secret}", "User-Agent": user_agent}
    )

    assert response.status_code == 200
    set_cookie = find_set_cookie(response=response, name="refresh_token")
    assert set_cookie is not None
    new_secret = set_cookie.split(";")[0].split("=", 1)[1]
    assert fake_refresh_token_repository.by_hash[deterministic_hasher.digest(new_secret)].session_id == (
        auth_session_entity.session_id
    )
    assert not fake_auth_session_repository.by_id[auth_session_entity.session_id].is_revoked


async def test_refresh_expired_session_returns_401(
    client: AsyncClient,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    deterministic_hasher: Sha256DeterministicHasher,
    past: dt.datetime,
) -> None:
    """Истёкшая сессия → 401 ``auth.invalid_refresh_token``."""
    secret = "expired-refresh-secret"
    auth_session_entity = make_auth_session(expires_at=past)
    fake_auth_session_repository.by_id[auth_session_entity.session_id] = auth_session_entity
    refresh_token_entity = make_refresh_token(
        session_id=auth_session_entity.session_id, token_hash=deterministic_hasher.digest(secret), expires_at=past
    )
    fake_refresh_token_repository.by_hash[refresh_token_entity.token_hash] = refresh_token_entity

    response = await client.post("/v1/auth/refresh/", headers={"Cookie": f"refresh_token={secret}"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_refresh_token"


# --- me ----------------------------------------------------------------------


async def test_get_current_account_returns_200_camelcase_account(
    client: AsyncClient,
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    mint_access_token: Callable[..., str],
    past: dt.datetime,
) -> None:
    """Валидный токен → 200 ``{email, username, emailVerified, role}`` учётной записи."""
    user_credentials_entity = make_user_credentials(email="neo@example.com", username="neo", email_verified_at=past)
    fake_user_credentials_repository.by_user_id[user_credentials_entity.user_id] = user_credentials_entity
    token = mint_access_token(user_id=user_credentials_entity.user_id)

    response = await client.get("/v1/auth/me/", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"email": "neo@example.com", "username": "neo", "emailVerified": True, "role": "user"}


async def test_get_current_account_without_token_returns_401(client: AsyncClient) -> None:
    """Без ``Authorization`` → 401 ``auth.invalid_access_token``."""
    response = await client.get("/v1/auth/me/")

    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_access_token"


async def test_get_current_account_unknown_user_returns_401(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """Токен без учётки в БД → 401 ``auth.account_not_found``."""
    token = mint_access_token(user_id=uuid4())

    response = await client.get("/v1/auth/me/", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["code"] == "auth.account_not_found"
