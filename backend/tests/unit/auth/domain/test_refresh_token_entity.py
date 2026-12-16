import datetime as dt
from uuid import uuid4

from app.auth.domain.entities import RefreshTokenEntity
from tests.builders import make_refresh_token


def test_create_mints_uuid7_id() -> None:
    """Идентификатор упорядочен по времени: ``uuid7``."""
    refresh_token_entity = RefreshTokenEntity.create(
        session_id=uuid4(),
        token_hash="hash",
        expires_at=dt.datetime.now(tz=dt.UTC) + dt.timedelta(days=30),
    )

    assert refresh_token_entity.token_id.version == 7


def test_create_takes_session_expiry_and_is_unused() -> None:
    """Новый токен принадлежит сессии, берёт переданный срок и ещё не использован."""
    session_id = uuid4()
    expires_at = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)

    refresh_token_entity = RefreshTokenEntity.create(session_id=session_id, token_hash="hash", expires_at=expires_at)

    assert refresh_token_entity.session_id == session_id
    assert refresh_token_entity.expires_at == expires_at
    assert not refresh_token_entity.is_used


def test_is_used_reflects_used_at() -> None:
    """Токен использован тогда и только тогда, когда задан ``used_at``."""
    unused = make_refresh_token(used_at=None)
    used = make_refresh_token(used_at=dt.datetime.now(tz=dt.UTC))

    assert not unused.is_used
    assert used.is_used


def test_mark_used_sets_used_at() -> None:
    """Ставит ``used_at``."""
    refresh_token_entity = make_refresh_token(used_at=None)

    refresh_token_entity.mark_used()

    assert refresh_token_entity.used_at is not None
