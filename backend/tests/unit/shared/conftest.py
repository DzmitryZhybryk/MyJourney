from collections.abc import Callable
from types import ModuleType

import pytest

from app.shared.infra.centrifugo import Signal


@pytest.fixture(scope="module")
def signal_classes(import_app_modules: Callable[[str], tuple[ModuleType, ...]]) -> tuple[type[Signal], ...]:
    """Все сигналы приложения; импортируется весь ``app``: иначе наследник вне ``signals.py`` не попал бы в проверку."""
    import_app_modules("**/*.py")

    found: set[type[Signal]] = set()
    pending: list[type[Signal]] = [Signal]
    while pending:
        for subclass in pending.pop().__subclasses__():
            if subclass.__module__.startswith("app.") and subclass not in found:
                found.add(subclass)
                pending.append(subclass)

    return tuple(sorted(found, key=lambda cls: f"{cls.__module__}.{cls.__qualname__}"))
