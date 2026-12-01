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
_READ_VERB_PREFIXES: Final[tuple[str, ...]] = ("get_", "search_")
_VERB_HINT: Final[str] = "чтение называется get_, find_ — только у репозиториев"
_READ_HINT: Final[str] = "GET-роут читает: get_, а для текстового поиска search_"


def _import_modules(*, pattern: str, module_name_of: Callable[[Path], str]) -> tuple[ModuleType, ...]:
    return tuple(importlib.import_module(module_name_of(path)) for path in sorted(_APP_DIR.glob(pattern)))


def _pascal_case(snake_name: str) -> str:
    return "".join(part.capitalize() for part in snake_name.split("_"))


def _routes(module_name_of: Callable[[Path], str]) -> tuple[tuple[APIRoute, bool], ...]:
    """Роуты доменов с признаком «админский»."""
    modules = _import_modules(pattern="*/presentation/routes.py", module_name_of=module_name_of) + _import_modules(
        pattern="*/presentation/admin/routes.py",
        module_name_of=module_name_of,
    )
    return tuple(
        (route, ".presentation.admin." in module.__name__)
        for module in modules
        for router in vars(module).values()
        if isinstance(router, APIRouter)
        for route in router.routes
        if isinstance(route, APIRoute)
    )


def _parameter_types(endpoint: Callable[..., Any]) -> tuple[tuple[Any, bool], ...]:
    """Тип каждого параметра роута с признаком «зависимость»."""
    parameter_types: list[tuple[Any, bool]] = []
    for parameter in inspect.signature(endpoint).parameters.values():
        annotation, *metadata = (
            get_args(parameter.annotation) if get_origin(parameter.annotation) is Annotated else (parameter.annotation,)
        )
        parameter_types.append((annotation, any(isinstance(item, Depends) for item in metadata)))

    return tuple(parameter_types)


def _request_models(endpoint: Callable[..., Any]) -> tuple[type[BaseModel], ...]:
    """Модели тела и query-параметров роута; зависимости не в счёт."""
    return tuple(
        annotation
        for annotation, is_dependency in _parameter_types(endpoint)
        if not is_dependency and isinstance(annotation, type) and issubclass(annotation, BaseModel)
    )


def _services(endpoint: Callable[..., Any]) -> tuple[type, ...]:
    """Сервисы, которые роут получает зависимостью; у роута без use case их нет."""
    return tuple(
        annotation
        for annotation, is_dependency in _parameter_types(endpoint)
        if is_dependency and isinstance(annotation, type) and annotation.__name__.endswith("Service")
    )


def _public_methods(
    *,
    pattern: str,
    class_suffix: str,
    module_name_of: Callable[[Path], str],
) -> tuple[FunctionType, ...]:
    return tuple(
        method
        for module in _import_modules(pattern=pattern, module_name_of=module_name_of)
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


def test_route_handler_is_named_after_service_method(module_name_of: Callable[[Path], str]) -> None:
    """Роут, получающий сервис, называется как публичный метод этого сервиса."""
    routes = [(route, services) for route, _ in _routes(module_name_of) if (services := _services(route.endpoint))]

    violations = [
        f"{route.path} {route.name}: нет метода {route.name} у {', '.join(service.__name__ for service in services)}"
        for route, services in routes
        if not any(inspect.isfunction(getattr(service, route.name, None)) for service in services)
    ]

    assert routes
    assert violations == []


def test_get_route_handler_is_named_as_read(module_name_of: Callable[[Path], str]) -> None:
    """GET-роут use case называется через ``get_`` или ``search_``, вычисление без записи — тоже."""
    get_routes = [
        route for route, _ in _routes(module_name_of) if "GET" in (route.methods or ()) and _services(route.endpoint)
    ]

    violations = [
        f"{route.path} {route.name}: {_READ_HINT}"
        for route in get_routes
        if not route.name.startswith(_READ_VERB_PREFIXES)
    ]

    assert get_routes
    assert violations == []


def test_route_types_are_named_after_handler(module_name_of: Callable[[Path], str]) -> None:
    """Модель тела или query и ``response_model`` роута — имя его функции в PascalCase, у админского — с ``Admin``."""
    routes = _routes(module_name_of)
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


def test_use_case_types_are_named_after_method(module_name_of: Callable[[Path], str]) -> None:
    """``*Command`` и ``*Result`` метода сервиса — его имя в PascalCase; другого выхода, кроме ``None``, нет."""
    methods = _public_methods(
        pattern="*/application/services/*.py",
        class_suffix="Service",
        module_name_of=module_name_of,
    )

    violations = _method_violations(methods, inbound_suffix="Command", outbound_suffix="Result")

    assert methods
    assert violations == []


def test_outbound_client_types_are_named_after_method(module_name_of: Callable[[Path], str]) -> None:
    """``*Request`` и ``*Response`` метода порта исходящего клиента — его имя в PascalCase."""
    methods = _public_methods(
        pattern="*/application/ports/*_client.py",
        class_suffix="ClientPort",
        module_name_of=module_name_of,
    )

    violations = _method_violations(methods, inbound_suffix="Request", outbound_suffix="Response")

    assert methods
    assert violations == []
