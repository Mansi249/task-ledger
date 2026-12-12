"""backfill legacy workspace budgets

Revision ID: b1817d68e7f2
Revises: 52c76853ca92
Create Date: 2026-12-12 22:38:59.103481

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: Union[str, None] = "b1817d68e7f2"
down_revision: Union[str, None] = "52c76853ca92"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # Recover historical task reward amounts.
    op.execute("""
        UPDATE tasks AS t
        SET reward_points = r.amount
        FROM task_rewards AS r
        WHERE r.task_id = t.id
          AND t.reward_points IS NULL
    """)

    # Recover original workspace budgets from
    # remaining treasury points and awarded rewards.
    op.execute("""
        UPDATE workspaces AS w
        SET initial_budget = a.balance + COALESCE(
            (
                SELECT SUM(r.amount)
                FROM task_rewards AS r
                JOIN tasks AS t ON t.id = r.task_id
                WHERE t.workspace_id = w.id
            ),
            0
        )
        FROM ledger_accounts AS a
        WHERE a.workspace_id = w.id
          AND a.account_type = 'TREASURY'
          AND w.initial_budget IS NULL
    """)


def downgrade() -> None:
    # Preserve historical financial data.
    pass