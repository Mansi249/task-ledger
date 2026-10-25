"""Add ledger reversal tracking.

Revision ID: 41f168058c2c
Revises: 6b1d74048045
Create Date: 2026-10-24 23:54:55.546498
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# Revision identifiers, used by Alembic.
revision: Union[str, None] = "41f168058c2c"
down_revision: Union[str, None] = "6b1d74048045"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # Link a reversal transaction to its original transaction.
    op.add_column(
        "ledger_transactions",
        sa.Column(
            "reversal_of_transaction_id",
            sa.UUID(),
            nullable=True,
        ),
    )

    # An original transaction may be reversed at most once.
    op.create_unique_constraint(
        "uq_ledger_transactions_reversal_of_transaction_id",
        "ledger_transactions",
        ["reversal_of_transaction_id"],
    )

    # Ensure every reversal references an existing transaction.
    op.create_foreign_key(
        "fk_ledger_transactions_reversal_of_transaction_id",
        "ledger_transactions",
        "ledger_transactions",
        ["reversal_of_transaction_id"],
        ["id"],
    )


def downgrade() -> None:
    # Remove the foreign key and unique constraint before the column.
    op.drop_constraint(
        "fk_ledger_transactions_reversal_of_transaction_id",
        "ledger_transactions",
        type_="foreignkey",
    )

    op.drop_constraint(
        "uq_ledger_transactions_reversal_of_transaction_id",
        "ledger_transactions",
        type_="unique",
    )

    op.drop_column(
        "ledger_transactions",
        "reversal_of_transaction_id",
    )