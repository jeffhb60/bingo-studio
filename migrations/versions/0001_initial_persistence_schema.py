"""initial persistence schema

Revision ID: 0001
Revises: none
Create Date: 2026-12-06 03:16:55.981757
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=128), nullable=False),
        sa.Column("username_key", sa.String(length=128), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username_key", name="uq_users_username_key"),
    )
    op.create_table(
        "game_definitions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("shared_key", sa.String(length=64), nullable=True),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "(owner_id IS NULL AND shared_key IS NOT NULL) OR "
            "(owner_id IS NOT NULL AND shared_key IS NULL)",
            name="ck_definition_scope",
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shared_key", name="uq_definition_shared_key"),
    )
    op.create_index("ix_definitions_owner", "game_definitions", ["owner_id"], unique=False)
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("site_title", sa.String(length=128), nullable=False),
        sa.Column("tagline", sa.String(length=256), nullable=False),
        sa.Column("accent", sa.String(length=32), nullable=False),
        sa.Column("history_limit", sa.Integer(), nullable=False),
        sa.CheckConstraint("history_limit >= 0 AND history_limit <= 50", name="ck_pref_history"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "game_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("definition_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("definition_data", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("version_number > 0", name="ck_game_version_number"),
        sa.ForeignKeyConstraint(["definition_id"], ["game_definitions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("definition_id", "version_number", name="uq_game_version_number"),
    )
    op.create_table(
        "game_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.Column("updated_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("revision >= 0", name="ck_session_revision"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["version_id"], ["game_versions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "owner_id", name="uq_session_owner"),
    )
    op.create_index("ix_sessions_owner", "game_sessions", ["owner_id"], unique=False)
    op.create_index("ix_sessions_version", "game_sessions", ["version_id"], unique=False)
    op.create_table(
        "command_receipts",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("command", sa.String(length=32), nullable=False),
        sa.Column("expected_revision", sa.BigInteger(), nullable=False),
        sa.Column("payload_digest", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("expected_revision >= 0", name="ck_receipt_revision"),
        sa.CheckConstraint("length(payload_digest) = 64", name="ck_receipt_digest_length"),
        sa.ForeignKeyConstraint(
            ["session_id", "actor_id"],
            ["game_sessions.id", "game_sessions.owner_id"],
            name="fk_receipt_session_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("session_id", "actor_id", "request_id"),
    )
    op.create_table(
        "game_rounds",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.Column("updated_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("round_number > 0", name="ck_round_number"),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "round_number", name="uq_round_number"),
    )


def downgrade() -> None:
    op.drop_table("game_rounds")
    op.drop_table("command_receipts")
    op.drop_index("ix_sessions_version", table_name="game_sessions")
    op.drop_index("ix_sessions_owner", table_name="game_sessions")
    op.drop_table("game_sessions")
    op.drop_table("game_versions")
    op.drop_table("user_preferences")
    op.drop_index("ix_definitions_owner", table_name="game_definitions")
    op.drop_table("game_definitions")
    op.drop_table("users")
