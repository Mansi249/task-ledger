import pytest
from fastapi import status
from decimal import Decimal


def test_account_creation_and_balance_query(client):
    """
    Checklist Item: Test ledger account initialization and balance fetching.
    """
    workspace_id = "123e4567-e89b-12d3-a456-426614174000"

    # 1. Create a ledger account
    acc_res = client.post(f"/api/v1/ledger/accounts?workspace_id={workspace_id}")
    assert acc_res.status_code == status.HTTP_201_CREATED

    # Initial balance should be 0.00
    assert acc_res.json()["data"]["balance"] == 0.0


def test_prevent_spending_beyond_balance(client):
    """
    Checklist Item: [ ] Prevent spending beyond available balance
    """
    workspace_id = "123e4567-e89b-12d3-a456-426614174000"

    # 1. Create Source Account (Balance: 0.00)
    src_res = client.post(f"/api/v1/ledger/accounts?workspace_id={workspace_id}")
    src_id = src_res.json()["data"]["account_id"]

    # 2. Create Destination Account
    dest_res = client.post(f"/api/v1/ledger/accounts?workspace_id={workspace_id}")
    dest_id = dest_res.json()["data"]["account_id"]

    # 3. Attempt to payout more than available balance using json= payload
    payout_payload = {
        "source_account_id": src_id,
        "destination_account_id": dest_id,
        "amount": 100.00,
        "description": "Overdraw Test"
    }
    headers = {"X-Idempotency-Key": "test-key-insufficient-funds"}

    payout_res = client.post("/api/v1/ledger/payouts", json=payout_payload, headers=headers)

    # 4. Assert it gets rejected (422 Unprocessable Entity for insufficient funds)
    assert payout_res.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert "Insufficient funds" in payout_res.json()["detail"]