"""Who cleared an alert and when, and the name a web form gives. Additive only.

Revision ID: 0026
Revises: 0025
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("alerts", sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("alerts", sa.Column("cleared_by", sa.String(120), nullable=True))
    op.add_column("cap_intake_enquiries", sa.Column("contact_name", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("cap_intake_enquiries", "contact_name")
    op.drop_column("alerts", "cleared_by")
    op.drop_column("alerts", "cleared_at")
