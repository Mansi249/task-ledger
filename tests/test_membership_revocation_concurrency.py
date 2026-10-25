from concurrent.futures import ThreadPoolExecutor
from threading import Event
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete, select

import app.core.commands.process_payout_cmd as payout_module
import app.inbound.http.v1.workspaces as workspace_routes

from app.inbound.http.v1.auth import create_access_token
from app.outbound.persistence_sqla.models.ledger import LedgerAccountModel
from app.outbound.persistence_sqla.models.user import (
    UserModel,
    workspace_memberships,
)


def create_manager_and_accounts(session_factory, workspace_id):
    """Create a manager membership and funded test accounts."""

    session = session_factory()

    try:
        manager = UserModel(
            email=f"revocation-test-{uuid4()}@example.com",
            hashed_password="not-used-by-test",
            full_name="Concurrent Manager",
        )
        session.add(manager)
        session.flush()

        session.execute(
            workspace_memberships.insert().values(
                user_id=manager.id,
                workspace_id=workspace_id,
                role="MANAGER",
            )
        )

        source = LedgerAccountModel(
            workspace_id=workspace_id,
            balance=Decimal("500.00"),
        )
        destination = LedgerAccountModel(
            workspace_id=workspace_id,
            balance=Decimal("0.00"),
        )
        session.add_all([source, destination])
        session.flush()

        manager_id = manager.id
        source_id = source.id
        destination_id = destination.id
        token, _ = create_access_token(manager_id)

        session.commit()

        return manager_id, token, source_id, destination_id

    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def delete_test_user(session_factory, user_id):
    session = session_factory()
    try:
        session.execute(
            delete(UserModel).where(UserModel.id == user_id)
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_balance(session_factory, account_id):
    session = session_factory()
    try:
        account = session.get(LedgerAccountModel, account_id)
        return account.balance
    finally:
        session.close()


def get_membership_role(session_factory, workspace_id, user_id):
    session = session_factory()
    try:
        return session.execute(
            select(workspace_memberships.c.role).where(
                workspace_memberships.c.workspace_id == workspace_id,
                workspace_memberships.c.user_id == user_id,
            )
        ).scalar_one_or_none()
    finally:
        session.close()


def test_payout_finishes_before_concurrent_membership_revocation(
    concurrent_client,
    monkeypatch,
):
    client, workspace_id, session_factory = concurrent_client

    workspace_id = __import__("uuid").UUID(workspace_id)
    admin_authorization = client.headers["Authorization"]

    manager_id, manager_token, source_id, destination_id = (
        create_manager_and_accounts(session_factory, workspace_id)
    )

    membership_locked = Event()
    release_payout = Event()
    revoke_target_lock_attempted = Event()

    original_lock = payout_module._lock_workspace_membership
    original_role_lookup = workspace_routes.get_membership_role_for_update

    def pause_after_authorization(session, user_id, requested_workspace_id):
        role = original_lock(
            session,
            user_id,
            requested_workspace_id,
        )

        if user_id == manager_id:
            membership_locked.set()

            if not release_payout.wait(timeout=10):
                raise RuntimeError("Timed out waiting to release payout.")

        return role

    def observe_revocation_target(db, requested_workspace_id, user_id):
        if user_id == manager_id:
            revoke_target_lock_attempted.set()

        return original_role_lookup(
            db,
            requested_workspace_id,
            user_id,
        )

    monkeypatch.setattr(
        payout_module,
        "_lock_workspace_membership",
        pause_after_authorization,
    )
    monkeypatch.setattr(
        workspace_routes,
        "get_membership_role_for_update",
        observe_revocation_target,
    )

    executor = ThreadPoolExecutor(max_workers=2)

    try:
        payout_future = executor.submit(
            client.post,
            "/api/v1/ledger/payouts",
            headers={
                "Authorization": f"Bearer {manager_token}",
                "X-Idempotency-Key": f"payout-before-revoke-{uuid4()}",
            },
            json={
                "source_account_id": str(source_id),
                "destination_account_id": str(destination_id),
                "amount": "100.00",
                "description": "Payout before revocation",
            },
        )

        # The command has acquired the membership row lock.
        assert membership_locked.wait(timeout=5)

        revoke_future = executor.submit(
            client.delete,
            f"/api/v1/workspaces/{workspace_id}/members/{manager_id}",
            headers={"Authorization": admin_authorization},
        )

        # The revocation request has reached the target membership lookup.
        # It must wait for the payout's membership lock to be released.
        assert revoke_target_lock_attempted.wait(timeout=5)
        assert not revoke_future.done()

        release_payout.set()

        payout_response = payout_future.result(timeout=10)
        revoke_response = revoke_future.result(timeout=10)

        assert payout_response.status_code == 200, payout_response.text
        assert revoke_response.status_code == 204, revoke_response.text

        assert get_balance(session_factory, source_id) == Decimal("400.00")
        assert get_balance(session_factory, destination_id) == Decimal("100.00")
        assert (
            get_membership_role(session_factory, workspace_id, manager_id)
            is None
        )

    finally:
        release_payout.set()
        executor.shutdown(wait=True)
        delete_test_user(session_factory, manager_id)


def test_membership_revocation_first_rejects_payout(
    concurrent_client,
    monkeypatch,
):
    client, workspace_id, session_factory = concurrent_client

    workspace_id = __import__("uuid").UUID(workspace_id)
    admin_authorization = client.headers["Authorization"]

    manager_id, manager_token, source_id, destination_id = (
        create_manager_and_accounts(session_factory, workspace_id)
    )

    membership_deleted_uncommitted = Event()
    release_revocation = Event()
    payout_membership_check_started = Event()

    original_delete = workspace_routes.delete_workspace_membership
    original_lock = payout_module._lock_workspace_membership

    def pause_after_delete(db, requested_workspace_id, user_id):
        result = original_delete(
            db,
            requested_workspace_id,
            user_id,
        )

        if user_id == manager_id:
            # The DELETE has run, but the endpoint hasn't committed yet.
            membership_deleted_uncommitted.set()

            if not release_revocation.wait(timeout=10):
                raise RuntimeError(
                    "Timed out waiting to commit membership revocation."
                )

        return result

    def observe_payout_membership_check(
        session,
        user_id,
        requested_workspace_id,
    ):
        if user_id == manager_id:
            payout_membership_check_started.set()

        return original_lock(
            session,
            user_id,
            requested_workspace_id,
        )

    monkeypatch.setattr(
        workspace_routes,
        "delete_workspace_membership",
        pause_after_delete,
    )
    monkeypatch.setattr(
        payout_module,
        "_lock_workspace_membership",
        observe_payout_membership_check,
    )

    executor = ThreadPoolExecutor(max_workers=2)

    try:
        revoke_future = executor.submit(
            client.delete,
            f"/api/v1/workspaces/{workspace_id}/members/{manager_id}",
            headers={"Authorization": admin_authorization},
        )

        # The revocation has deleted the membership in an open transaction.
        assert membership_deleted_uncommitted.wait(timeout=5)

        payout_future = executor.submit(
            client.post,
            "/api/v1/ledger/payouts",
            headers={
                "Authorization": f"Bearer {manager_token}",
                "X-Idempotency-Key": f"payout-after-revoke-{uuid4()}",
            },
            json={
                "source_account_id": str(source_id),
                "destination_account_id": str(destination_id),
                "amount": "100.00",
                "description": "Payout after revocation",
            },
        )

        # The payout has begun checking membership. It cannot complete
        # authorization while the revocation transaction is unresolved.
        assert payout_membership_check_started.wait(timeout=5)
        assert not payout_future.done()

        # Commit the revocation. The waiting payout must now be rejected.
        release_revocation.set()

        revoke_response = revoke_future.result(timeout=10)
        payout_response = payout_future.result(timeout=10)

        assert revoke_response.status_code == 204, revoke_response.text
        assert payout_response.status_code == 403, payout_response.text

        assert get_balance(session_factory, source_id) == Decimal("500.00")
        assert get_balance(session_factory, destination_id) == Decimal("0.00")
        assert (
            get_membership_role(session_factory, workspace_id, manager_id)
            is None
        )

    finally:
        release_revocation.set()
        executor.shutdown(wait=True)
        delete_test_user(session_factory, manager_id)