"""
Корни ищутся по раскладке слоёв (``layers.md``) и в пакете контрактов событий: корень вне них тест не увидит. От
корня тест идёт к вложенным dataclass и pydantic-моделям, где бы они ни были объявлены: по аннотациям полей и по
аргументам generic-баз (``OffsetPage[AccountListItem]``).
"""

import dataclasses
from collections.abc import Callable, Iterator
from types import ModuleType, get_original_bases
from typing import get_args, get_origin, get_type_hints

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


def _is_dto(cls: type) -> bool:
    return issubclass(cls, BaseModel) or dataclasses.is_dataclass(cls)


def _annotation_parts(annotation: object) -> Iterator[object]:
    """Аннотация, её generic-основа и всё внутри: ``tuple[X, ...]``, ``X | None``, ``OffsetPage[X]``."""
    yield annotation
    yield get_origin(annotation)
    for argument in get_args(annotation):
        yield from _annotation_parts(argument)


def _nested_dtos(cls: type) -> tuple[type, ...]:
    """Поля баз уже входят в поля наследника, поэтому от баз нужны только аргументы generic-параметров."""
    annotations: list[object] = [argument for base in get_original_bases(cls) for argument in get_args(base)]
    if issubclass(cls, BaseModel):
        annotations += [field.annotation for field in cls.model_fields.values()]
    elif dataclasses.is_dataclass(cls):
        type_hints = get_type_hints(cls)
        annotations += [type_hints[field.name] for field in dataclasses.fields(cls)]

    return tuple(
        part
        for annotation in annotations
        for part in _annotation_parts(annotation)
        if isinstance(part, type) and _is_dto(part)
    )


def _reachable_dtos(roots: tuple[type, ...]) -> tuple[type, ...]:
    reached: dict[type, None] = {}
    pending = list(roots)
    while pending:
        cls = pending.pop()
        if cls not in reached:
            reached[cls] = None
            pending.extend(_nested_dtos(cls))

    return tuple(reached)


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

    not_dtos = [cls.__qualname__ for cls in result_types if not _is_dto(cls)]
    violations = [name for cls in _reachable_dtos(result_types) for name in _fields_with_default(cls)]

    assert result_types
    assert not_dtos == []
    assert violations == []


def test_integration_event_fields_have_no_default(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """Событие — снимок полного состояния: у его полей и вложенных в них типов нет значений по умолчанию."""
    event_types = tuple(
        cls
        for cls in _declared_types(import_app_modules("shared/events/contracts/*.py"))
        if issubclass(cls, IntegrationEvent)
    )

    violations = [name for cls in _reachable_dtos(event_types) for name in _fields_with_default(cls)]

    assert event_types
    assert violations == []
