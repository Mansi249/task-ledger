from decimal import Decimal
from uuid import UUID, uuid4

from app.inbound.http.v1.auth import create_access_token
from app.outbound.persistence_sqla.models.ledger import LedgerAccountModel
from app.outbound.persistence_sqla.models.user import (
    UserModel,
    workspace_memberships,
)


WORKSPACE_A = UUID("123e4567-e89b-12d3-a456-426614174000")
WORKSPACE_B = UUID("987e6543-e21b-12d3-a456-426614174999")


def create_user_with_role(db_session, workspace_id, role):
    """Create a user and assign a workspace role."""

    user = UserModel(
        email=f"role-test-{uuid4()}@example.com",
        hashed_password="not-used-by-this-test",
        full_name="Role Authorization Test User",
    )

    db_session.add(user)
    db_session.flush()

    db_session.execute(
        workspace_memberships.insert().values(
            user_id=user.id,
            workspace_id=workspace_id,
            role=role,
        )
    )
    db_session.flush()

    token, _ = create_access_token(user.id)
    return token


def create_account(db_session, workspace_id, balance):
    account = LedgerAccountModel(
        workspace_id=workspace_id,
        balance=Decimal(balance),
    )
    db_session.add(account)
    db_session.flush()
    return account


def test_member_cannot_perform_ledger_operations(client, db_session):
    token = create_user_with_role(db_session, WORKSPACE_A, "MEMBER")

    source = create_account(db_session, WORKSPACE_A, "500.00")
    destination = create_account(db_session, WORKSPACE_A, "0.00")

    client.headers["Authorization"] = f"Bearer {token}"

    create_response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={WORKSPACE_A}"
    )
    balance_response = client.get(
        f"/api/v1/ledger/accounts/{source.id}/balance"
    )
    payout_response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": f"member-{uuid4()}"},
        json={
            "source_account_id": str(source.id),
            "destination_account_id": str(destination.id),
            "amount": "100.00",
            "description": "Member payout attempt",
        },
    )

    assert create_response.status_code == 403
    assert balance_response.status_code == 403
    assert payout_response.status_code == 403

    db_session.refresh(source)
    db_session.refresh(destination)
    assert source.balance == Decimal("500.00")
    assert destination.balance == Decimal("0.00")


def test_manager_can_create_accounts_read_balance_and_pay(
    client,
    db_session,
):
    token = create_user_with_role(db_session, WORKSPACE_A, "MANAGER")
    client.headers["Authorization"] = f"Bearer {token}"

    source_response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={WORKSPACE_A}"
        "&initial_balance=500.00"
    )
    assert source_response.status_code == 201, source_response.text
    source_id = source_response.json()["data"]["account_id"]

    destination_response = client.post(
        f"/api/v1/ledger/accounts?workspace_id={WORKSPACE_A}"
        "&initial_balance=0.00"
    )
    assert destination_response.status_code == 201, destination_response.text
    destination_id = destination_response.json()["data"]["account_id"]

    balance_response = client.get(
        f"/api/v1/ledger/accounts/{source_id}/balance"
    )
    assert balance_response.status_code == 200, balance_response.text
    assert balance_response.json()["balance"] == 500.0

    payout_response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": f"manager-{uuid4()}"},
        json={
            "source_account_id": source_id,
            "destination_account_id": destination_id,
            "amount": "100.00",
            "description": "Manager payout",
        },
    )
    assert payout_response.status_code == 200, payout_response.text

    updated_balance = client.get(
        f"/api/v1/ledger/accounts/{source_id}/balance"
    )
    assert updated_balance.status_code == 200
    assert updated_balance.json()["balance"] == 400.0


def test_user_from_another_workspace_cannot_access_ledger(
    client,
    db_session,
):
    source = create_account(db_session, WORKSPACE_A, "500.00")
    destination = create_account(db_session, WORKSPACE_A, "0.00")

    token = create_user_with_role(db_session, WORKSPACE_B, "ADMIN")
    client.headers["Authorization"] = f"Bearer {token}"

    balance_response = client.get(
        f"/api/v1/ledger/accounts/{source.id}/balance"
    )
    payout_response = client.post(
        "/api/v1/ledger/payouts",
        headers={"X-Idempotency-Key": f"other-workspace-{uuid4()}"},
        json={
            "source_account_id": str(source.id),
            "destination_account_id": str(destination.id),
            "amount": "100.00",
            "description": "Unauthorized cross-workspace access",
        },
    )

    assert balance_response.status_code == 403
    assert payout_response.status_code == 403

    db_session.refresh(source)
    db_session.refresh(destination)
    assert source.balance == Decimal("500.00")
    assert destination.balance == Decimal("0.00")