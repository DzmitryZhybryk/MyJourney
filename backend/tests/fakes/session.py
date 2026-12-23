"""Фейк сессии БД: откатывает то, что записано в неё после последнего ``commit``."""

from collections.abc import Callable


class FakeSession:
    """
    Сессия фейков UoW: запись, сделанная через неё, живёт до ``rollback``, если её не закрепил ``commit``.

    Фейк, который пишет в сессию (шина задач, издатель событий), передаёт в ``on_rollback`` отмену своей
    записи. Без этого тест не заметит постановку после ``commit``: в бою её отменяет ``rollback`` на выходе
    из ``transaction()``.
    """

    def __init__(self) -> None:
        self._undo_actions: list[Callable[[], None]] = []

    def on_rollback(self, undo_action: Callable[[], None]) -> None:
        self._undo_actions.append(undo_action)

    def commit(self) -> None:
        self._undo_actions.clear()

    def rollback(self) -> None:
        for undo_action in reversed(self._undo_actions):
            undo_action()

        self._undo_actions.clear()
