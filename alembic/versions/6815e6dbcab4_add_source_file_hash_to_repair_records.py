"""add source file hash to repair records

Revision ID: 6815e6dbcab4
Revises: bbf632628710
Create Date: 2026-11-25 21:11:51.263556

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6815e6dbcab4'
down_revision: Union[str, Sequence[str], None] = 'bbf632628710'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "repair_records",
        sa.Column(
            "source_file_hash",
            sa.String(length=64),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column(
        "repair_records",
        "source_file_hash",
    )