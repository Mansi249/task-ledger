import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID

import pytest
from fastapi import status
from sqlalchemy import select

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)
from app.outbound.persistence_sqla.repositories.ledger_repo import (
    LedgerRepository,
)


WORKSPACE_ID = "123e4567-e89b-12d3-a456-426614174000"


def create_accounts(client, workspace_id=WORKSPACE_ID):
    source_response = client.post(
        f"/api/v1/ledger/accounts"
        f"?workspace_id={workspace_id}&initial_balance=500.00"
    )
    assert source_response.status_code == status.HTTP_201_CREATED

    destination_response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={workspace_id}"
    )
    assert destination_response.status_code == status.HTTP_201_CREATED

    return (
        source_response.json()["data"]["account_id"],
        destination_response.json()["data"]["account_id"],
    )


def create_payout(client, source_id, destination_id, key=None, amount="100.00"):
    key = key or f"original-payout-{uuid.uuid4()}"

    response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": key},
        json={
            "source_account_id": source_id,
            "destination_account_id": destination_id,
            "amount": amount,
            "description": "Original payout",
        },
    )

    assert response.status_code == status.HTTP_200_OK, response.text
    return response.json()


def reverse_transaction(client, transaction_id, key):
    return client.post(
        f"/api/v1/ledger/transactions/{transaction_id}/reversal",
        headers={"X-Idempotency-Key": key},
    )


def transaction_balance(session, account_id):
    session.expire_all()
    account = session.get(
        LedgerAccountModel,
        UUID(str(account_id)),
    )
    return account.balance


def test_successful_reversal_restores_original_balances(
    client,
    db_session,
):
    source_id, destination_id = create_accounts(client)
    payout = create_payout(client, source_id, destination_id)
    original_id = UUID(payout["data"]["transaction_id"])

    # The original payout changes balances from 500/0 to 400/100.
    assert transaction_balance(db_session, source_id) == Decimal("400.00")
    assert transaction_balance(db_session, destination_id) == Decimal("100.00")

    response = reverse_transaction(
        client,
        original_id,
        f"reverse-{uuid.uuid4()}",
    )

    assert response.status_code == status.HTTP_200_OK, response.text
    assert response.json()["message"] == "Payout reversed successfully"

    reversal_id = UUID(response.json()["data"]["transaction_id"])

    db_session.expire_all()

    original = db_session.get(LedgerTransactionModel, original_id)
    reversal = db_session.get(LedgerTransactionModel, reversal_id)

    assert original is not None
    assert original.reversal_of_transaction_id is None
    assert reversal is not None
    assert reversal.reversal_of_transaction_id == original_id

    reversal_entries = db_session.scalars(
        select(TransactionEntryModel).where(
            TransactionEntryModel.transaction_id == reversal_id
        )
    ).all()

    assert len(reversal_entries) == 2

    directions = {
        str(entry.account_id): entry.direction
        for entry in reversal_entries
    }

    assert directions[source_id] == "CREDIT"
    assert directions[destination_id] == "DEBIT"

    assert transaction_balance(db_session, source_id) == Decimal("500.00")
    assert transaction_balance(db_session, destination_id) == Decimal("0.00")


def test_reversal_retry_returns_same_result_and_second_key_conflicts(
    client,
    db_session,
):
    source_id, destination_id = create_accounts(client)
    payout = create_payout(client, source_id, destination_id)
    original_id = UUID(payout["data"]["transaction_id"])
    key = f"reverse-retry-{uuid.uuid4()}"

    first_response = reverse_transaction(client, original_id, key)
    assert first_response.status_code == status.HTTP_200_OK

    retry_response = reverse_transaction(client, original_id, key)
    assert retry_response.status_code == status.HTTP_200_OK
    assert retry_response.json() == first_response.json()

    second_key_response = reverse_transaction(
        client,
        original_id,
        f"second-reversal-{uuid.uuid4()}",
    )

    assert second_key_response.status_code == status.HTTP_409_CONFLICT

    reversal_id = UUID(first_response.json()["data"]["transaction_id"])

    reversal_count = db_session.scalar(
        select(LedgerTransactionModel.id).where(
            LedgerTransactionModel.reversal_of_transaction_id == original_id
        )
    )
    assert reversal_count == reversal_id

    assert transaction_balance(db_session, source_id) == Decimal("500.00")
    assert transaction_balance(db_session, destination_id) == Decimal("0.00")


