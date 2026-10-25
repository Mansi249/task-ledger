from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

from sqlalchemy import select

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)


def test_concurrent_payouts_cannot_overspend_same_account(
    concurrent_client,
):
    """
    Two concurrent payouts each request 400 from a source with 500.
    Exactly one should succeed; the other must fail for insufficient funds.
    """
    client, workspace_id, session_factory = concurrent_client

    # Create a source account with 500 and two empty destinations.
    source_response = client.post(
        f"/api/v1/ledger/accounts"
        f"?workspace_id={workspace_id}&initial_balance=500.00"
    )
    assert source_response.status_code == 201
    source_id = UUID(source_response.json()["data"]["account_id"])

    destination_ids = []

    for _ in range(2):
        response = client.post(
            f"/api/v1/ledger/accounts?workspace_id={workspace_id}"
        )
        assert response.status_code == 201
        destination_ids.append(
            UUID(response.json()["data"]["account_id"])
        )

    # Different keys: this tests account locking and balance safety,
    # not same-key idempotency.
    keys = [f"overspend-{uuid4()}", f"overspend-{uuid4()}"]

    payloads = [
        {
            "source_account_id": str(source_id),
            "destination_account_id": str(destination_ids[i]),
            "amount": 400.00,
            "description": f"Concurrent payout {i}",
        }
        for i in range(2)
    ]

    barrier = Barrier(2)

    def send_payout(index):
        barrier.wait(timeout=10)
        return client.post(
            "/api/v1/ledger/payouts",
            json=payloads[index],
            headers={"X-Idempotency-Key": keys[index]},
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(send_payout, 0)
        future_b = executor.submit(send_payout, 1)

        responses = [
            future_a.result(timeout=20),
            future_b.result(timeout=20),
        ]

    # One payout succeeds and the other is rejected for insufficient funds.
    assert sorted(response.status_code for response in responses) == [
        200,
        422,
    ]

    successful_response = next(
        response for response in responses
        if response.status_code == 200
    )
    successful_key = successful_response.json()["data"]["idempotency_key"]

    successful_destination = destination_ids[keys.index(successful_key)]
    failed_destination = (
        destination_ids[1]
        if successful_destination == destination_ids[0]
        else destination_ids[0]
    )

    # Inspect committed database state through a separate session.
    with session_factory() as session:
        transactions = session.scalars(
            select(LedgerTransactionModel).where(
                LedgerTransactionModel.idempotency_key.in_(keys)
            )
        ).all()

        assert len(transactions) == 1
        assert transactions[0].idempotency_key == successful_key

        entries = session.scalars(
            select(TransactionEntryModel).where(
                TransactionEntryModel.transaction_id
                == transactions[0].id
            )
        ).all()

        assert len(entries) == 2
        assert sum(
            (
                entry.amount
                for entry in entries
                if entry.direction == "DEBIT"
            ),
            Decimal("0"),
        ) == Decimal("400.00")
        assert sum(
            (
                entry.amount
                for entry in entries
                if entry.direction == "CREDIT"
            ),
            Decimal("0"),
        ) == Decimal("400.00")

        accounts = session.scalars(
            select(LedgerAccountModel).where(
                LedgerAccountModel.id.in_(
                    [source_id, *destination_ids]
                )
            )
        ).all()

        balances = {
            account.id: account.balance for account in accounts
        }

        assert balances[source_id] == Decimal("100.00")
        assert balances[successful_destination] == Decimal("400.00")
        assert balances[failed_destination] == Decimal("0.00")