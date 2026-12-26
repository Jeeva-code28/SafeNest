"""Phase 3: Alert delivery tracking and alert lat/lon/is_test columns.

Revision ID: 0003_phase3_alert_deliveries
Revises: 0002_phase2_onboarding
Create Date: 2026-12-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_phase3_alert_deliveries"
down_revision = "0002_phase2_onboarding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "alerts" in tables:
        cols = {c["name"] for c in inspector.get_columns("alerts")}
        with op.batch_alter_table("alerts") as batch_op:
            if "is_test" not in cols:
                batch_op.add_column(sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()))
            if "latitude" not in cols:
                batch_op.add_column(sa.Column("latitude", sa.Float(), nullable=True))
            if "longitude" not in cols:
                batch_op.add_column(sa.Column("longitude", sa.Float(), nullable=True))

    if "alert_deliveries" not in tables:
        op.create_table(
            "alert_deliveries",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("alert_id", sa.String(length=36), sa.ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("channel", sa.String(length=16), nullable=False),
            sa.Column("recipient", sa.String(length=128), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False, server_default="mock"),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("provider_message_id", sa.String(length=128), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("alert_id", "channel", "recipient", name="uq_alert_deliveries_alert_channel_recipient"),
        )
        op.create_index("ix_alert_deliveries_alert_id", "alert_deliveries", ["alert_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "alert_deliveries" in tables:
        op.drop_table("alert_deliveries")
    if "alerts" in tables:
        cols = {c["name"] for c in inspector.get_columns("alerts")}
        with op.batch_alter_table("alerts") as batch_op:
            if "longitude" in cols:
                batch_op.drop_column("longitude")
            if "latitude" in cols:
                batch_op.drop_column("latitude")
            if "is_test" in cols:
                batch_op.drop_column("is_test")