def test_concurrent_reversal_attempts_create_only_one_reversal(
    concurrent_client,
):
    client, workspace_id, session_factory = concurrent_client

    source_id, destination_id = create_accounts(client, workspace_id)
    payout = create_payout(client, source_id, destination_id)
    original_id = UUID(payout["data"]["transaction_id"])

    barrier = Barrier(2)

    def attempt_reversal(index):
        barrier.wait(timeout=10)
        return reverse_transaction(
            client,
            original_id,
            f"concurrent-reversal-{index}-{uuid.uuid4()}",
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(attempt_reversal, 1)
        future_b = executor.submit(attempt_reversal, 2)

        response_a = future_a.result(timeout=20)
        response_b = future_b.result(timeout=20)

    assert sorted(
        [response_a.status_code, response_b.status_code]
    ) == [status.HTTP_200_OK, status.HTTP_409_CONFLICT]

    with session_factory() as session:
        reversals = session.scalars(
            select(LedgerTransactionModel).where(
                LedgerTransactionModel.reversal_of_transaction_id
                == original_id
            )
        ).all()

        assert len(reversals) == 1

        assert transaction_balance(session, source_id) == Decimal("500.00")
        assert transaction_balance(session, destination_id) == Decimal("0.00")


def test_reversal_rejects_insufficient_destination_balance(
    client,
    db_session,
):
    source_id, destination_id = create_accounts(client)
    third_response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={WORKSPACE_ID}"
    )
    assert third_response.status_code == status.HTTP_201_CREATED
    third_id = third_response.json()["data"]["account_id"]

    payout = create_payout(client, source_id, destination_id)
    original_id = UUID(payout["data"]["transaction_id"])

    # Spend the entire received 100 before attempting to reverse it.
    spend_response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": f"spend-destination-{uuid.uuid4()}"},
        json={
            "source_account_id": destination_id,
            "destination_account_id": third_id,
            "amount": "100.00",
            "description": "Spend received funds",
        },
    )
    assert spend_response.status_code == status.HTTP_200_OK

    response = reverse_transaction(
        client,
        original_id,
        f"insufficient-reversal-{uuid.uuid4()}",
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    assert transaction_balance(db_session, source_id) == Decimal("400.00")
    assert transaction_balance(db_session, destination_id) == Decimal("0.00")
    assert transaction_balance(db_session, third_id) == Decimal("100.00")

    assert db_session.scalar(
        select(LedgerTransactionModel.id).where(
            LedgerTransactionModel.reversal_of_transaction_id == original_id
        )
    ) is None


def test_reversal_rolls_back_after_intermediate_failure(
    client,
    db_session,
    monkeypatch,
):
    source_id, destination_id = create_accounts(client)
    payout = create_payout(client, source_id, destination_id)
    original_id = UUID(payout["data"]["transaction_id"])

    original_create = LedgerRepository.create_transaction_batch

    def fail_after_reversal_writes(self, *args, **kwargs):
        original_create(self, *args, **kwargs)
        raise RuntimeError("Simulated reversal failure after database writes")

    monkeypatch.setattr(
        LedgerRepository,
        "create_transaction_batch",
        fail_after_reversal_writes,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated reversal failure",
    ):
        reverse_transaction(
            client,
            original_id,
            f"rollback-reversal-{uuid.uuid4()}",
        )

    db_session.expire_all()

    assert transaction_balance(db_session, source_id) == Decimal("400.00")
    assert transaction_balance(db_session, destination_id) == Decimal("100.00")

    assert db_session.scalar(
        select(LedgerTransactionModel.id).where(
            LedgerTransactionModel.reversal_of_transaction_id == original_id
        )
    ) is None