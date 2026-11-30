"""Add original_source_path to documents for folder import provenance.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29 21:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("original_source_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "original_source_path")
