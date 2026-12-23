"""
``apply_schema_async()`` не идемпотентен (``CREATE TABLE`` без ``IF NOT EXISTS``), поэтому шаг гейтит
применение по наличию таблицы ``procrastinate_jobs``.
"""

from app.shared.infra.procrastinate.component import ProcrastinateApp
from app.shared.infra.procrastinate.schema import ensure_procrastinate_schema


async def _procrastinate_jobs_oid(procrastinate_app: ProcrastinateApp) -> object:
    """Возвращает OID таблицы ``procrastinate_jobs`` или ``None``, если её нет."""
    result = await procrastinate_app.connector.execute_query_one_async(
        "SELECT to_regclass('procrastinate_jobs') AS table_oid",
    )
    return result["table_oid"]


async def test_ensure_procrastinate_schema_applies_then_is_idempotent(procrastinate_app: ProcrastinateApp) -> None:
    """Пустая БД → схема применяется; повторный вызов → no-op (не падает на дублирующих CREATE)."""
    assert await _procrastinate_jobs_oid(procrastinate_app) is None

    await ensure_procrastinate_schema(procrastinate_app)
    assert await _procrastinate_jobs_oid(procrastinate_app) is not None

    await ensure_procrastinate_schema(procrastinate_app)
    assert await _procrastinate_jobs_oid(procrastinate_app) is not None
