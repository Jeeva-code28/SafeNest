"""Phase 4: Immutable Test Mode flag on replay_sessions.

Revision ID: 0004_phase4_test_mode
Revises: 0003_phase3_alert_deliveries
Create Date: 2026-12-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_phase4_test_mode"
down_revision = "0003_phase3_alert_deliveries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "replay_sessions" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("replay_sessions")}
    with op.batch_alter_table("replay_sessions") as batch_op:
        if "is_test" not in cols:
            batch_op.add_column(sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "replay_sessions" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("replay_sessions")}
    with op.batch_alter_table("replay_sessions") as batch_op:
        if "is_test" in cols:
            batch_op.drop_column("is_test")
