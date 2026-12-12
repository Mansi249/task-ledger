"""Preserve task submission attempt history

Revision ID: 0f6aaab48711
Revises: 06bbb1037b30
Create Date: 2026-12-12 21:56:27.013156

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: Union[str, None] = "0f6aaab48711"
down_revision: Union[str, None] = "06bbb1037b30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    op.add_column(
        "task_submissions",
        sa.Column(
            "attempt_number",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
    )

    op.drop_constraint(
        "uq_task_developer_submission",
        "task_submissions",
        type_="unique",
    )

    op.create_unique_constraint(
        "uq_task_developer_attempt",
        "task_submissions",
        ["task_id", "developer_id", "attempt_number"],
    )

    op.create_check_constraint(
        "ck_task_submission_attempt_number",
        "task_submissions",
        "attempt_number >= 1",
    )

    op.create_index(
        "uq_task_developer_active_submission",
        "task_submissions",
        ["task_id", "developer_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('PENDING', 'APPROVED')"
        ),
    )


def downgrade() -> None:

    connection = op.get_bind()

    connection.execute(
        sa.text(
            "LOCK TABLE task_submissions "
            "IN ACCESS EXCLUSIVE MODE"
        )
    )

    multiple_attempts = connection.execute(
        sa.text("""
            SELECT 1
            FROM task_submissions
            GROUP BY task_id, developer_id
            HAVING COUNT(*) > 1
            LIMIT 1
        """)
    ).first()

    if multiple_attempts is not None:
        raise RuntimeError(
            "Cannot downgrade without losing submission history."
        )

    op.drop_index(
        "uq_task_developer_active_submission",
        table_name="task_submissions",
    )

    op.drop_constraint(
        "ck_task_submission_attempt_number",
        "task_submissions",
        type_="check",
    )

    op.drop_constraint(
        "uq_task_developer_attempt",
        "task_submissions",
        type_="unique",
    )

    op.create_unique_constraint(
        "uq_task_developer_submission",
        "task_submissions",
        ["task_id", "developer_id"],
    )

    op.drop_column(
        "task_submissions",
        "attempt_number",
    )