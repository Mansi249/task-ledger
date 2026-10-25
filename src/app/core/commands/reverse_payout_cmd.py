from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.repositories.ledger_repo import (
    LedgerRepository,
)
from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
)
from app.outbound.persistence_sqla.models.user import (
    workspace_memberships,
)
from app.inbound.http.v1.workspace_access import (
    require_workspace_membership,
)


FINANCE_ROLES = {"ADMIN", "MANAGER"}


class ReversePayoutCommand:
    """Create an atomic reversal of a previously posted payout."""

    @staticmethod
    def _build_response(
        reversal: LedgerTransactionModel,
        original_transaction_id: UUID,
    ) -> dict:
        debit_entry = next(
            (
                entry
                for entry in reversal.entries
                if entry.direction == "DEBIT"
            ),
            None,
        )

        if debit_entry is None:
            raise ValueError(
                "Cannot reconstruct reversal: debit entry is missing."
            )

        return {
            "status": "success",
            "message": "Payout reversed successfully",
            "data": {
                "transaction_id": str(reversal.id),
                "original_transaction_id": str(original_transaction_id),
                "idempotency_key": reversal.idempotency_key,
                "amount": float(debit_entry.amount),
            },
        }

    def execute(
        self,
        original_transaction_id: UUID,
        idempotency_key: str,
        user_id: UUID,
    ) -> dict:
        if not idempotency_key.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Idempotency key cannot be empty.",
            )

        if len(idempotency_key) > 255:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Idempotency key cannot exceed 255 characters.",
            )

        try:
            with UnitOfWork() as uow:
                session = uow.session
                repo = LedgerRepository(session)

                # Serialize reversal attempts for the original transaction.
                original_statement = (
                    select(LedgerTransactionModel)
                    .options(
                        selectinload(
                            LedgerTransactionModel.entries
                        )
                    )
                    .where(
                        LedgerTransactionModel.id
                        == original_transaction_id
                    )
                    .with_for_update()
                )

                original = session.execute(
                    original_statement
                ).scalar_one_or_none()

                if original is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Original transaction not found.",
                    )

                if len(original.entries) != 2:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "Only simple two-entry payout transactions "
                            "can be reversed."
                        ),
                    )

                debit_entries = [
                    entry
                    for entry in original.entries
                    if entry.direction == "DEBIT"
                ]
                credit_entries = [
                    entry
                    for entry in original.entries
                    if entry.direction == "CREDIT"
                ]

                if (
                    len(debit_entries) != 1
                    or len(credit_entries) != 1
                ):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "The original transaction is not a valid "
                            "two-entry payout."
                        ),
                    )

                original_debit = debit_entries[0]
                original_credit = credit_entries[0]

                if (
                    original_debit.account_id
                    == original_credit.account_id
                    or Decimal(original_debit.amount)
                    <= 0
                    or Decimal(original_debit.amount)
                    != Decimal(original_credit.amount)
                ):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "The original transaction has invalid "
                            "payout entries."
                        ),
                    )

                # Identify the workspace without loading potentially stale
                # account ORM objects before acquiring their row locks.
                account_ids = [
                    original_debit.account_id,
                    original_credit.account_id,
                ]

                account_rows = session.execute(
                    select(
                        LedgerAccountModel.id,
                        LedgerAccountModel.workspace_id,
                    ).where(
                        LedgerAccountModel.id.in_(account_ids)
                    )
                ).all()

                if len(account_rows) != len(set(account_ids)):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "An account referenced by the original "
                            "transaction no longer exists."
                        ),
                    )

                workspace_ids = {
                    row.workspace_id
                    for row in account_rows
                }

                if len(workspace_ids) != 1:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "The original transaction spans multiple "
                            "workspaces and cannot be reversed."
                        ),
                    )

                workspace_id = next(iter(workspace_ids))

                # Lock and verify membership in the same transaction.
                role = require_workspace_membership(
                    session,
                    user_id,
                    workspace_id,
                )

                if role not in FINANCE_ROLES:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=(
                            "Your workspace role cannot perform "
                            "this ledger operation."
                        ),
                    )

                if original.reversal_of_transaction_id is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="A reversal transaction cannot be reversed.",
                    )

                # Check for an existing reversal after obtaining the
                # original transaction lock.
                reversal_statement = (
                    select(LedgerTransactionModel)
                    .options(
                        selectinload(
                            LedgerTransactionModel.entries
                        )
                    )
                    .where(
                        LedgerTransactionModel.reversal_of_transaction_id
                        == original.id
                    )
                )

                existing_reversal = session.execute(
                    reversal_statement
                ).scalar_one_or_none()

                if existing_reversal is not None:
                    if (
                        existing_reversal.idempotency_key
                        == idempotency_key
                    ):
                        return self._build_response(
                            existing_reversal,
                            original.id,
                        )

                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="This transaction has already been reversed.",
                    )

                # Idempotency keys are global across ledger transactions.
                existing_key = repo.get_transaction_by_idempotency_key(
                    idempotency_key
                )

                if existing_key is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "This idempotency key has already been used "
                            "for another transaction."
                        ),
                    )

                # Lock both affected accounts in a consistent order.
                accounts = repo.get_accounts_locked(account_ids)

                if any(account_id not in accounts for account_id in account_ids):
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="An account referenced by the payout was not found.",
                    )

                for account in accounts.values():
                    session.refresh(account)

                if any(
                    account.workspace_id != workspace_id
                    for account in accounts.values()
                ):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An account's workspace does not match the original payout.",
                    )

                # Reverse each entry: DEBIT becomes CREDIT and vice versa.
                reversal_entries = []

                for entry in original.entries:
                    reversed_direction = (
                        "CREDIT"
                        if entry.direction == "DEBIT"
                        else "DEBIT"
                    )
                    amount = Decimal(entry.amount)
                    account = accounts[entry.account_id]

                    if (
                        reversed_direction == "DEBIT"
                        and account.balance < amount
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=(
                                "Insufficient balance to reverse this "
                                "payout without making an account negative."
                            ),
                        )

                    reversal_entries.append(
                        {
                            "account_id": entry.account_id,
                            "amount": amount,
                            "direction": reversed_direction,
                        }
                    )

                reversal = repo.create_transaction_batch(
                    idempotency_key=idempotency_key,
                    description=(
                        f"Reversal of transaction {original.id}"
                    ),
                    entries_data=reversal_entries,
                    reversal_of_transaction_id=original.id,
                )

                return self._build_response(
                    reversal,
                    original.id,
                )

        except IntegrityError as exc:
            # UnitOfWork has rolled back before this handler is reached.
            # The unique constraints protect against duplicate reversal
            # references and globally duplicate idempotency keys.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "The transaction has already been reversed, "
                    "or the idempotency key is already in use."
                ),
            ) from exc