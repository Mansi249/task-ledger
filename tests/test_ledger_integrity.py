from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)
from app.outbound.persistence_sqla.repositories.ledger_repo import (
    LedgerRepository,
)


WORKSPACE_ID = UUID("123e4567-e89b-12d3-a456-426614174000")


def test_reject_unbalanced_ledger_transaction(db_session):
    """
    Reject a transaction whose total debits differ from total credits.

    Verify that no transaction or entries are persisted and that account
    balances remain unchanged.
    """
    source_account = LedgerAccountModel(
        workspace_id=WORKSPACE_ID,
        balance=Decimal("500.00"),
    )
    destination_account = LedgerAccountModel(
        workspace_id=WORKSPACE_ID,
        balance=Decimal("100.00"),
    )

    db_session.add_all([source_account, destination_account])
    db_session.flush()

    source_id = source_account.id
    destination_id = destination_account.id

    original_source_balance = source_account.balance
    original_destination_balance = destination_account.balance

    idempotency_key = f"unbalanced-test-{uuid4()}"

    repository = LedgerRepository(db_session)

    # Debit 100.00, but credit only 90.00: the transaction is unbalanced.
    with pytest.raises(
        ValueError,
        match="Unbalanced ledger transaction",
    ):
        repository.create_transaction_batch(
            idempotency_key=idempotency_key,
            description="Intentionally unbalanced test transaction",
            entries_data=[
                {
                    "account_id": source_id,
                    "amount": Decimal("100.00"),
                    "direction": "DEBIT",
                },
                {
                    "account_id": destination_id,
                    "amount": Decimal("90.00"),
                    "direction": "CREDIT",
                },
            ],
        )

    # No transaction header should have been persisted.
    transaction = db_session.scalars(
        select(LedgerTransactionModel).where(
            LedgerTransactionModel.idempotency_key == idempotency_key
        )
    ).first()

    assert transaction is None

    # No ledger entries should have been persisted for this key.
    # Since the transaction does not exist, no entries should reference it.
    assert db_session.scalars(
        select(TransactionEntryModel).where(
            TransactionEntryModel.transaction_id
            == (
                select(LedgerTransactionModel.id)
                .where(
                    LedgerTransactionModel.idempotency_key
                    == idempotency_key
                )
                .scalar_subquery()
            )
        )
    ).all() == []

    # Neither account balance should have changed.
    db_session.refresh(source_account)
    db_session.refresh(destination_account)

    assert source_account.balance == original_source_balance
    assert destination_account.balance == original_destination_balance