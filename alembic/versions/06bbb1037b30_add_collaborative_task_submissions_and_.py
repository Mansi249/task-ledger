"""Add collaborative task submissions and points rewards

Revision ID: 06bbb1037b30
Revises: 41f168058c2c
Create Date: 2026-12-12 19:54:30.889794
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: Union[str, None] = "06bbb1037b30"
down_revision: Union[str, None] = "41f168058c2c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    # --------------------------------------------------
    # WORKSPACE JOIN REQUESTS
    # --------------------------------------------------

    op.create_table(
        "workspace_join_requests",

        sa.Column(
            "id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "workspace_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "user_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "status", sa.String(length=20), nullable=False
        ),

        sa.Column(
            "created_at", sa.DateTime(), nullable=False
        ),

        sa.Column(
            "reviewed_at", sa.DateTime(), nullable=True
        ),

        sa.Column(
            "reviewed_by", sa.UUID(), nullable=True
        ),

        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_workspace_join_request_status",
        ),

        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            ondelete="SET NULL",
        ),

        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),

        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            ondelete="CASCADE",
        ),

        sa.PrimaryKeyConstraint("id"),

        sa.UniqueConstraint(
            "user_id",
            "workspace_id",
            name="uq_workspace_join_request",
        ),
    )

    op.create_index(
        op.f("ix_workspace_join_requests_user_id"),
        "workspace_join_requests",
        ["user_id"],
        unique=False,
    )

    op.create_index(
        op.f("ix_workspace_join_requests_workspace_id"),
        "workspace_join_requests",
        ["workspace_id"],
        unique=False,
    )

    # --------------------------------------------------
    # TASK SUBMISSIONS
    # --------------------------------------------------

    op.create_table(
        "task_submissions",

        sa.Column(
            "id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "task_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "developer_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "submission_url",
            sa.String(length=2048),
            nullable=False,
        ),

        sa.Column(
            "notes", sa.String(), nullable=True
        ),

        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "submitted_at",
            sa.DateTime(),
            nullable=False,
        ),

        sa.Column(
            "reviewed_at",
            sa.DateTime(),
            nullable=True,
        ),

        sa.Column(
            "reviewed_by",
            sa.UUID(),
            nullable=True,
        ),

        sa.Column(
            "review_feedback",
            sa.String(),
            nullable=True,
        ),

        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_task_submission_status",
        ),

        sa.ForeignKeyConstraint(
            ["developer_id"],
            ["users.id"],
        ),

        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
        ),

        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            ondelete="CASCADE",
        ),

        sa.PrimaryKeyConstraint("id"),

        sa.UniqueConstraint(
            "task_id",
            "developer_id",
            name="uq_task_developer_submission",
        ),
    )

    op.create_index(
        op.f("ix_task_submissions_developer_id"),
        "task_submissions",
        ["developer_id"],
        unique=False,
    )

    op.create_index(
        op.f("ix_task_submissions_task_id"),
        "task_submissions",
        ["task_id"],
        unique=False,
    )

    # --------------------------------------------------
    # TASK REWARDS
    # --------------------------------------------------

    op.create_table(
        "task_rewards",

        sa.Column(
            "id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "task_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "submission_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "developer_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "transaction_id", sa.UUID(), nullable=False
        ),

        sa.Column(
            "awarded_by", sa.UUID(), nullable=False
        ),

        sa.Column(
            "amount",
            sa.Numeric(precision=15, scale=2),
            nullable=False,
        ),

        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
        ),

        sa.CheckConstraint(
            "amount > 0",
            name="ck_task_reward_positive_amount",
        ),

        sa.ForeignKeyConstraint(
            ["awarded_by"],
            ["users.id"],
        ),

        sa.ForeignKeyConstraint(
            ["developer_id"],
            ["users.id"],
        ),

        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["task_submissions.id"],
        ),

        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
        ),

        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["ledger_transactions.id"],
        ),

        sa.PrimaryKeyConstraint("id"),

        sa.UniqueConstraint("submission_id"),

        sa.UniqueConstraint("task_id"),

        sa.UniqueConstraint("transaction_id"),
    )

    op.create_index(
        op.f("ix_task_rewards_developer_id"),
        "task_rewards",
        ["developer_id"],
        unique=False,
    )

    # --------------------------------------------------
    # EXTEND EXISTING LEDGER ACCOUNTS
    # --------------------------------------------------

    op.add_column(
        "ledger_accounts",
        sa.Column(
            "owner_id",
            sa.UUID(),
            nullable=True,
        ),
    )

    op.add_column(
        "ledger_accounts",
        sa.Column(
            "account_type",
            sa.String(length=20),
            server_default="LEGACY",
            nullable=False,
        ),
    )

    op.create_index(
        op.f("ix_ledger_accounts_owner_id"),
        "ledger_accounts",
        ["owner_id"],
        unique=False,
    )

    op.create_unique_constraint(
        "uq_workspace_developer_account",
        "ledger_accounts",
        ["workspace_id", "owner_id"],
    )

    op.create_index(
        "uq_workspace_treasury",
        "ledger_accounts",
        ["workspace_id"],
        unique=True,
        postgresql_where=sa.text(
            "account_type = 'TREASURY'"
        ),
    )

    # Account ownership constraint missed by autogenerate.

    op.create_check_constraint(
        "ck_ledger_account_ownership",
        "ledger_accounts",
        """
        (account_type = 'LEGACY' AND owner_id IS NULL)
        OR
        (account_type = 'TREASURY' AND owner_id IS NULL)
        OR
        (account_type = 'DEVELOPER' AND owner_id IS NOT NULL)
        """,
    )

    # Explicitly named foreign keys.

    op.create_foreign_key(
        "fk_ledger_accounts_workspace_id",
        "ledger_accounts",
        "workspaces",
        ["workspace_id"],
        ["id"],
    )

    op.create_foreign_key(
        "fk_ledger_accounts_owner_id",
        "ledger_accounts",
        "users",
        ["owner_id"],
        ["id"],
    )

    op.create_foreign_key(
        "fk_tasks_workspace_id",
        "tasks",
        "workspaces",
        ["workspace_id"],
        ["id"],
    )


def downgrade() -> None:

    # --------------------------------------------------
    # REMOVE NEW TABLES IN REVERSE DEPENDENCY ORDER
    # --------------------------------------------------

    op.drop_index(
        op.f("ix_task_rewards_developer_id"),
        table_name="task_rewards",
    )

    op.drop_table("task_rewards")

    op.drop_index(
        op.f("ix_task_submissions_task_id"),
        table_name="task_submissions",
    )

    op.drop_index(
        op.f("ix_task_submissions_developer_id"),
        table_name="task_submissions",
    )

    op.drop_table("task_submissions")

    op.drop_index(
        op.f("ix_workspace_join_requests_workspace_id"),
        table_name="workspace_join_requests",
    )

    op.drop_index(
        op.f("ix_workspace_join_requests_user_id"),
        table_name="workspace_join_requests",
    )

    op.drop_table("workspace_join_requests")

    # --------------------------------------------------
    # REMOVE NEW FOREIGN KEYS AND CONSTRAINTS
    # --------------------------------------------------

    op.drop_constraint(
        "fk_tasks_workspace_id",
        "tasks",
        type_="foreignkey",
    )

    op.drop_constraint(
        "fk_ledger_accounts_owner_id",
        "ledger_accounts",
        type_="foreignkey",
    )

    op.drop_constraint(
        "fk_ledger_accounts_workspace_id",
        "ledger_accounts",
        type_="foreignkey",
    )

    op.drop_constraint(
        "ck_ledger_account_ownership",
        "ledger_accounts",
        type_="check",
    )

    op.drop_index(
        "uq_workspace_treasury",
        table_name="ledger_accounts",
        postgresql_where=sa.text(
            "account_type = 'TREASURY'"
        ),
    )

    op.drop_constraint(
        "uq_workspace_developer_account",
        "ledger_accounts",
        type_="unique",
    )

    op.drop_index(
        op.f("ix_ledger_accounts_owner_id"),
        table_name="ledger_accounts",
    )

    op.drop_column(
        "ledger_accounts",
        "account_type",
    )

    op.drop_column(
        "ledger_accounts",
        "owner_id",
    )