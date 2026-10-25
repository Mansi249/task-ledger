import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    String,
    Numeric,
    DateTime,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.outbound.persistence_sqla.database import Base


class LedgerAccountModel(Base):
    __tablename__ = "ledger_accounts"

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
        ForeignKey("ledger_transactions.id", ondelete="CASCADE"),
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