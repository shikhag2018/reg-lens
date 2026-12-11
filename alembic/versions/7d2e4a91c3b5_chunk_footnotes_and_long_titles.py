"""chunk footnotes and long official titles

Revision ID: 7d2e4a91c3b5
Revises: 5cb3275d3e3e
Create Date: 2026-12-11 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '7d2e4a91c3b5'
down_revision: Union[str, Sequence[str], None] = '5cb3275d3e3e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'chunks',
        sa.Column(
            'footnotes',
            postgresql.ARRAY(sa.Text()),
            server_default='{}',
            nullable=False,
        ),
    )
    op.alter_column(
        'documents',
        'official_title',
        existing_type=sa.String(length=500),
        type_=sa.Text(),
        existing_nullable=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        'documents',
        'official_title',
        existing_type=sa.Text(),
        type_=sa.String(length=500),
        existing_nullable=False,
    )
    op.drop_column('chunks', 'footnotes')
