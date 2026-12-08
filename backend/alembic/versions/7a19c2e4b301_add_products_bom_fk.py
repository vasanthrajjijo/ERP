"""add_products_bom_fk

Revision ID: 7a19c2e4b301
Revises: 61326fa912d2
Create Date: 2026-12-08 10:15:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '7a19c2e4b301'
down_revision: Union[str, Sequence[str], None] = '61326fa912d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add deferred circular FK on products.bom_id for PostgreSQL."""
    if op.get_bind().dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_products_bom_id",
            "products",
            "bills_of_material",
            ["bom_id"],
            ["id"],
        )


def downgrade() -> None:
    """Drop deferred circular FK on products.bom_id for PostgreSQL."""
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint("fk_products_bom_id", "products", type_="foreignkey")
