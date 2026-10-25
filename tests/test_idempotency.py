import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from decimal import Decimal
from uuid import UUID

from fastapi import status
from sqlalchemy import select

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)


WORKSPACE_ID = "123e4567-e89b-12d3-a456-426614174000"


def _create_accounts(client, workspace_id):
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


def _payout_payload(source_id, destination_id, amount=100.00):
    return {
        "source_account_id": source_id,
        "destination_account_id": destination_id,
        "amount": amount,
        "description": "Test Payout",
    }


def _send_payout(client, payload, idempotency_key):
    return client.post(
        "/api/v1/ledger/payouts",
        json=payload,
        headers={"X-Idempotency-Key": idempotency_key},
    )


def _assert_one_payout(session, key, source_id, destination_id):
    transactions = session.scalars(
        select(LedgerTransactionModel).where(
            LedgerTransactionModel.idempotency_key == key
        )
    ).all()

    assert len(transactions) == 1

    entries = session.scalars(
        select(TransactionEntryModel).where(
            TransactionEntryModel.transaction_id == transactions[0].id
        )
    ).all()

    assert len(entries) == 2

    accounts = session.scalars(
        select(LedgerAccountModel).where(
            LedgerAccountModel.id.in_(
                [UUID(str(source_id)), UUID(str(destination_id))]
            )
        )
    ).all()

    balances = {
        str(account.id): account.balance
        for account in accounts
    }

    assert balances[str(source_id)] == Decimal("400.00")
    assert balances[str(destination_id)] == Decimal("100.00")


def test_idempotency_replay(client, db_session):
    """Retrying the same payout returns the original result."""

    source_id, destination_id = _create_accounts(client, WORKSPACE_ID)
    payload = _payout_payload(source_id, destination_id)
    key = f"key-{uuid.uuid4()}"

    first_response = _send_payout(client, payload, key)
    assert first_response.status_code == status.HTTP_200_OK

    retry_response = _send_payout(client, payload, key)

    assert retry_response.status_code == status.HTTP_200_OK
    assert retry_response.json() == first_response.json()

    _assert_one_payout(
        db_session,
        key,
        source_id,
        destination_id,
    )


def test_same_key_with_different_payload_returns_conflict(
    client,
    db_session,
):
    """A key cannot be reused for a different payout request."""

    source_id, destination_id = _create_accounts(client, WORKSPACE_ID)

    original_payload = _payout_payload(
        source_id, destination_id, 100.00
    )
    changed_payload = _payout_payload(
        source_id, destination_id, 125.00
    )
    key = f"conflict-{uuid.uuid4()}"

    first_response = _send_payout(client, original_payload, key)
    assert first_response.status_code == status.HTTP_200_OK

    conflict_response = _send_payout(client, changed_payload, key)
    assert conflict_response.status_code == status.HTTP_409_CONFLICT

    _assert_one_payout(
        db_session,
        key,
        source_id,
        destination_id,
    )


def test_concurrent_requests_with_same_key_commit_one_payout(
    concurrent_client,
):
    """Concurrent identical requests result in one financial transaction."""

    client, workspace_id, session_factory = concurrent_client

    source_id, destination_id = _create_accounts(client, workspace_id)
    payload = _payout_payload(source_id, destination_id)
    key = f"concurrent-{uuid.uuid4()}"

    barrier = Barrier(2)

    def send_request():
        barrier.wait(timeout=10)
        return _send_payout(client, payload, key)

    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(send_request)
        future_b = executor.submit(send_request)

        response_a = future_a.result(timeout=20)
        response_b = future_b.result(timeout=20)

    assert response_a.status_code == status.HTTP_200_OK, response_a.text
    assert response_b.status_code == status.HTTP_200_OK, response_b.text
    assert response_a.json() == response_b.json()

    with session_factory() as session:
        _assert_one_payout(
            session,
            key,
            source_id,
            destination_id,
        )