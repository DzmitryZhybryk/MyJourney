import re
from dataclasses import dataclass
from enum import StrEnum

import pytest

from app.shared.domain.exceptions import FieldTypeError
from app.shared.domain.field_types import ensure_field_types


class _ColorEnum(StrEnum):
    RED = "red"


@dataclass(frozen=True, slots=True)
class _Inner:
    count: int

    def __post_init__(self) -> None:
        ensure_field_types(self)


@dataclass(frozen=True, slots=True)
class _Outer:
    name: str
    inner: _Inner
    colors: frozenset[_ColorEnum]
    tags: list[str]

    def __post_init__(self) -> None:
        ensure_field_types(self)


def test_ensure_field_types_declared_types_pass() -> None:
    """Класс, вложенный dataclass, ``frozenset`` и ``list`` своих типов проходят."""
    outer = _Outer(name="rules", inner=_Inner(count=1), colors=frozenset({_ColorEnum.RED}), tags=["a"])

    assert outer.colors == frozenset({_ColorEnum.RED})


@pytest.mark.parametrize(
    ("count", "actual"),
    [("1", "str"), (True, "bool"), (1.0, "float")],
    ids=["str", "bool", "float"],
)
def test_ensure_field_types_int_field_other_type_raises_field_type_error(count: object, actual: str) -> None:
    """Строка, ``bool`` и дробное в поле ``int`` — ошибка с именем поля и пришедшим типом."""
    with pytest.raises(FieldTypeError, match=re.escape(f"field='_Inner.count', actual='{actual}'")):
        _Inner(count=count)  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", 1),
        ("inner", {"count": 1}),
        ("colors", frozenset({"red"})),
        ("colors", [_ColorEnum.RED]),
        ("tags", ["a", 1]),
        ("tags", ("a",)),
    ],
    ids=["class", "nested-dataclass", "frozenset-item", "frozenset-container", "list-item", "list-container"],
)
def test_ensure_field_types_wrong_value_raises_field_type_error(field: str, value: object) -> None:
    """Не тот класс, сырой ``dict`` вместо dataclass, не та коллекция или не тот элемент в ней — ошибка поля."""
    values: dict[str, object] = {
        "name": "rules",
        "inner": _Inner(count=1),
        "colors": frozenset({_ColorEnum.RED}),
        "tags": ["a"],
        field: value,
    }

    with pytest.raises(FieldTypeError, match=re.escape(f"field='_Outer.{field}'")):
        _Outer(**values)


def test_ensure_field_types_unsupported_annotation_raises_not_implemented() -> None:
    """Аннотация, которую проверка не понимает, падает при первом создании, а не пропускает значение."""

    @dataclass(frozen=True, slots=True)
    class OptionalCount:
        count: int | None

        def __post_init__(self) -> None:
            ensure_field_types(self)

    with pytest.raises(NotImplementedError, match=re.escape("int | None")):
        OptionalCount(count=1)
