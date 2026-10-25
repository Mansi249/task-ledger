from uuid import uuid4

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.main.run import app
from app.outbound.persistence_sqla.database import get_db
from app.outbound.persistence_sqla import uow as uow_module
from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
)


WORKSPACE_ID = "123e4567-e89b-12d3-a456-426614174000"


def _create_accounts(client):
    """Create test accounts before simulating a database outage."""

    source_response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={WORKSPACE_ID}"
        "&initial_balance=500.00"
    )
    assert source_response.status_code == status.HTTP_201_CREATED

    destination_response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={WORKSPACE_ID}"
    )
    assert destination_response.status_code == status.HTTP_201_CREATED

    return (
        source_response.json()["data"]["account_id"],
        destination_response.json()["data"]["account_id"],
    )


def test_database_unavailable_during_authentication_returns_503(
    client,
):
    """The API should report a service outage, not leak database details."""

    previous_override = app.dependency_overrides.get(get_db)

    def unavailable_database():
        raise OperationalError(
            "SELECT 1",
            {},
            ConnectionError("Simulated database outage"),
        )
        yield  # Makes this a generator dependency.

    app.dependency_overrides[get_db] = unavailable_database

    try:
        response = client.get("/api/v1/workspaces/")
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert response.json() == {
        "detail": "Database temporarily unavailable. Please retry."
    }
    assert "Simulated database outage" not in response.text


def test_database_unavailable_at_payout_start_creates_no_partial_transaction(
    client,
    db_session,
    monkeypatch,
):
    """A connection failure before payout writes must not create ledger data."""

    source_id, destination_id = _create_accounts(client)
    idempotency_key = f"database-outage-{uuid4()}"

    def unavailable_session():
        raise OperationalError(
            "CONNECT",
            {},
            ConnectionError("Simulated database outage"),
        )

    # Authentication still uses the test database. Only the payout's
    # UnitOfWork session creation is made unavailable.
    monkeypatch.setattr(
        uow_module,
        "SessionLocal",
        unavailable_session,
    )

    response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": idempotency_key},
        json={
            "source_account_id": source_id,
            "destination_account_id": destination_id,
            "amount": "100.00",
            "description": "Database outage test",
        },
    )

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert response.json() == {
        "detail": "Database temporarily unavailable. Please retry."
    }

    # Verify the original test database still has no payout under this key
    # and neither account balance has changed.
    db_session.expire_all()

    transaction = db_session.scalar(
        select(LedgerTransactionModel).where(
            LedgerTransactionModel.idempotency_key == idempotency_key
        )
    )
    assert transaction is None

    source = db_session.get(LedgerAccountModel, source_id)
    destination = db_session.get(LedgerAccountModel, destination_id)

    assert source.balance == 500
    assert destination.balance == 0