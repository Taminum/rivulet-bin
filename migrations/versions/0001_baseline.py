"""Baseline schema matching the e1ac0da application models.

On an empty database this creates all tables, columns, indexes and unique
constraints. On a pre-Alembic installation the tables already exist, so
``create_all(checkfirst=True)`` creates only missing tables and revision
0002 brings existing tables up to the baseline.
"""

from __future__ import annotations

from alembic import op

from migrations.schema import metadata as baseline_metadata

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    baseline_metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    baseline_metadata.drop_all(bind=op.get_bind(), checkfirst=True)
