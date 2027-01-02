import asyncio
import os
import time
from pathlib import Path

import pytest

from app.shared.heartbeat import Heartbeat, is_process_healthy


def test_is_process_healthy_without_heartbeats_returns_false(tmp_path: Path) -> None:
    """Процесс ещё не создал ни одной отметки, даже каталога — он не здоров."""
    assert not is_process_healthy(tmp_path / "missing")


def test_is_process_healthy_before_first_beat_returns_false(tmp_path: Path) -> None:
    """Запуска мало: процесс здоров только после первой удачной работы. Каталога отметок до запуска может не быть."""
    directory = tmp_path / "heartbeats"
    heartbeat = Heartbeat(name="test", directory=directory)
    assert not is_process_healthy(directory)

    heartbeat.beat()

    assert is_process_healthy(directory)


def test_is_process_healthy_after_restart_returns_false(tmp_path: Path) -> None:
    """Свежая отметка прошлого запуска не считается: контейнер перезапускается с прежними файлами."""
    Heartbeat(name="test", directory=tmp_path).beat()

    Heartbeat(name="test", directory=tmp_path)

    assert not is_process_healthy(tmp_path)


@pytest.mark.parametrize(
    ("age_seconds", "is_healthy"),
    [
        pytest.param(100, True, id="one-failed-pass"),
        pytest.param(140, False, id="stalled"),
    ],
)
def test_is_process_healthy_depends_on_oldest_heartbeat(age_seconds: int, is_healthy: bool, tmp_path: Path) -> None:
    """Судят по самой старой отметке: работающая часть процесса не скрывает вставшую."""
    Heartbeat(name="working", directory=tmp_path).beat()
    Heartbeat(name="silent", directory=tmp_path)
    beat_at = time.time() - age_seconds
    os.utime(tmp_path / "silent", (beat_at, beat_at))

    assert is_process_healthy(tmp_path) is is_healthy


async def test_keep_beating_renews_heartbeat_every_ten_seconds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Отметка обновляется перед каждой паузой, а не один раз на старте."""
    observed: list[tuple[float, bool]] = []

    async def _sleep(delay: float) -> None:
        observed.append((delay, is_process_healthy(tmp_path)))
        os.utime(tmp_path / "test", (0, 0))
        if len(observed) == 2:
            raise RuntimeError("stop")

    monkeypatch.setattr(asyncio, "sleep", _sleep)

    with pytest.raises(RuntimeError, match="stop"):
        await Heartbeat(name="test", directory=tmp_path).keep_beating()

    assert observed == [(10, True), (10, True)]
