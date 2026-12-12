"""Add fixed workspace budget and task rewards

Revision ID: 52c76853ca92
Revises: 0f6aaab48711
Create Date: 2026-12-12 22:26:21.895905
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: Union[str, None] = "52c76853ca92"
down_revision: Union[str, None] = "0f6aaab48711"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column(
            "initial_budget",
            sa.Numeric(precision=15, scale=2),
            nullable=True,
        ),
    )

    op.add_column(
        "tasks",
        sa.Column(
            "reward_points",
            sa.Numeric(precision=15, scale=2),
            nullable=True,
        ),
    )

    op.create_check_constraint(
        "ck_workspace_initial_budget",
        "workspaces",
        "initial_budget >= 0",
    )

    op.create_check_constraint(
        "ck_task_reward_points",
        "tasks",
        "reward_points > 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_task_reward_points",
        "tasks",
        type_="check",
    )

    op.drop_constraint(
        "ck_workspace_initial_budget",
        "workspaces",
        type_="check",
    )

    op.drop_column("tasks", "reward_points")
    op.drop_column("workspaces", "initial_budget")