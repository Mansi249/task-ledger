from decimal import Decimal
from uuid import uuid4

from fastapi import status

from app.outbound.persistence_sqla.models.ledger import LedgerAccountModel
from app.outbound.persistence_sqla.models.user import WorkspaceModel


def create_private_workspace(db_session):
    """Create a workspace that the authenticated test user doesn't belong to."""
    workspace = WorkspaceModel(
        name=f"Private Workspace {uuid4()}",
    )
    db_session.add(workspace)
    db_session.flush()
    return workspace


def test_unauthenticated_user_cannot_create_ledger_account(
    unauthenticated_client,
):
    workspace_id = "123e4567-e89b-12d3-a456-426614174000"

    response = unauthenticated_client.post(
        f"/api/v1/ledger/accounts?workspace_id={workspace_id}"
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_user_without_membership_cannot_create_ledger_account(
    client,
    db_session,
):
    workspace = create_private_workspace(db_session)

    response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={workspace.id}"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_user_without_membership_cannot_read_balance(
    client,
    db_session,
):
    workspace = create_private_workspace(db_session)

    account = LedgerAccountModel(
        workspace_id=workspace.id,
        balance=Decimal("250.00"),
    )
    db_session.add(account)
    db_session.flush()

    response = client.get(
        f"/api/v1/ledger/accounts/{account.id}/balance"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_user_without_membership_cannot_execute_payout(
    client,
    db_session,
):
    workspace = create_private_workspace(db_session)

    source = LedgerAccountModel(
        workspace_id=workspace.id,
        balance=Decimal("500.00"),
    )
    destination = LedgerAccountModel(
        workspace_id=workspace.id,
        balance=Decimal("0.00"),
    )

    db_session.add_all([source, destination])
    db_session.flush()

    response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": f"unauthorized-{uuid4()}"},
        json={
            "source_account_id": str(source.id),
            "destination_account_id": str(destination.id),
            "amount": "100.00",
            "description": "Unauthorized payout attempt",
        },
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_payout_between_different_workspaces_is_rejected(
    client,
    db_session,
):
    workspace_a = db_session.get(
        WorkspaceModel,
        "123e4567-e89b-12d3-a456-426614174000",
    )
    workspace_b = db_session.get(
        WorkspaceModel,
        "987e6543-e21b-12d3-a456-426614174999",
    )

    source = LedgerAccountModel(
        workspace_id=workspace_a.id,
        balance=Decimal("500.00"),
    )
    destination = LedgerAccountModel(
        workspace_id=workspace_b.id,
        balance=Decimal("0.00"),
    )

    db_session.add_all([source, destination])
    db_session.flush()

    response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": f"cross-workspace-{uuid4()}"},
        json={
            "source_account_id": str(source.id),
            "destination_account_id": str(destination.id),
            "amount": "100.00",
            "description": "Cross-workspace payout attempt",
        },
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "same workspace" in response.json()["detail"]