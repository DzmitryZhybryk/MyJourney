"""
Отметки фонового процесса о том, что он работает, и их проверка.

``python -m app.shared.heartbeat`` — healthcheck контейнера: код 0, если процесс здоров, иначе 1.
"""

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Final, NoReturn

HEARTBEATS_DIR: Final[Path] = Path(tempfile.gettempdir()) / "heartbeats"


class Heartbeat:
    """
    Отметка одной части процесса: файл, время изменения которого — её последняя удачная работа.

    Новая отметка сразу просрочена: процесс здоров только после первой удачной работы, а не после запуска.
    """

    def __init__(self, *, name: str, directory: Path = HEARTBEATS_DIR) -> None:
        """
        Создаёт просроченную отметку; оставшуюся от прошлого запуска делает просроченной.

        Args:
            name: Имя отметки, своё у каждой части процесса
            directory: Каталог, где лежат отметки процесса
        """
        self._path = directory / name
        directory.mkdir(exist_ok=True)
        self._path.touch()
        os.utime(self._path, (0, 0))

    def beat(self) -> None:
        """
        Отмечает, что часть процесса только что удачно отработала.

        Scenarios:
            - удачный проход отправки строк outbox
        """
        self._path.touch()

    async def keep_beating(self) -> NoReturn:
        """
        Отмечается раз в 10 секунд, пока не отменят; если процесс завис, отметки прекращаются.

        Scenarios:
            - работа процесса, основной цикл которого принадлежит библиотеке и сам отмечаться не может
        """
        while True:
            self.beat()
            await asyncio.sleep(10)


def is_process_healthy(directory: Path) -> bool:
    """
    Проверяет, что каждая часть процесса отметилась за последние две минуты.

    Scenarios:
        - healthcheck контейнера фонового процесса

    Args:
        directory: Каталог, где лежат отметки процесса

    Returns:
        ``False``, если хотя бы одна отметка просрочена или нет ни одной: процесс ещё не начал работу
    """
    beat_times = [path.stat().st_mtime for path in directory.glob("*")]
    return bool(beat_times) and time.time() - min(beat_times) <= 120


if __name__ == "__main__":  # pragma: no cover
    sys.exit(0 if is_process_healthy(HEARTBEATS_DIR) else 1)
