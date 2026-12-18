import datetime as dt
from typing import Final, Literal
from uuid import uuid4

import pytest

from app.auth.domain.entities import RefreshTokenEntity
from tests.builders import make_refresh_token

_USER_AGENT: Final[str] = "UA"
_REUSE_WINDOW_SECONDS: Final[int] = 30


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


def test_mark_used_sets_used_at_and_used_user_agent() -> None:
    """Ставит ``used_at`` и запоминает браузер, который обменял токен."""
    refresh_token_entity = make_refresh_token(used_at=None, user_agent="Issued/1.0")

    refresh_token_entity.mark_used(_USER_AGENT)

    assert refresh_token_entity.used_at is not None
    assert refresh_token_entity.used_user_agent == _USER_AGENT


def test_seconds_since_used_unused_token_returns_none() -> None:
    """Не обменянный токен — секунд с обмена нет."""
    assert make_refresh_token(used_at=None).seconds_since_used is None


def test_seconds_since_used_counts_from_used_at() -> None:
    """Секунды считаются от ``used_at`` до текущего момента."""
    refresh_token_entity = make_refresh_token(used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=10))

    assert refresh_token_entity.seconds_since_used == pytest.approx(10, abs=1)


@pytest.mark.parametrize(
    "issued_user_agent",
    [_USER_AGENT, "Old/1.0", None],
    ids=["same-browser", "browser-updated-after-issue", "issued-without-user-agent"],
)
def test_is_replay_forgivable_last_used_token_within_window_returns_true(issued_user_agent: str | None) -> None:
    """Последний обменянный токен сессии, повтор в окне из браузера, что его обменял, — прощается при любой выдаче."""
    refresh_token_entity = make_refresh_token(
        used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=5),
        used_user_agent=_USER_AGENT,
        user_agent=issued_user_agent,
    )

    assert refresh_token_entity.is_replay_forgivable(
        user_agent=_USER_AGENT,
        reuse_window_seconds=_REUSE_WINDOW_SECONDS,
        last_used_refresh_token_entity=refresh_token_entity,
    )


def test_is_replay_forgivable_token_used_by_other_browser_returns_false() -> None:
    """Токен выдан этому браузеру, но обменял его другой — вор успел первым, повтор владельца не прощается."""
    refresh_token_entity = make_refresh_token(
        used_at=dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=5),
        used_user_agent="Thief/1.0",
        user_agent=_USER_AGENT,
    )

    assert not refresh_token_entity.is_replay_forgivable(
        user_agent=_USER_AGENT,
        reuse_window_seconds=_REUSE_WINDOW_SECONDS,
        last_used_refresh_token_entity=refresh_token_entity,
    )


@pytest.mark.parametrize(
    ("seconds_since_used", "used_user_agent", "request_user_agent", "reuse_window_seconds", "last_used"),
    [
        (5, _USER_AGENT, _USER_AGENT, 0, "self"),
        (_REUSE_WINDOW_SECONDS + 1, _USER_AGENT, _USER_AGENT, _REUSE_WINDOW_SECONDS, "self"),
        (5, _USER_AGENT, "Other/1.0", _REUSE_WINDOW_SECONDS, "self"),
        (5, None, None, _REUSE_WINDOW_SECONDS, "self"),
        (5, _USER_AGENT, _USER_AGENT, _REUSE_WINDOW_SECONDS, "other"),
        (5, _USER_AGENT, _USER_AGENT, _REUSE_WINDOW_SECONDS, "none"),
        (None, _USER_AGENT, _USER_AGENT, _REUSE_WINDOW_SECONDS, "self"),
    ],
    ids=[
        "window-off",
        "after-window",
        "other-browser",
        "no-user-agent-recorded",
        "newer-token-used",
        "no-used-token-found",
        "not-used",
    ],
)
def test_is_replay_forgivable_condition_broken_returns_false(
    seconds_since_used: int | None,
    used_user_agent: str | None,
    request_user_agent: str | None,
    reuse_window_seconds: int,
    last_used: Literal["self", "other", "none"],
) -> None:
    """Любое нарушенное условие окна — повтор не прощается."""
    refresh_token_entity = make_refresh_token(
        used_at=(
            dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=seconds_since_used)
            if seconds_since_used is not None
            else None
        ),
        used_user_agent=used_user_agent,
    )
    last_used_refresh_token_entity = {
        "self": refresh_token_entity,
        "other": make_refresh_token(session_id=refresh_token_entity.session_id, used_at=dt.datetime.now(tz=dt.UTC)),
        "none": None,
    }[last_used]

    assert not refresh_token_entity.is_replay_forgivable(
        user_agent=request_user_agent,
        reuse_window_seconds=reuse_window_seconds,
        last_used_refresh_token_entity=last_used_refresh_token_entity,
    )
