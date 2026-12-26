import pytest
import sqlalchemy as sa
from sqlalchemy.exc import NoReferencedTableError
from sqlalchemy.schema import CreateTable

from app.shared.infra.db.postgres.metadata import domain_metadata


def test_domain_metadata_index_from_column_flag_named_without_schema() -> None:
    """Таблица — в схеме домена, а индекс из ``index=True`` — ``ix_<таблица>_<колонка>`` без схемы, как в миграциях."""
    table = sa.Table("refresh_tokens", domain_metadata("auth"), sa.Column("user_id", sa.Uuid(), index=True))

    assert table.fullname == "auth.refresh_tokens"
    assert [index.name for index in table.indexes] == ["ix_refresh_tokens_user_id"]


def test_domain_metadata_foreign_key_into_other_domain_raises_no_referenced_table() -> None:
    """FK строкой на таблицу другого домена её не находит: у каждого домена своя метадата."""
    sa.Table("user_credentials", domain_metadata("auth"), sa.Column("user_id", sa.Uuid(), primary_key=True))
    journeys = sa.Table(
        "journeys",
        domain_metadata("journeys"),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth.user_credentials.user_id")),
    )

    with pytest.raises(NoReferencedTableError, match=r"auth\.user_credentials"):
        CreateTable(journeys).compile()
