from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)


class LedgerRepository:
    """Database operations for ledger accounts and payout transactions."""

    def __init__(self, session: Session):
        self.session = session

    def get_transaction_by_idempotency_key(
        self,
        idempotency_key: str,
    ) -> LedgerTransactionModel | None:
        statement = (
            select(LedgerTransactionModel)
            .options(selectinload(LedgerTransactionModel.entries))
            .where(
                LedgerTransactionModel.idempotency_key == idempotency_key
            )
        )
        return self.session.execute(statement).scalar_one_or_none()

    def check_idempotency(self, idempotency_key: str) -> bool:
        return (
            self.get_transaction_by_idempotency_key(idempotency_key)
            is not None
        )

    def matches_payout_request(
        self,
        transaction: LedgerTransactionModel,
        source_account_id: UUID,
        destination_account_id: UUID,
        amount: Decimal,
        description: str,
    ) -> bool:
        if transaction.description != description:
            return False

        if len(transaction.entries) != 2:
            return False

        expected = [
            (source_account_id, amount, "DEBIT"),
            (destination_account_id, amount, "CREDIT"),
        ]

        actual = [
            (
                entry.account_id,
                Decimal(entry.amount),
                entry.direction,
            )
            for entry in transaction.entries
        ]

        sort_key = lambda row: (str(row[0]), row[2], row[1])

        return sorted(actual, key=sort_key) == sorted(
            expected,
            key=sort_key,
        )

    def build_payout_response(
        self,
        transaction: LedgerTransactionModel,
    ) -> dict[str, Any]:
        debit_entry = next(
            (
                entry
                for entry in transaction.entries
                if entry.direction == "DEBIT"
            ),
            None,
        )

        if debit_entry is None:
            raise ValueError(
                "Cannot reconstruct payout: debit entry is missing."
            )

        return {
            "status": "success",
            "message": "Payout processed successfully",
            "data": {
                "transaction_id": str(transaction.id),
                "idempotency_key": transaction.idempotency_key,
                "amount": float(debit_entry.amount),
            },
        }

    def get_accounts_locked(
        self,
        account_ids: list[UUID],
    ) -> dict[UUID, LedgerAccountModel]:
        """Lock accounts in a consistent order to reduce deadlocks."""

        sorted_ids = sorted(set(account_ids), key=str)

        statement = (
            select(LedgerAccountModel)
            .where(LedgerAccountModel.id.in_(sorted_ids))
            .order_by(LedgerAccountModel.id)
            .with_for_update()
        )

        accounts = self.session.execute(statement).scalars().all()
        return {account.id: account for account in accounts}

    def create_transaction_batch(
        self,
        idempotency_key: str,
        description: str,
        entries_data: list[dict[str, Any]],
        reversal_of_transaction_id: UUID | None = None,
    ) -> LedgerTransactionModel:
        """
        Add a transaction and its balanced entries.

        The caller owns the transaction boundary. All inserts and balance
        updates must commit or roll back together.
        """

        if len(entries_data) < 2:
            raise ValueError(
                "A ledger transaction must contain at least two entries."
            )

        normalized_entries = []
        total_debits = Decimal("0")
        total_credits = Decimal("0")

        for data in entries_data:
            direction = data["direction"]
            entry_amount = Decimal(str(data["amount"]))

            if direction not in {"DEBIT", "CREDIT"}:
                raise ValueError(f"Invalid ledger direction: {direction}")

            if entry_amount <= 0:
                raise ValueError(
                    "Ledger entry amounts must be positive."
                )

            normalized_entries.append(
                {
                    "account_id": data["account_id"],
                    "amount": entry_amount,
                    "direction": direction,
                }
            )

            if direction == "DEBIT":
                total_debits += entry_amount
            else:
                total_credits += entry_amount

        if total_debits != total_credits:
            raise ValueError(
                "Unbalanced ledger transaction: debits must equal credits."
            )

        transaction = LedgerTransactionModel(
            idempotency_key=idempotency_key,
            description=description,
            reversal_of_transaction_id=reversal_of_transaction_id,
        )
        self.session.add(transaction)

        # The database unique constraint arbitrates duplicate keys and
        # duplicate reversals.
        self.session.flush()

        for data in normalized_entries:
            account = self.session.get(
                LedgerAccountModel,
                data["account_id"],
            )

            if account is None:
                raise ValueError(
                    f"Ledger account not found: {data['account_id']}"
                )

            self.session.add(
                TransactionEntryModel(
                    transaction_id=transaction.id,
                    account_id=data["account_id"],
                    amount=data["amount"],
                    direction=data["direction"],
                )
            )

            if data["direction"] == "DEBIT":
                account.balance -= data["amount"]
            else:
                account.balance += data["amount"]

        self.session.flush()
        return transaction