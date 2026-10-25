from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy import select

from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.models.ledger import LedgerAccountModel


class GetBalanceQuery:
    """
    Query handler to fetch the current balance of a specific ledger account.
    """

    def execute(self, account_id: UUID) -> dict:
        with UnitOfWork() as uow:
            account = uow.session.get(LedgerAccountModel, account_id)

            if not account:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ledger account not found.")

            return {
                "account_id": str(account.id),
                "workspace_id": str(account.workspace_id),
                "balance": float(account.balance)
            }