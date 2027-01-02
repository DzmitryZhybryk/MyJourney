"""
Guard: импорт ``application`` и ``domain`` любого домена не тянет FastAPI, Starlette, SQLAlchemy и настройки
приложения, а точки входа фоновых процессов и база HTTP-схем — FastAPI и Starlette. ``application`` и
``domain`` не импортируют и формы обмена с пакетом исходящих сообщений: ``contracts`` и outbox.

tach этого не видит: он сверяет только связи между нашими модулями, а импорт под ``TYPE_CHECKING``
пропускает. Фреймворки приходят не из кода слоёв, а транзитивно — через
``__init__`` shared-пакета, реэкспортирующего адаптер рядом с портом. Проверка идёт в чистом
интерпретаторе (``-I``), потому что в процессе pytest эти библиотеки уже загружены другими тестами;
``cwd`` — пустой каталог, чтобы настройки не прочитали ``.env``. Список модулей строится по файлам, а
не импортом пакетов: импорт пакета сам и есть проверяемое действие. Время ограничено потолком
unit-уровня. Импорты форм обмена читаются из исходника, поэтому видны и те, что под ``TYPE_CHECKING``.
"""

import ast
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Final

import pytest

# tests/unit/shared/<этот файл> → backend/
_BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[3]
_FRAMEWORKS: Final[tuple[str, ...]] = ("fastapi", "starlette", "sqlalchemy")
_LAYERS: Final[tuple[str, ...]] = ("application", "domain")
_WEB_FRAMEWORKS: Final[tuple[str, ...]] = ("fastapi", "starlette")
_EXCHANGE_PACKAGE: Final[re.Pattern[str]] = re.compile(r"app\.(\w+\.contracts|shared\.outbox)\b")

_CHILD_CODE: Final[str] = """
import importlib
import json
import sys

sys.path.insert(0, sys.argv[1])
frameworks = json.loads(sys.argv[2])
for module_name in sys.argv[3:]:
    importlib.import_module(module_name)

print(json.dumps([name for name in frameworks if name in sys.modules]))
"""


def _layer_files() -> tuple[Path, ...]:
    return tuple(sorted(path for layer in _LAYERS for path in (_BACKEND_DIR / "app").glob(f"*/{layer}/**/*.py")))


def _imported_names(path: Path) -> frozenset[str]:
    """Импорты файла на любой глубине: модуль у ``import``, ``модуль.имя`` у ``from … import``."""
    imported: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.update(f"{node.module}.{alias.name}" for alias in node.names)

    return frozenset(imported)


def _frameworks_loaded_by(module_names: list[str], frameworks: tuple[str, ...], cwd: Path) -> list[str]:
    """Импортирует модули в чистом интерпретаторе и возвращает загруженные из ``frameworks``."""
    completed = subprocess.run(  # noqa: S603 — интерпретатор этого же процесса, аргументы — пути из репозитория
        [sys.executable, "-I", "-c", _CHILD_CODE, str(_BACKEND_DIR), json.dumps(frameworks), *module_names],
        cwd=cwd,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    loaded: list[str] = json.loads(completed.stdout)
    return loaded


def test_application_and_domain_import_without_web_and_orm_frameworks(
    tmp_path: Path,
    module_name_of: Callable[[Path], str],
) -> None:
    """Импорт всех модулей application/ и domain/ в чистом интерпретаторе не грузит FastAPI, Starlette, SQLAlchemy."""
    module_names = sorted(module_name_of(path) for path in _layer_files())

    assert module_names, "не найдено ни одного модуля application/ или domain/ — сломан поиск файлов"
    loaded = _frameworks_loaded_by(module_names, _FRAMEWORKS, tmp_path)
    assert loaded == [], f"загружены фреймворки при импорте {len(module_names)} модулей"


def test_application_and_domain_import_without_settings(
    tmp_path: Path,
    module_name_of: Callable[[Path], str],
) -> None:
    """Импорт всех модулей application/ и domain/ в чистом интерпретаторе не читает настройки приложения."""
    module_names = sorted(module_name_of(path) for path in _layer_files())

    assert module_names
    assert _frameworks_loaded_by(module_names, ("app.shared.settings",), tmp_path) == []


def test_application_and_domain_import_no_contracts_or_outbox() -> None:
    """Модули application/ и domain/ не знают форм обмена: ответ собирает presentation, сообщение — infra домена."""
    paths = _layer_files()

    violations = [
        f"{path.relative_to(_BACKEND_DIR)}: {name}"
        for path in paths
        for name in sorted(_imported_names(path))
        if _EXCHANGE_PACKAGE.match(name)
    ]

    assert paths
    assert violations == []


# Чистый интерпретатор грузит воркер целиком, SQLAlchemy и aiobotocore включительно: ~0,8 с, а в первом прогоне
# на свежем venv, пока у библиотек нет .pyc, — до 3,7 с.
@pytest.mark.timeout(5)
@pytest.mark.parametrize(
    "module_name",
    [
        "app.entrypoints.task_worker",
        "app.entrypoints.event_worker",
        "app.entrypoints.event_redrive",
        "app.entrypoints.browser_message_worker",
    ],
)
def test_background_entry_point_imports_without_web_frameworks(module_name: str, tmp_path: Path) -> None:
    """Импорт точки входа фонового процесса в чистом интерпретаторе не грузит FastAPI и Starlette."""
    assert _frameworks_loaded_by([module_name], _WEB_FRAMEWORKS, tmp_path) == []


def test_schemas_base_imports_without_web_frameworks(tmp_path: Path) -> None:
    """Импорт базы HTTP-схем в чистом интерпретаторе не грузит FastAPI и Starlette."""
    assert _frameworks_loaded_by(["app.shared.schemas.base"], _WEB_FRAMEWORKS, tmp_path) == []
