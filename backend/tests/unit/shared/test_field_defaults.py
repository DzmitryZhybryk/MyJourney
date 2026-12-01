"""
Типы ищутся по раскладке слоёв (``layers.md``) и в пакете контрактов событий: тип вне них тест не увидит.
"""

import dataclasses
from collections.abc import Callable
from types import ModuleType

from pydantic import BaseModel

from app.shared.events import IntegrationEvent


def _declared_types(modules: tuple[ModuleType, ...]) -> tuple[type, ...]:
    """Классы, объявленные в самих модулях, без импортированных."""
    return tuple(
        cls
        for module in modules
        for cls in vars(module).values()
        if isinstance(cls, type) and cls.__module__ == module.__name__
    )


def _fields_with_default(cls: type) -> tuple[str, ...]:
    if issubclass(cls, BaseModel):
        names = tuple(name for name, field in cls.model_fields.items() if not field.is_required())
    elif dataclasses.is_dataclass(cls):
        names = tuple(
            field.name
            for field in dataclasses.fields(cls)
            if field.default is not dataclasses.MISSING or field.default_factory is not dataclasses.MISSING
        )
    else:
        names = ()

    return tuple(f"{cls.__qualname__}.{name}" for name in names)


def test_result_fields_have_no_default(import_app_modules: Callable[[str], tuple[ModuleType, ...]]) -> None:
    """У ``*Result`` и вложенных в него типов нет значений по умолчанию: сборка без поля не проходит ``ty``."""
    result_types = _declared_types(import_app_modules("*/application/schemas/results.py"))

    violations = [name for cls in result_types for name in _fields_with_default(cls)]

    assert result_types
    assert violations == []


def test_integration_event_fields_have_no_default(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """Событие — снимок полного состояния: у его полей нет значений по умолчанию."""
    event_types = tuple(
        cls
        for cls in _declared_types(import_app_modules("shared/events/contracts/*.py"))
        if issubclass(cls, IntegrationEvent)
    )

    violations = [name for cls in event_types for name in _fields_with_default(cls)]

    assert event_types
    assert violations == []
