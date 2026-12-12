import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    String,
    Numeric,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Index,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.outbound.persistence_sqla.database import Base


class LedgerAccountModel(Base):
    __tablename__ = "ledger_accounts"

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "owner_id",
            name="uq_workspace_developer_account",
        ),
        CheckConstraint(
            """
            (account_type = 'LEGACY' AND owner_id IS NULL)
            OR
            (account_type = 'TREASURY' AND owner_id IS NULL)
            OR
            (account_type = 'DEVELOPER' AND owner_id IS NOT NULL)
            """,
            name="ck_ledger_account_ownership",
        ),
        Index(
            "uq_workspace_treasury",
            "workspace_id",
            unique=True,
            postgresql_where=text(
                "account_type = 'TREASURY'"
            ),
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id"),
        nullable=False,
        index=True,
    )

    owner_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    account_type = Column(
        String(20),
        default="LEGACY",
        server_default="LEGACY",
        nullable=False,
    )

    balance = Column(
        Numeric(15, 2),
        default=0.00,
        nullable=False,
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )


class LedgerTransactionModel(Base):
    __tablename__ = "ledger_transactions"

    __table_args__ = (
        UniqueConstraint(
            "reversal_of_transaction_id",
            name="uq_ledger_transactions_reversal_of_transaction_id",
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    idempotency_key = Column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )

    description = Column(String, nullable=True)

    reversal_of_transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "ledger_transactions.id",
            name="fk_ledger_transactions_reversal_of_transaction_id",
        ),
        nullable=True,
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    entries = relationship(
        "TransactionEntryModel",
        back_populates="transaction",
        cascade="all, delete-orphan",
    )


class TransactionEntryModel(Base):
    __tablename__ = "transaction_entries"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "ledger_transactions.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    account_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ledger_accounts.id"),
        nullable=False,
    )

    amount = Column(
        Numeric(15, 2),
        nullable=False,
    )

    direction = Column(
        String(10),
        nullable=False,
    )

    transaction = relationship(
        "LedgerTransactionModel",
        back_populates="entries",
    )


class TaskRewardModel(Base):
    __tablename__ = "task_rewards"

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_task_reward_positive_amount",
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    task_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id"),
        unique=True,
        nullable=False,
    )

    submission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("task_submissions.id"),
        unique=True,
        nullable=False,
    )

    developer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ledger_transactions.id"),
        unique=True,
        nullable=False,
    )

    awarded_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )

    amount = Column(
        Numeric(15, 2),
        nullable=False,
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )