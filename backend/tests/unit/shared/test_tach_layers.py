"""
Guard: каждая связь в ``tach.toml`` идёт по слоям и между доменами только по принятым образцам.

tach проверяет код по объявленным связям, но сами связи пишутся руками: связь, добавленная ради
удобства (``application`` → чужой домен), прошла бы tach вместе с кодом. Здесь разрешённые формы
связей записаны таблицами, и каждая связь из ``tach.toml`` сверяется с ними.

В ``contracts`` домена модуль — каждый файл. Файл, не объявленный в ``tach.toml``, tach не проверяет вовсе и
импортировать его даёт кому угодно, поэтому объявление всех файлов проверяется отдельно.
"""

import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Final

import pytest

# tests/unit/shared/<этот файл> → backend/
_BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[3]
_TACH_TOML: Final[Path] = _BACKEND_DIR / "tach.toml"
_SHARED: Final[str] = "app.shared"
_SHARED_CONTRACTS: Final[str] = "app.shared.contracts"
_OUTBOX: Final[str] = "app.shared.outbox"
_DB_SESSION_DEPENDENCY: Final[str] = "app.shared.infra.db.postgres.dependency"
_DEVTOOLS: Final[str] = "devtools"

_HTTP_CONTRACTS: Final[frozenset[str]] = frozenset({"contracts.http", "contracts.admin"})
_MESSAGE_CONTRACTS: Final[frozenset[str]] = frozenset(
    {"contracts.browser_messages", "contracts.published_events", "contracts.consumed_events"}
)
_OWN_DOMAIN_TARGETS: Final[dict[str, frozenset[str]]] = {
    "exceptions": frozenset(),
    "domain": frozenset({"exceptions"}),
    "application": frozenset({"domain", "exceptions"}),
    **dict.fromkeys(_HTTP_CONTRACTS | _MESSAGE_CONTRACTS, frozenset({"domain", "exceptions"})),
    "infra": frozenset({"domain", "application", "exceptions"}) | _MESSAGE_CONTRACTS,
    "presentation": frozenset(
        {"domain", "application", "exceptions", "presentation.cookies", "presentation.dependencies"}
    )
    | _HTTP_CONTRACTS,
    "presentation.cookies": frozenset({"domain", "application", "exceptions"}),
    "presentation.dependencies": frozenset({"domain", "application", "infra", "exceptions", "presentation.cookies"}),
    "scripts": frozenset({"domain", "application", "infra", "exceptions"}),
}
_FOREIGN_DOMAIN_TARGETS: Final[dict[str, frozenset[str]]] = {
    "infra": frozenset({"application"}),
    "presentation.dependencies": frozenset({"application", "presentation.dependencies"}),
}
_DEVTOOLS_TARGETS: Final[frozenset[str]] = frozenset({"domain", "infra"})


def _tach_modules() -> dict[str, tuple[str, ...]]:
    """Модули из ``tach.toml`` и то, от чего каждый зависит."""
    tach_config = tomllib.loads(_TACH_TOML.read_text(encoding="utf-8"))
    return {module["path"]: tuple(module.get("depends_on", ())) for module in tach_config["modules"]}


def _tach_edges() -> tuple[tuple[str, str], ...]:
    return tuple((source, target) for source, targets in _tach_modules().items() for target in targets)


def _split_domain_layer(module_path: str) -> tuple[str, str]:
    """Домен и слой; у файла, объявленного отдельно, слой — вместе с именем файла (``contracts.http``)."""
    app_prefix, domain, layer = module_path.split(".", maxsplit=2)
    assert app_prefix == "app", f"не модуль домена: {module_path}"
    return domain, layer


def _is_allowed(*, source: str, target: str) -> bool:
    if source in {_SHARED, _SHARED_CONTRACTS}:
        return False

    if target == _SHARED:
        return True

    if source == _OUTBOX:
        return target == _SHARED_CONTRACTS

    target_domain, target_layer = _split_domain_layer(target)
    if source == _DEVTOOLS:
        return target_layer in _DEVTOOLS_TARGETS

    source_domain, source_layer = _split_domain_layer(source)
    if target == _OUTBOX:
        return source_layer == "infra"

    if target == _DB_SESSION_DEPENDENCY:
        return source_layer == "presentation.dependencies"

    if target == _SHARED_CONTRACTS:
        return source_layer in _MESSAGE_CONTRACTS

    if source_domain == target_domain:
        return target_layer in _OWN_DOMAIN_TARGETS[source_layer]

    return target_layer in _FOREIGN_DOMAIN_TARGETS.get(source_layer, frozenset())


@pytest.mark.parametrize(("source", "target"), _tach_edges())
def test_tach_edge_declared_in_toml_follows_layer_rules(source: str, target: str) -> None:
    """Каждая связь из ``tach.toml`` разрешена правилами слоёв и связей между доменами."""
    assert _is_allowed(source=source, target=target), f"{source} → {target} нарушает правила слоёв"


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("app.media.application", "app.users.application"),
        ("app.media.domain", "app.media.application"),
        ("app.media.application", "app.media.infra"),
        ("app.media.infra", "app.users.infra"),
        ("app.journeys.infra", "app.geo.presentation"),
        ("app.shared", "app.media.domain"),
        ("app.shared", "app.shared.outbox"),
        ("app.shared.outbox", "app.auth.infra"),
        ("app.auth.application", "app.shared.outbox"),
        ("app.auth.presentation", "app.shared.outbox"),
        ("devtools", "app.geo.presentation"),
        ("devtools", "app.shared.outbox"),
        ("devtools", "app.geo.contracts.http"),
        ("app.auth.infra", "app.auth.contracts.http"),
        ("app.auth.infra", "app.auth.contracts.admin"),
        ("app.auth.presentation", "app.auth.contracts.browser_messages"),
        ("app.auth.presentation", "app.auth.contracts.published_events"),
        ("app.auth.application", "app.auth.contracts.http"),
        ("app.auth.application", "app.auth.contracts.published_events"),
        ("app.backoffice.infra", "app.auth.contracts.published_events"),
        ("app.backoffice.contracts.consumed_events", "app.auth.contracts.published_events"),
        ("app.auth.domain", "app.auth.contracts.browser_messages"),
        ("app.auth.contracts.browser_messages", "app.auth.contracts.http"),
        ("app.auth.contracts.http", "app.auth.contracts.admin"),
        ("app.auth.contracts.http", "app.auth.application"),
        ("app.users.presentation", "app.auth.contracts.http"),
        ("app.auth.presentation", "app.auth.infra"),
        ("app.auth.presentation.cookies", "app.auth.infra"),
        ("app.journeys.presentation", "app.geo.application"),
        ("app.journeys.presentation", "app.geo.presentation.dependencies"),
        ("app.journeys.presentation.dependencies", "app.geo.infra"),
        ("app.journeys.presentation.dependencies", "app.geo.presentation"),
        ("app.journeys.infra", "app.geo.presentation.dependencies"),
        ("app.auth.presentation.dependencies", "app.auth.contracts.browser_messages"),
        ("app.auth.presentation", "app.shared.infra.db.postgres.dependency"),
        ("app.auth.infra", "app.shared.infra.db.postgres.dependency"),
        ("app.shared", "app.shared.infra.db.postgres.dependency"),
        ("devtools", "app.shared.infra.db.postgres.dependency"),
        ("app.shared.infra.db.postgres.dependency", "app.auth.infra"),
        ("app.users.contracts.http", "app.auth.contracts.http"),
        ("app.auth.contracts.http", "app.shared.contracts"),
        ("app.auth.infra", "app.shared.contracts"),
        ("app.shared", "app.shared.contracts"),
        ("app.shared.contracts", "app.shared"),
    ],
)
def test_tach_edge_breaking_layer_rules_is_rejected(source: str, target: str) -> None:
    """Связь против направления слоёв или в чужой домен не по образцу проверка отвергает."""
    assert not _is_allowed(source=source, target=target)


def test_tach_modules_include_every_contracts_file(module_name_of: Callable[[Path], str]) -> None:
    """Каждый непустой файл ``contracts`` домена объявлен в ``tach.toml``, ``__init__.py`` с реэкспортом тоже."""
    contracts_files = {
        module_name_of(path)
        for path in (_BACKEND_DIR / "app").glob("*/contracts/**/*.py")
        if path.stat().st_size > 0 and not path.is_relative_to(_BACKEND_DIR / "app" / "shared")
    }

    assert contracts_files
    assert contracts_files - _tach_modules().keys() == set()
