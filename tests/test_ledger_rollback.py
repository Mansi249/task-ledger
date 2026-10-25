from uuid import UUID, uuid4
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)
from app.outbound.persistence_sqla.repositories.ledger_repo import LedgerRepository

from test_idempotency import (
    _create_accounts,
    _payout_payload,
    _send_payout,
)


WORKSPACE_ID = UUID("123e4567-e89b-12d3-a456-426614174000")


def test_payout_rolls_back_after_intermediate_failure(
    client, db_session, monkeypatch
):
    # Arrange: create accounts using the existing test helpers.
    source_account_id, destination_account_id = _create_accounts(
        client, WORKSPACE_ID
    )

    payload = _payout_payload(
        source_account_id,
        destination_account_id,
    )
    idempotency_key = f"rollback-{uuid4()}"

    # Save the original method before injecting the failure.
    original_create = LedgerRepository.create_transaction_batch

    def fail_after_creating_transaction(self, *args, **kwargs):
        # Perform the real database writes first.
        original_create(self, *args, **kwargs)

        # Simulate a failure before the UnitOfWork can commit.
        raise RuntimeError("Simulated intermediate database failure")

    monkeypatch.setattr(
        LedgerRepository,
        "create_transaction_batch",
        fail_after_creating_transaction,
    )

    # Act: the exception must escape so UnitOfWork rolls back.
    with pytest.raises(
        RuntimeError,
        match="Simulated intermediate database failure",
    ):
        _send_payout(client, payload, idempotency_key)

    # Assert: the transaction was not committed.
    db_session.expire_all()

    transaction = db_session.scalar(
        select(LedgerTransactionModel).where(
            LedgerTransactionModel.idempotency_key == idempotency_key
        )
    )
    assert transaction is None

    # No entries from the failed transaction may remain.
    entry_count = db_session.scalar(
        select(func.count())
        .select_from(TransactionEntryModel)
        .where(
            TransactionEntryModel.transaction_id.in_(
                select(LedgerTransactionModel.id).where(
                    LedgerTransactionModel.idempotency_key
                    == idempotency_key
                )
            )
        )
    )
    assert entry_count == 0

    # Neither account balance may have changed.
    source_account = db_session.get(
        LedgerAccountModel, UUID(str(source_account_id))
    )
    destination_account = db_session.get(
        LedgerAccountModel, UUID(str(destination_account_id))
    )

    assert source_account.balance == Decimal("500.00")
    assert destination_account.balance == Decimal("0.00")