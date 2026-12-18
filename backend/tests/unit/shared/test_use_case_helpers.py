import ast
import inspect
import textwrap
from collections.abc import Callable
from types import FunctionType, ModuleType


def _service_classes(import_app_modules: Callable[[str], tuple[ModuleType, ...]]) -> tuple[type, ...]:
    return tuple(
        cls
        for module in import_app_modules("*/application/services/*.py")
        for cls in vars(module).values()
        if isinstance(cls, type) and cls.__module__ == module.__name__
    )


def _private_methods(cls: type) -> tuple[FunctionType, ...]:
    return tuple(
        method
        for method_name, method in vars(cls).items()
        if inspect.isfunction(method) and method_name.startswith("_") and not method_name.startswith("__")
    )


def _touches_unit_of_work(method: FunctionType) -> bool:
    tree = ast.parse(textwrap.dedent(inspect.getsource(method)))
    return any(
        isinstance(node, ast.Attribute)
        and node.attr == "_uow"
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        for node in ast.walk(tree)
    )


def test_service_private_method_does_not_touch_unit_of_work(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """Приватный метод сервиса не трогает ``self._uow``: чтения, блокировки и записи транзакции — в теле use case."""
    service_classes = _service_classes(import_app_modules)

    violations = [
        method.__qualname__
        for cls in service_classes
        for method in _private_methods(cls)
        if _touches_unit_of_work(method)
    ]

    assert service_classes
    assert violations == []
