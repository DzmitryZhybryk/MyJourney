"""
Guard: каждый сигнал приложения доходит до фронта и не путается с чужим.

Сигналы доменов идут в один личный канал, и слушатель узнаёт свой по ``type``. Сигнал без схемы в OpenAPI или с
занятым ``type`` на бэкенде ничем себя не выдаст: вкладка его пропустит или примет за другой.
"""

from typing import get_args

from app.composition.schemas import EXTRA_SCHEMAS
from app.shared.infra.centrifugo import Signal


def test_signals_are_all_exported_to_openapi(signal_classes: tuple[type[Signal], ...]) -> None:
    """Каждый сигнал есть в ``EXTRA_SCHEMAS``: из них генерируется разбор на фронте."""
    assert signal_classes
    assert [cls.__name__ for cls in signal_classes if cls not in EXTRA_SCHEMAS] == []


def test_signals_require_single_own_type_prefixed_with_domain(signal_classes: tuple[type[Signal], ...]) -> None:
    """``type`` сигнала — одно значение ``<домен>.<имя>`` без умолчания, и никакие два сигнала его не делят."""
    types: list[str] = []
    for cls in signal_classes:
        field = cls.model_fields["type"]
        values = get_args(field.annotation)
        domain = cls.__module__.split(".")[1]

        assert field.is_required(), cls
        assert len(values) == 1, cls
        assert values[0].startswith(f"{domain}."), cls
        types.append(values[0])

    assert len(types) == len(set(types))
