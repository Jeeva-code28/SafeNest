"""Phase 2: Onboarding fields on users/contacts and otp_verifications table.

Revision ID: 0002_phase2_onboarding
Revises: 0001_phase1_firebase_auth
Create Date: 2026-12-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_phase2_onboarding"
down_revision = "0001_phase1_firebase_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "users" in tables:
        cols = {c["name"] for c in inspector.get_columns("users")}
        with op.batch_alter_table("users") as batch_op:
            if "phone_e164" not in cols:
                batch_op.add_column(sa.Column("phone_e164", sa.String(length=20), nullable=True))
            if "phone_verified" not in cols:
                batch_op.add_column(
                    sa.Column("phone_verified", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if "onboarding_completed" not in cols:
                batch_op.add_column(
                    sa.Column("onboarding_completed", sa.Boolean(), nullable=False, server_default=sa.false())
                )

    if "contacts" in tables:
        cols = {c["name"] for c in inspector.get_columns("contacts")}
        with op.batch_alter_table("contacts") as batch_op:
            if "phone_verified" not in cols:
                batch_op.add_column(
                    sa.Column("phone_verified", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if "verified_at" not in cols:
                batch_op.add_column(sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))

    if "otp_verifications" not in tables:
        op.create_table(
            "otp_verifications",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("purpose", sa.String(length=32), nullable=False),
            sa.Column("phone_e164", sa.String(length=20), nullable=False),
            sa.Column("provider", sa.String(length=24), nullable=False, server_default="mock"),
            sa.Column("provider_sid", sa.String(length=128), nullable=True),
            sa.Column("code_hash", sa.String(length=64), nullable=True),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_otp_verifications_user_id", "otp_verifications", ["user_id"])
        op.create_index("ix_otp_verifications_phone_e164", "otp_verifications", ["phone_e164"])
        op.create_index("ix_otp_user_phone_created", "otp_verifications", ["user_id", "phone_e164", "created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "otp_verifications" in tables:
        op.drop_table("otp_verifications")

    if "contacts" in tables:
        cols = {c["name"] for c in inspector.get_columns("contacts")}
        with op.batch_alter_table("contacts") as batch_op:
            if "verified_at" in cols:
                batch_op.drop_column("verified_at")
            if "phone_verified" in cols:
                batch_op.drop_column("phone_verified")

    if "users" in tables:
        cols = {c["name"] for c in inspector.get_columns("users")}
        with op.batch_alter_table("users") as batch_op:
            if "onboarding_completed" in cols:
                batch_op.drop_column("onboarding_completed")
            if "phone_verified" in cols:
                batch_op.drop_column("phone_verified")
            if "phone_e164" in cols:
                batch_op.drop_column("phone_e164")
