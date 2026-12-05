import subprocess
from collections.abc import Callable

import sqlalchemy as sa

from app.shared.settings import PostgresSettings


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


def test_migrations_upgrade_head_matches_models(
    empty_database_settings: PostgresSettings,
    run_module: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    """Миграции с нуля → ``alembic check`` без расхождений; схема procrastinate рядом не предлагается к удалению."""
    for command in (("alembic", "upgrade", "head"), ("app.shared.infra.procrastinate",)):
        completed = run_module(command=command, settings=empty_database_settings)
        assert completed.returncode == 0, completed.stderr

    check = run_module(command=("alembic", "check"), settings=empty_database_settings)

    assert check.returncode == 0, check.stdout + check.stderr


def test_migrations_downgrade_base_drops_domain_schemas_then_upgrade_head_succeeds(
    empty_database_settings: PostgresSettings,
    run_module: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    """Откат до base снимает все схемы доменов, и миграции снова применяются с нуля."""
    upgrade = run_module(command=("alembic", "upgrade", "head"), settings=empty_database_settings)
    assert upgrade.returncode == 0, upgrade.stderr

    downgrade = run_module(command=("alembic", "downgrade", "base"), settings=empty_database_settings)
    schemas_after_downgrade = _schemas(empty_database_settings)
    upgrade_again = run_module(command=("alembic", "upgrade", "head"), settings=empty_database_settings)

    assert downgrade.returncode == 0, downgrade.stderr
    assert schemas_after_downgrade == ("public",)
    assert upgrade_again.returncode == 0, upgrade_again.stderr
