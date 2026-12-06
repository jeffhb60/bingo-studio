"""Portable relational schema. Business invariants belong to domain and repositories."""

from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class UserRow(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username_key", name="uq_users_username_key"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    username: Mapped[str] = mapped_column(String(128))
    username_key: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean)
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class UserPreferenceRow(Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint("history_limit >= 0 AND history_limit <= 50", name="ck_pref_history"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    site_title: Mapped[str] = mapped_column(String(128))
    tagline: Mapped[str] = mapped_column(String(256))
    accent: Mapped[str] = mapped_column(String(32))
    history_limit: Mapped[int] = mapped_column(Integer)


class GameDefinitionRow(Base):
    __tablename__ = "game_definitions"
    __table_args__ = (
        CheckConstraint(
            "(owner_id IS NULL AND shared_key IS NOT NULL) OR "
            "(owner_id IS NOT NULL AND shared_key IS NULL)",
            name="ck_definition_scope",
        ),
        UniqueConstraint("shared_key", name="uq_definition_shared_key"),
        Index("ix_definitions_owner", "owner_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    shared_key: Mapped[str | None] = mapped_column(String(64))
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class GameVersionRow(Base):
    __tablename__ = "game_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="ck_game_version_number"),
        UniqueConstraint("definition_id", "version_number", name="uq_game_version_number"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    definition_id: Mapped[UUID] = mapped_column(
        ForeignKey("game_definitions.id", ondelete="CASCADE")
    )
    version_number: Mapped[int] = mapped_column(Integer)
    definition_data: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True))
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class GameSessionRow(Base):
    __tablename__ = "game_sessions"
    __table_args__ = (
        CheckConstraint("revision >= 0", name="ck_session_revision"),
        UniqueConstraint("id", "owner_id", name="uq_session_owner"),
        Index("ix_sessions_owner", "owner_id"),
        Index("ix_sessions_version", "version_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    version_id: Mapped[UUID] = mapped_column(ForeignKey("game_versions.id", ondelete="RESTRICT"))
    revision: Mapped[int] = mapped_column(BigInteger)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    updated_at_us: Mapped[int] = mapped_column(BigInteger)


class GameRoundRow(Base):
    __tablename__ = "game_rounds"
    __table_args__ = (
        CheckConstraint("round_number > 0", name="ck_round_number"),
        UniqueConstraint("session_id", "round_number", name="uq_round_number"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("game_sessions.id", ondelete="CASCADE"))
    round_number: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True), deferred=True)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    updated_at_us: Mapped[int] = mapped_column(BigInteger)


class CommandReceiptRow(Base):
    __tablename__ = "command_receipts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "actor_id"],
            ["game_sessions.id", "game_sessions.owner_id"],
            name="fk_receipt_session_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("expected_revision >= 0", name="ck_receipt_revision"),
        CheckConstraint("length(payload_digest) = 64", name="ck_receipt_digest_length"),
    )

    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    request_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    command: Mapped[str] = mapped_column(String(32))
    expected_revision: Mapped[int] = mapped_column(BigInteger)
    payload_digest: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True), deferred=True)
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class LoginSessionRow(Base):
    __tablename__ = "login_sessions"
    __table_args__ = (
        CheckConstraint("length(token_digest) = 64", name="ck_login_digest_length"),
        CheckConstraint("expires_at_us > created_at_us", name="ck_login_expiry"),
        Index("ix_login_sessions_user", "user_id"),
        Index("ix_login_sessions_expiry", "expires_at_us"),
    )

    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    expires_at_us: Mapped[int] = mapped_column(BigInteger)
