"""
Каждая команда — отдельный процесс, как при развёртывании: ``env.py`` регистрирует плагин сравнения при импорте и
второй раз в том же процессе не загружается.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Final

import sqlalchemy as sa

from app.shared.settings import PostgresSettings

_BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[4]


def _run(*, command: tuple[str, ...], settings: PostgresSettings) -> subprocess.CompletedProcess[str]:
    """Запускает модуль Python отдельным процессом на базу из ``settings``."""
    return subprocess.run(  # noqa: S603 — интерпретатор этого же процесса, аргументы — константы теста
        [sys.executable, "-m", *command],
        cwd=_BACKEND_DIR,
        env=os.environ
        | {
            "POSTGRES_HOST": settings.POSTGRES_HOST,
            "POSTGRES_PORT": str(settings.POSTGRES_PORT),
            "POSTGRES_USER": settings.POSTGRES_USER,
            "POSTGRES_PASSWORD": settings.POSTGRES_PASSWORD.get_secret_value(),
            "POSTGRES_DB": settings.POSTGRES_DB,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def _schemas(settings: PostgresSettings) -> tuple[str, ...]:
    """Несистемные схемы базы по алфавиту."""
    engine = sa.create_engine(settings.postgres_dsn)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                sa.text(
                    "SELECT nspname FROM pg_namespace "
                    "WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' ORDER BY nspname"
                )
            )
            return tuple(row.nspname for row in rows)
    finally:
        engine.dispose()


def test_migrations_upgrade_head_matches_models(empty_database_settings: PostgresSettings) -> None:
    """Миграции с нуля → ``alembic check`` без расхождений; схема procrastinate рядом не предлагается к удалению."""
    for command in (("alembic", "upgrade", "head"), ("app.shared.infra.procrastinate",)):
        completed = _run(command=command, settings=empty_database_settings)
        assert completed.returncode == 0, completed.stderr

    check = _run(command=("alembic", "check"), settings=empty_database_settings)

    assert check.returncode == 0, check.stdout + check.stderr


def test_migrations_downgrade_base_drops_domain_schemas_then_upgrade_head_succeeds(
    empty_database_settings: PostgresSettings,
) -> None:
    """Откат до base снимает все схемы доменов, и миграции снова применяются с нуля."""
    upgrade = _run(command=("alembic", "upgrade", "head"), settings=empty_database_settings)
    assert upgrade.returncode == 0, upgrade.stderr

    downgrade = _run(command=("alembic", "downgrade", "base"), settings=empty_database_settings)
    schemas_after_downgrade = _schemas(empty_database_settings)
    upgrade_again = _run(command=("alembic", "upgrade", "head"), settings=empty_database_settings)

    assert downgrade.returncode == 0, downgrade.stderr
    assert schemas_after_downgrade == ("public",)
    assert upgrade_again.returncode == 0, upgrade_again.stderr
