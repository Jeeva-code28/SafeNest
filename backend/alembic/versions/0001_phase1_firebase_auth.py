"""Phase 1: Firebase Authentication fields on users table.

Revision ID: 0001_phase1_firebase_auth
Revises:
Create Date: 2026-12-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_phase1_firebase_auth"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "users" not in inspector.get_table_names():
        return

    columns = {col["name"]: col for col in inspector.get_columns("users")}
    indexes = {idx["name"] for idx in inspector.get_indexes("users")}

    with op.batch_alter_table("users") as batch_op:
        if "firebase_uid" not in columns:
            batch_op.add_column(sa.Column("firebase_uid", sa.String(length=128), nullable=True))
        if "password_hash" in columns and not columns["password_hash"]["nullable"]:
            batch_op.alter_column("password_hash", existing_type=sa.String(length=255), nullable=True)

    if "ix_users_firebase_uid" not in indexes:
        op.create_index("ix_users_firebase_uid", "users", ["firebase_uid"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "users" not in inspector.get_table_names():
        return

    indexes = {idx["name"] for idx in inspector.get_indexes("users")}
    if "ix_users_firebase_uid" in indexes:
        op.drop_index("ix_users_firebase_uid", table_name="users")

    columns = {col["name"]: col for col in inspector.get_columns("users")}
    with op.batch_alter_table("users") as batch_op:
        if "firebase_uid" in columns:
            batch_op.drop_column("firebase_uid")
