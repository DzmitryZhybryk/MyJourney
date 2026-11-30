"""
Модули ищутся по раскладке слоёв (``layers.md``) и админки (``decisions/admin.md``): роут, сервис или
исходящий клиент вне неё тест не увидит.
"""

import importlib
import inspect
from annotationlib import Format, get_annotations
from collections.abc import Callable
from pathlib import Path
from types import FunctionType, ModuleType
from typing import Annotated, Any, Final, get_args, get_origin

from fastapi import APIRouter
from fastapi.params import Depends
from fastapi.routing import APIRoute
from pydantic import BaseModel

import app

_APP_DIR: Final[Path] = Path(app.__file__).resolve().parent
_FORBIDDEN_VERB_PREFIXES: Final[tuple[str, ...]] = ("find_", "list_")
_VERB_HINT: Final[str] = "чтение называется get_, find_ — только у репозиториев"


def _import_modules(pattern: str) -> tuple[ModuleType, ...]:
    return tuple(
        importlib.import_module(".".join(path.relative_to(_APP_DIR.parent).with_suffix("").parts))
        for path in sorted(_APP_DIR.glob(pattern))
        if path.stem != "__init__"
    )


def _pascal_case(snake_name: str) -> str:
    return "".join(part.capitalize() for part in snake_name.split("_"))


def _routes() -> tuple[tuple[APIRoute, bool], ...]:
    """Роуты доменов с признаком «админский»."""
    modules = _import_modules("*/presentation/routes.py") + _import_modules("*/presentation/admin/routes.py")
    return tuple(
        (route, ".presentation.admin." in module.__name__)
        for module in modules
        for router in vars(module).values()
        if isinstance(router, APIRouter)
        for route in router.routes
        if isinstance(route, APIRoute)
    )


def _request_models(endpoint: Callable[..., Any]) -> tuple[type[BaseModel], ...]:
    """Модели тела и query-параметров роута; зависимости не в счёт."""
    models: list[type[BaseModel]] = []
    for parameter in inspect.signature(endpoint).parameters.values():
        annotation, *metadata = (
            get_args(parameter.annotation) if get_origin(parameter.annotation) is Annotated else (parameter.annotation,)
        )
        is_dependency = any(isinstance(item, Depends) for item in metadata)
        if not is_dependency and isinstance(annotation, type) and issubclass(annotation, BaseModel):
            models.append(annotation)

    return tuple(models)


def _public_methods(*, pattern: str, class_suffix: str) -> tuple[FunctionType, ...]:
    return tuple(
        method
        for module in _import_modules(pattern)
        for class_name, cls in vars(module).items()
        if isinstance(cls, type) and cls.__module__ == module.__name__ and class_name.endswith(class_suffix)
        for method_name, method in vars(cls).items()
        if inspect.isfunction(method) and not method_name.startswith("_")
    )


def _method_violations(
    methods: tuple[FunctionType, ...],
    *,
    inbound_suffix: str,
    outbound_suffix: str,
) -> list[str]:
    violations: list[str] = []
    for method in methods:
        if method.__name__.startswith(_FORBIDDEN_VERB_PREFIXES):
            violations.append(f"{method.__qualname__}: {_VERB_HINT}")

        expected = _pascal_case(method.__name__)
        annotations = get_annotations(method, format=Format.STRING)
        returned = annotations.pop("return")
        if returned not in {"None", f"{expected}{outbound_suffix}"}:
            violations.append(f"{method.__qualname__} отдаёт {returned}, ожидается {expected}{outbound_suffix}")

        violations.extend(
            f"{method.__qualname__} принимает {annotation}, ожидается {expected}{inbound_suffix}"
            for annotation in annotations.values()
            if annotation.endswith(inbound_suffix) and annotation != f"{expected}{inbound_suffix}"
        )

    return violations


def test_route_types_are_named_after_handler() -> None:
    """Модель тела или query и ``response_model`` роута — имя его функции в PascalCase, у админского — с ``Admin``."""
    routes = _routes()
    violations: list[str] = []
    for route, is_admin in routes:
        handler_name = route.name
        if handler_name.startswith(_FORBIDDEN_VERB_PREFIXES):
            violations.append(f"{route.path} {handler_name}: {_VERB_HINT}")

        expected = ("Admin" if is_admin else "") + _pascal_case(handler_name)
        named = [(model.__name__, f"{expected}Request") for model in _request_models(route.endpoint)]
        if route.response_model is not None:
            named.append((route.response_model.__name__, f"{expected}Response"))

        violations.extend(
            f"{route.path} {handler_name}: {actual}, ожидается {wanted}" for actual, wanted in named if actual != wanted
        )

    assert routes
    assert violations == []


def test_use_case_types_are_named_after_method() -> None:
    """``*Command`` и ``*Result`` метода сервиса — его имя в PascalCase; другого выхода, кроме ``None``, нет."""
    methods = _public_methods(pattern="*/application/services/*.py", class_suffix="Service")

    violations = _method_violations(methods, inbound_suffix="Command", outbound_suffix="Result")

    assert methods
    assert violations == []


def test_outbound_client_types_are_named_after_method() -> None:
    """``*Request`` и ``*Response`` метода порта исходящего клиента — его имя в PascalCase."""
    methods = _public_methods(pattern="*/application/ports/*_client.py", class_suffix="ClientPort")

    violations = _method_violations(methods, inbound_suffix="Request", outbound_suffix="Response")

    assert methods
    assert violations == []
