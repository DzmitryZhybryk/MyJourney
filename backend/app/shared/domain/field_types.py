import dataclasses
from typing import TYPE_CHECKING, get_args, get_origin

from app.shared.exceptions import InvariantViolationError

if TYPE_CHECKING:
    from _typeshed import DataclassInstance


class FieldTypeError(InvariantViolationError):
    """Значение поля не того типа, что объявлен у поля: оно пришло в обход статической проверки типов."""

    message = "Значение поля не того типа"


def ensure_field_types(instance: DataclassInstance) -> None:
    """
    Проверяет, что значение каждого поля dataclass того типа, что объявлен в его аннотации.

    Нужна там, где значения приходят в обход статической проверки: из JSON, где типы никто не держит.
    Понимает классы, вложенные dataclass и коллекции с одним параметром (``frozenset[X]``); на другую
    аннотацию поднимает ``NotImplementedError`` при первом же создании, а не пропускает значение.

    Scenarios:
        - создание value object'а, который читается обратно из хранилища

    Args:
        instance: Экземпляр dataclass, проверяемый из своего ``__post_init__``

    Raises:
        FieldTypeError: Значение поля не того типа
    """
    for field in dataclasses.fields(instance):
        value = getattr(instance, field.name)
        if not _matches(value=value, expected=field.type):
            raise FieldTypeError(field=f"{type(instance).__name__}.{field.name}", actual=type(value).__name__)


def _matches(*, value: object, expected: object) -> bool:
    origin = get_origin(expected)
    if origin is None and isinstance(expected, type):
        # bool — подкласс int: без отдельной проверки True прошёл бы как число
        return isinstance(value, expected) and not (expected is int and isinstance(value, bool))

    item_types = get_args(expected)
    if origin in (frozenset, list) and len(item_types) == 1:
        return isinstance(value, origin) and all(_matches(value=item, expected=item_types[0]) for item in value)

    raise NotImplementedError(f"Проверка аннотации {expected!r} не поддержана")
