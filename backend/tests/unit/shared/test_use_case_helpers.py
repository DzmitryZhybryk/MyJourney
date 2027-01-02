import ast
import inspect
import textwrap
from collections.abc import Callable, Iterator
from types import FunctionType, ModuleType


def _service_classes(import_app_modules: Callable[[str], tuple[ModuleType, ...]]) -> tuple[type, ...]:
    return tuple(
        cls
        for module in import_app_modules("*/application/services/*.py")
        for cls in vars(module).values()
        if isinstance(cls, type) and cls.__module__ == module.__name__
    )


def _methods(cls: type) -> tuple[FunctionType, ...]:
    return tuple(method for method in vars(cls).values() if inspect.isfunction(method))


def _private_methods(cls: type) -> tuple[FunctionType, ...]:
    return tuple(
        method for method in _methods(cls) if method.__name__.startswith("_") and not method.__name__.startswith("__")
    )


def _syntax_nodes(method: FunctionType) -> Iterator[ast.AST]:
    return ast.walk(ast.parse(textwrap.dedent(inspect.getsource(method))))


def _is_self_unit_of_work(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "_uow"
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    )


def _is_unit_of_work_handle(node: ast.AST) -> bool:
    return _is_self_unit_of_work(node) or (isinstance(node, ast.Attribute) and _is_unit_of_work_handle(node.value))


def _is_own_code(func: ast.expr) -> bool:
    """Метод самого сервиса или функция по имени; коллаборатор, привязывающий запись к сессии, берёт её законно."""
    return isinstance(func, ast.Name) or (
        isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "self"
    )


def _hands_out_unit_of_work(node: ast.AST) -> bool:
    if isinstance(node, ast.Assign | ast.AnnAssign | ast.NamedExpr):
        return node.value is not None and _is_unit_of_work_handle(node.value)

    if isinstance(node, ast.Call) and _is_own_code(node.func):
        arguments = (*node.args, *(keyword.value for keyword in node.keywords))
        return any(_is_unit_of_work_handle(argument) for argument in arguments)

    return False


def test_service_private_method_does_not_touch_unit_of_work(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """Приватный метод сервиса не трогает ``self._uow``: чтения, блокировки и записи транзакции — в теле use case."""
    service_classes = _service_classes(import_app_modules)

    violations = [
        method.__qualname__
        for cls in service_classes
        for method in _private_methods(cls)
        if any(_is_self_unit_of_work(node) for node in _syntax_nodes(method))
    ]

    assert service_classes
    assert violations == []


def test_service_method_does_not_hand_out_unit_of_work(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """Метод сервиса не отдаёт ``self._uow`` или его часть своему методу либо функции и не кладёт в переменную."""
    service_classes = _service_classes(import_app_modules)

    violations = [
        method.__qualname__
        for cls in service_classes
        for method in _methods(cls)
        if any(_hands_out_unit_of_work(node) for node in _syntax_nodes(method))
    ]

    assert service_classes
    assert violations == []
