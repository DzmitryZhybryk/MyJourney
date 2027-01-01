"""
Migration name: initial schema — one Postgres schema per domain: users (users, users_config, outbox_events), auth
(user_credentials, auth_sessions, refresh_tokens, challenges, auth_config, outbox_events, outbox_browser_messages), geo
(geo_cities, geo_places, geo_dataset_loads), journeys, media (media_config), backoffice (accounts)

Revision ID: e00067cc5c0e
Revises: None
Create Date: 2025-12-20 13:44:53.248832
"""

# pylint: disable=no-member,invalid-name

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e00067cc5c0e"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA users")
    op.create_table(
        "users",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=50), nullable=False),
        sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("marketing_emails_consent", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema="users",
    )
    op.create_table(
        "users_config",
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("version"),
        schema="users",
    )
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("event_name", sa.Text(), nullable=False),
        sa.Column("event_key", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        schema="users",
    )
    op.create_index(
        "ix_outbox_events_unsent",
        "outbox_events",
        ["id"],
        schema="users",
        postgresql_where=sa.text("sent_at IS NULL"),
    )
    op.execute("CREATE SCHEMA auth")
    op.create_table(
        "user_credentials",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("plan", sa.String(length=20), nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
        schema="auth",
    )
    # Уникальность email и username без учёта регистра.
    op.create_index(
        "ix_user_credentials_email_lower",
        "user_credentials",
        [sa.text("lower(email)")],
        unique=True,
        schema="auth",
    )
    op.create_index(
        "ix_user_credentials_username_lower",
        "user_credentials",
        [sa.text("lower(username)")],
        unique=True,
        schema="auth",
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["auth.user_credentials.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        schema="auth",
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"], schema="auth")
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"], schema="auth")
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_user_agent", sa.String(length=512), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["auth.auth_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
        schema="auth",
    )
    op.create_index("ix_refresh_tokens_session_id", "refresh_tokens", ["session_id"], schema="auth")
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"], schema="auth")
    op.create_table(
        "challenges",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("challenge_type", sa.String(length=32), nullable=False),
        sa.Column("code_ciphertext", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["auth.user_credentials.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        schema="auth",
    )
    # Один активный challenge данного типа на пользователя: композитный
    # партиальный unique-индекс по неиспользованным записям.
    op.create_index(
        "ix_challenges_active_user_id_type",
        "challenges",
        ["user_id", "challenge_type"],
        unique=True,
        schema="auth",
        postgresql_where=sa.text("used_at IS NULL"),
    )
    op.create_table(
        "auth_config",
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("config", postgresql.JSONB(none_as_null=True), nullable=False),
        sa.PrimaryKeyConstraint("version"),
        schema="auth",
    )
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("event_name", sa.Text(), nullable=False),
        sa.Column("event_key", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        schema="auth",
    )
    op.create_index(
        "ix_outbox_events_unsent",
        "outbox_events",
        ["id"],
        schema="auth",
        postgresql_where=sa.text("sent_at IS NULL"),
    )
    op.create_table(
        "outbox_browser_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        schema="auth",
    )

    # Газеттир городов: id выводит из external_id загрузчик датасетов (uuid5), база его не генерирует.
    op.execute("CREATE SCHEMA geo")
    op.execute("CREATE EXTENSION unaccent")
    # unaccent() объявлена STABLE (правила словаря можно подменить), а выражение индекса обязано быть
    # IMMUTABLE. Обёртка с явно указанным словарём берёт это обещание на себя: правка unaccent.rules
    # требует REINDEX индексов по geo.f_unaccent.
    op.execute(
        "CREATE FUNCTION geo.f_unaccent(text) RETURNS text "
        "LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT "
        "RETURN public.unaccent('public.unaccent'::regdictionary, $1)"
    )
    op.create_table(
        "geo_cities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("name_en", sa.String(length=200), nullable=False),
        sa.Column("name_ru", sa.String(length=200), nullable=True),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("latitude", sa.REAL(), nullable=False),
        sa.Column("longitude", sa.REAL(), nullable=False),
        sa.Column("population", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_id", name="uq_geo_cities_external_id"),
        schema="geo",
    )
    # Префиксный автокомплит starts_with(lower(geo.f_unaccent(name)), 'q') — btree text_pattern_ops
    # по тому же выражению берётся range-scan'ом для запроса любой длины (даже 1 символ).
    op.create_index(
        "ix_geo_cities_name_en_prefix",
        "geo_cities",
        [sa.text("lower(geo.f_unaccent(name_en)) text_pattern_ops")],
        schema="geo",
    )
    op.create_index(
        "ix_geo_cities_name_ru_prefix",
        "geo_cities",
        [sa.text("lower(geo.f_unaccent(name_ru)) text_pattern_ops")],
        schema="geo",
    )

    op.create_table(
        "geo_places",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("name_en", sa.String(length=200), nullable=False),
        sa.Column("name_ru", sa.String(length=200), nullable=True),
        sa.Column("country_codes", sa.ARRAY(sa.String(length=2)), nullable=False),
        sa.Column("latitude", sa.REAL(), nullable=False),
        sa.Column("longitude", sa.REAL(), nullable=False),
        sa.Column("notability", sa.Integer(), nullable=False),
        sa.CheckConstraint("cardinality(country_codes) >= 1", name="ck_geo_places_country_codes_not_empty"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_id", name="uq_geo_places_external_id"),
        schema="geo",
    )
    op.create_index(
        "ix_geo_places_name_en_prefix",
        "geo_places",
        [sa.text("lower(geo.f_unaccent(name_en)) text_pattern_ops")],
        schema="geo",
    )
    op.create_index(
        "ix_geo_places_name_ru_prefix",
        "geo_places",
        [sa.text("lower(geo.f_unaccent(name_ru)) text_pattern_ops")],
        schema="geo",
    )

    # Журнал загрузок датасетов газеттира.
    op.create_table(
        "geo_dataset_loads",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("name"),
        schema="geo",
    )

    # Поездки пользователей. Города — ссылки на справочник geo, без внешних ключей на geo и users:
    # это другие домены.
    op.execute("CREATE SCHEMA journeys")
    op.create_table(
        "journeys",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("origin_city_id", sa.Uuid(), nullable=False),
        sa.Column("origin_country_code", sa.String(length=2), nullable=False),
        sa.Column("origin_latitude", sa.REAL(), nullable=False),
        sa.Column("origin_longitude", sa.REAL(), nullable=False),
        sa.Column("destination_city_id", sa.Uuid(), nullable=False),
        sa.Column("destination_country_code", sa.String(length=2), nullable=False),
        sa.Column("destination_latitude", sa.REAL(), nullable=False),
        sa.Column("destination_longitude", sa.REAL(), nullable=False),
        sa.Column("transport_type", sa.String(length=20), nullable=False),
        sa.Column("distance_km", sa.SmallInteger(), nullable=False),
        sa.Column("traveled_year", sa.SmallInteger(), nullable=False),
        sa.Column("sort_key", sa.Text(collation="C"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema="journeys",
    )
    # Порядок поездок внутри года: ключ уникален среди неудалённых, индекс обслуживает и ленту.
    op.create_index(
        "ix_journeys_active_user_id_year_sort_key",
        "journeys",
        ["user_id", sa.text("traveled_year DESC"), "sort_key"],
        unique=True,
        schema="journeys",
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute("CREATE SCHEMA media")
    op.create_table(
        "media_config",
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("config", postgresql.JSONB(none_as_null=True), nullable=False),
        sa.PrimaryKeyConstraint("version"),
        schema="media",
    )
    op.execute("CREATE SCHEMA backoffice")
    op.execute("CREATE EXTENSION pg_trgm")
    op.create_table(
        "accounts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("plan", sa.String(), nullable=True),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("auth_version", sa.Integer(), nullable=True),
        sa.Column("display_name", sa.String(), nullable=True),
        sa.Column("marketing_emails_consent", sa.Boolean(), nullable=True),
        sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("users_version", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("user_id"),
        schema="backoffice",
    )
    op.create_index(
        "ix_accounts_registered_at_user_id",
        "accounts",
        [sa.text("registered_at DESC NULLS LAST"), sa.text("user_id DESC")],
        schema="backoffice",
    )
    op.create_index(
        "ix_accounts_email_trgm",
        "accounts",
        ["email"],
        schema="backoffice",
        postgresql_using="gin",
        postgresql_ops={"email": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_accounts_display_name_trgm",
        "accounts",
        ["display_name"],
        schema="backoffice",
        postgresql_using="gin",
        postgresql_ops={"display_name": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_accounts_display_name_trgm", table_name="accounts", schema="backoffice")
    op.drop_index("ix_accounts_email_trgm", table_name="accounts", schema="backoffice")
    op.drop_index("ix_accounts_registered_at_user_id", table_name="accounts", schema="backoffice")
    op.drop_table("accounts", schema="backoffice")
    op.execute("DROP EXTENSION pg_trgm")
    op.execute("DROP SCHEMA backoffice")
    op.drop_table("media_config", schema="media")
    op.execute("DROP SCHEMA media")
    # journeys и таблицы geo создаются последними в upgrade — дропаются первыми.
    op.drop_index("ix_journeys_active_user_id_year_sort_key", table_name="journeys", schema="journeys")
    op.drop_table("journeys", schema="journeys")
    op.execute("DROP SCHEMA journeys")
    op.drop_table("geo_dataset_loads", schema="geo")
    op.drop_index("ix_geo_places_name_ru_prefix", table_name="geo_places", schema="geo")
    op.drop_index("ix_geo_places_name_en_prefix", table_name="geo_places", schema="geo")
    op.drop_table("geo_places", schema="geo")
    op.drop_index("ix_geo_cities_name_ru_prefix", table_name="geo_cities", schema="geo")
    op.drop_index("ix_geo_cities_name_en_prefix", table_name="geo_cities", schema="geo")
    op.drop_table("geo_cities", schema="geo")
    op.execute("DROP FUNCTION geo.f_unaccent(text)")
    op.execute("DROP EXTENSION unaccent")
    op.execute("DROP SCHEMA geo")
    op.drop_table("outbox_browser_messages", schema="auth")
    op.drop_index(
        "ix_outbox_events_unsent",
        table_name="outbox_events",
        schema="auth",
        postgresql_where=sa.text("sent_at IS NULL"),
    )
    op.drop_table("outbox_events", schema="auth")
    op.drop_table("auth_config", schema="auth")
    op.drop_index(
        "ix_challenges_active_user_id_type",
        table_name="challenges",
        schema="auth",
        postgresql_where=sa.text("used_at IS NULL"),
    )
    op.drop_table("challenges", schema="auth")
    op.drop_index("ix_refresh_tokens_expires_at", table_name="refresh_tokens", schema="auth")
    op.drop_index("ix_refresh_tokens_session_id", table_name="refresh_tokens", schema="auth")
    op.drop_table("refresh_tokens", schema="auth")
    op.drop_index("ix_auth_sessions_expires_at", table_name="auth_sessions", schema="auth")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions", schema="auth")
    op.drop_table("auth_sessions", schema="auth")
    op.drop_index("ix_user_credentials_username_lower", table_name="user_credentials", schema="auth")
    op.drop_index("ix_user_credentials_email_lower", table_name="user_credentials", schema="auth")
    op.drop_table("user_credentials", schema="auth")
    op.execute("DROP SCHEMA auth")
    op.drop_index(
        "ix_outbox_events_unsent",
        table_name="outbox_events",
        schema="users",
        postgresql_where=sa.text("sent_at IS NULL"),
    )
    op.drop_table("outbox_events", schema="users")
    op.drop_table("users_config", schema="users")
    op.drop_table("users", schema="users")
    op.execute("DROP SCHEMA users")
