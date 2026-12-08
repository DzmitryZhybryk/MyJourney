import datetime as dt
from typing import Final

import pytest

from app.shared.versioned_config import BaseVersionedConfigEntity, ConfigVersionConflictError
from tests.builders import ADMIN_ID

_OLD_CREATED_AT: Final[dt.datetime] = dt.datetime(2026, 1, 2, tzinfo=dt.UTC)


class _NoteConfigEntity(BaseVersionedConfigEntity[str]):
    pass


def test_create_returns_version_one_by_deploy() -> None:
    """Первая версия — номер 1 без автора, время записи проставлено в UTC, тип — наследник."""
    note_config_entity = _NoteConfigEntity.create("initial")

    assert isinstance(note_config_entity, _NoteConfigEntity)
    assert (note_config_entity.version, note_config_entity.snapshot, note_config_entity.created_by) == (
        1,
        "initial",
        None,
    )
    assert note_config_entity.created_at.tzinfo is dt.UTC


def test_revise_this_version_returns_next_version_by_editor() -> None:
    """Правка этой версии — следующий номер, новый снапшот, автор и новое время; правленая версия не меняется."""
    note_config_entity = _NoteConfigEntity(version=2, snapshot="old", created_at=_OLD_CREATED_AT, created_by=None)

    revised_note_config_entity = note_config_entity.revise(edited_version=2, snapshot="new", edited_by=ADMIN_ID)

    assert isinstance(revised_note_config_entity, _NoteConfigEntity)
    assert (
        revised_note_config_entity.version,
        revised_note_config_entity.snapshot,
        revised_note_config_entity.created_by,
    ) == (3, "new", ADMIN_ID)
    assert revised_note_config_entity.created_at > _OLD_CREATED_AT
    assert (note_config_entity.version, note_config_entity.snapshot) == (2, "old")


@pytest.mark.parametrize("edited_version", [1, 3], ids=["stale", "future"])
def test_revise_other_version_raises_config_version_conflict(edited_version: int) -> None:
    """Правка устаревшей или несуществующей версии отклоняется, а не затирает чужое изменение."""
    note_config_entity = _NoteConfigEntity(version=2, snapshot="old", created_at=_OLD_CREATED_AT, created_by=None)

    with pytest.raises(ConfigVersionConflictError):
        note_config_entity.revise(edited_version=edited_version, snapshot="new", edited_by=ADMIN_ID)
