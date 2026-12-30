"""add iaec_meeting.agenda_discussions

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-30

"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e1f2a3b4c5d6"
down_revision = "d0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {col["name"] for col in inspector.get_columns("iaec_meeting")}
    if "agenda_discussions" not in existing:
        op.add_column(
            "iaec_meeting",
            sa.Column("agenda_discussions", sa.JSON(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {col["name"] for col in inspector.get_columns("iaec_meeting")}
    if "agenda_discussions" in existing:
        op.drop_column("iaec_meeting", "agenda_discussions")
