from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.repositories.ledger_repo import (
    LedgerRepository,
)
from app.outbound.persistence_sqla.models.ledger import LedgerAccountModel
from app.outbound.persistence_sqla.models.user import workspace_memberships


FINANCE_ROLES = {"ADMIN", "MANAGER"}


def _lock_workspace_membership(
    session: Session,
    user_id: UUID,
    workspace_id: UUID,
) -> str:
    """Authorize the user and lock the membership until transaction end."""

    statement = (
        select(workspace_memberships.c.role)
        .where(
            workspace_memberships.c.user_id == user_id,
            workspace_memberships.c.workspace_id == workspace_id,
        )
        .with_for_update()
    )

    role = session.execute(statement).scalar_one_or_none()

    if role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this workspace.",
        )

    if role not in FINANCE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your workspace role cannot perform this ledger operation.",
        )

    return role


class ProcessPayoutCommand:
    """Execute an authorized, transaction-safe, idempotent payout."""

    def _replay_or_conflict(
        self,
        repo: LedgerRepository,
        transaction,
        source_account_id: UUID,
        destination_account_id: UUID,
        amount: Decimal,
        description: str,
    ) -> dict:
        if not repo.matches_payout_request(
            transaction=transaction,
            source_account_id=source_account_id,
            destination_account_id=destination_account_id,
            amount=amount,
            description=description,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This idempotency key has already been used "
                    "for a different payout request."
                ),
            )

        return repo.build_payout_response(transaction)

    def execute(
        self,
        source_account_id: UUID,
        destination_account_id: UUID,
        amount: Decimal,
        description: str,
        idempotency_key: str,
        user_id: UUID,
    ) -> dict:
        if amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Payout amount must be greater than zero.",
            )

        if amount != amount.quantize(Decimal("0.01")):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Payout amount must have at most two decimal places.",
            )

        if source_account_id == destination_account_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Source and destination accounts must be different.",
            )

        if not idempotency_key.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Idempotency key cannot be empty.",
            )

        try:
            with UnitOfWork() as uow:
                session = uow.session
                repo = LedgerRepository(session)

                # Fetch only the workspace ID. Do not load an ORM account
                # object before waiting for the membership lock.
                source_workspace_id = session.execute(
                    select(LedgerAccountModel.workspace_id).where(
                        LedgerAccountModel.id == source_account_id
                    )
                ).scalar_one_or_none()

                if source_workspace_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="One or both accounts not found.",
                    )

                # Authorization shares the payout's transaction.
                _lock_workspace_membership(
                    session,
                    user_id,
                    source_workspace_id,
                )

                # Check durable idempotency after authorization.
                existing = repo.get_transaction_by_idempotency_key(
                    idempotency_key
                )

                if existing is not None:
                    return self._replay_or_conflict(
                        repo,
                        existing,
                        source_account_id,
                        destination_account_id,
                        amount,
                        description,
                    )

                # Acquire row locks for both accounts in a consistent order.
                locked_accounts = repo.get_accounts_locked(
                    [source_account_id, destination_account_id]
                )

                if (
                    source_account_id not in locked_accounts
                    or destination_account_id not in locked_accounts
                ):
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="One or both accounts not found.",
                    )

                source_account = locked_accounts[source_account_id]
                destination_account = locked_accounts[destination_account_id]

                # Force SQLAlchemy to refresh any existing identity-map
                # objects after the row locks have been acquired.
                session.refresh(source_account)
                session.refresh(destination_account)

                if source_account.workspace_id != source_workspace_id:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Source account workspace changed during the request.",
                    )

                if (
                    source_account.workspace_id
                    != destination_account.workspace_id
                ):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Payout accounts must belong to the same workspace.",
                    )

                # Another request may have completed using this key while
                # this request was waiting.
                existing = repo.get_transaction_by_idempotency_key(
                    idempotency_key
                )

                if existing is not None:
                    return self._replay_or_conflict(
                        repo,
                        existing,
                        source_account_id,
                        destination_account_id,
                        amount,
                        description,
                    )

                # Check the freshly loaded balance while holding the lock.
                if source_account.balance < amount:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Insufficient funds in source account.",
                    )

                transaction = repo.create_transaction_batch(
                    idempotency_key=idempotency_key,
                    description=description,
                    entries_data=[
                        {
                            "account_id": source_account_id,
                            "amount": amount,
                            "direction": "DEBIT",
                        },
                        {
                            "account_id": destination_account_id,
                            "amount": amount,
                            "direction": "CREDIT",
                        },
                    ],
                )

                return {
                    "status": "success",
                    "message": "Payout processed successfully",
                    "data": {
                        "transaction_id": str(transaction.id),
                        "idempotency_key": transaction.idempotency_key,
                        "amount": float(amount),
                    },
                }

        except IntegrityError:
            # The failed transaction has rolled back. Check for a concurrent
            # successful request using a fresh, authorized transaction.
            with UnitOfWork() as recovery_uow:
                session = recovery_uow.session
                recovery_repo = LedgerRepository(session)

                source_workspace_id = session.execute(
                    select(LedgerAccountModel.workspace_id).where(
                        LedgerAccountModel.id == source_account_id
                    )
                ).scalar_one_or_none()

                if source_workspace_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="One or both accounts not found.",
                    )

                _lock_workspace_membership(
                    session,
                    user_id,
                    source_workspace_id,
                )

                existing = recovery_repo.get_transaction_by_idempotency_key(
                    idempotency_key
                )

                if existing is None:
                    raise

                return self._replay_or_conflict(
                    recovery_repo,
                    existing,
                    source_account_id,
                    destination_account_id,
                    amount,
                    description,
                )