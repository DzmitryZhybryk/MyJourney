import datetime as dt
from uuid import uuid4

import pytest

from app.auth.domain.entities import AuthSessionEntity
from tests.builders import make_auth_session


def test_create_mints_uuid7_id_and_expires_after_ttl() -> None:
    """Идентификатор ``uuid7``; срок — переданное число дней от создания, сессия не отозвана."""
    user_id = uuid4()

    auth_session_entity = AuthSessionEntity.create(user_id=user_id, ttl_days=2)

    assert auth_session_entity.session_id.version == 7
    assert auth_session_entity.user_id == user_id
    assert auth_session_entity.expires_at == auth_session_entity.created_at + dt.timedelta(days=2)
    assert not auth_session_entity.is_revoked


def test_is_expired_past_expiry_is_true() -> None:
    """Срок в прошлом — сессия истекла."""
    auth_session_entity = make_auth_session(expires_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=1))

    assert auth_session_entity.is_expired


def test_is_expired_future_expiry_is_false() -> None:
    """Срок в будущем — сессия жива."""
    auth_session_entity = make_auth_session(expires_at=dt.datetime.now(tz=dt.UTC) + dt.timedelta(days=1))

    assert not auth_session_entity.is_expired


def test_is_live_not_revoked_and_not_expired_is_true() -> None:
    """Не завершена и срок в будущем — сессия жива."""
    auth_session_entity = make_auth_session(
        revoked_at=None,
        expires_at=dt.datetime.now(tz=dt.UTC) + dt.timedelta(days=1),
    )

    assert auth_session_entity.is_live


@pytest.mark.parametrize(
    ("revoked_at", "expires_at"),
    [
        (dt.datetime(2020, 1, 1, tzinfo=dt.UTC), dt.datetime(2099, 1, 1, tzinfo=dt.UTC)),
        (None, dt.datetime(2020, 1, 1, tzinfo=dt.UTC)),
    ],
    ids=["revoked", "expired"],
)
def test_is_live_revoked_or_expired_is_false(revoked_at: dt.datetime | None, expires_at: dt.datetime) -> None:
    """Завершена или истекла — сессия не жива."""
    auth_session_entity = make_auth_session(revoked_at=revoked_at, expires_at=expires_at)

    assert not auth_session_entity.is_live


def test_revoke_sets_revoked_at() -> None:
    """Ставит ``revoked_at``."""
    auth_session_entity = make_auth_session(revoked_at=None)

    auth_session_entity.revoke()

    assert auth_session_entity.is_revoked
    assert auth_session_entity.revoked_at is not None


def test_revoke_already_revoked_keeps_first_revoked_at() -> None:
    """Повторный отзыв не сдвигает время первого."""
    revoked_at = dt.datetime.now(tz=dt.UTC) - dt.timedelta(hours=1)
    auth_session_entity = make_auth_session(revoked_at=revoked_at)

    auth_session_entity.revoke()

    assert auth_session_entity.revoked_at == revoked_at


def test_prolong_moves_expiry_to_ttl_from_now() -> None:
    """Срок становится «сейчас плюс ttl», а не прибавляется к старому."""
    auth_session_entity = make_auth_session(expires_at=dt.datetime.now(tz=dt.UTC) + dt.timedelta(hours=1))
    prolonged_after = dt.datetime.now(tz=dt.UTC)

    auth_session_entity.prolong(2)

    prolonged_before = dt.datetime.now(tz=dt.UTC)
    ttl = dt.timedelta(days=2)
    assert prolonged_after + ttl <= auth_session_entity.expires_at <= prolonged_before + ttl
