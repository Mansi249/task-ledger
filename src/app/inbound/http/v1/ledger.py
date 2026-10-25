from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.commands.process_payout_cmd import ProcessPayoutCommand
from app.core.commands.reverse_payout_cmd import ReversePayoutCommand
from app.inbound.http.v1.auth import get_current_user
from app.inbound.http.v1.workspace_access import require_workspace_membership
from app.outbound.persistence_sqla.database import get_db
from app.outbound.persistence_sqla.models.ledger import LedgerAccountModel
from app.outbound.persistence_sqla.models.user import UserModel


router = APIRouter(prefix="/ledger", tags=["Fintech Ledger & Payouts"])

FINANCE_ROLES = {"ADMIN", "MANAGER"}


class PayoutRequestSchema(BaseModel):
    """Validate incoming financial payout requests."""

    source_account_id: UUID
    destination_account_id: UUID
    amount: Decimal
    description: str = "Task Payout"


def require_finance_role(role: str) -> None:
    if role not in FINANCE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your workspace role cannot perform this ledger operation.",
        )


@router.post("/accounts", status_code=status.HTTP_201_CREATED)
def create_ledger_account(
    workspace_id: UUID,
    initial_balance: Decimal = Decimal("0.00"),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role = require_workspace_membership(
        db,
        current_user.id,
        workspace_id,
    )
    require_finance_role(role)

    if initial_balance < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Initial balance cannot be negative.",
        )

    account = LedgerAccountModel(
        workspace_id=workspace_id,
        balance=initial_balance,
    )
    db.add(account)
    db.flush()

    result = {
        "status": "success",
        "message": "Ledger account created successfully",
        "data": {
            "account_id": str(account.id),
            "workspace_id": str(account.workspace_id),
            "balance": float(account.balance),
        },
    }

    db.commit()
    return result


@router.post("/payouts", status_code=status.HTTP_200_OK)
def process_payout(
    payload: PayoutRequestSchema,
    x_idempotency_key: str = Header(
        ...,
        description="Unique key to prevent duplicate payouts",
        alias="X-Idempotency-Key",
    ),
    current_user: UserModel = Depends(get_current_user),
):
    command = ProcessPayoutCommand()

    return command.execute(
        source_account_id=payload.source_account_id,
        destination_account_id=payload.destination_account_id,
        amount=payload.amount,
        description=payload.description,
        idempotency_key=x_idempotency_key,
        user_id=current_user.id,
    )


@router.post(
    "/transactions/{transaction_id}/reversal",
    status_code=status.HTTP_200_OK,
)
def reverse_payout(
    transaction_id: UUID,
    x_idempotency_key: str = Header(
        ...,
        description="Unique key for this reversal request",
        alias="X-Idempotency-Key",
    ),
    current_user: UserModel = Depends(get_current_user),
):
    command = ReversePayoutCommand()

    return command.execute(
        original_transaction_id=transaction_id,
        idempotency_key=x_idempotency_key,
        user_id=current_user.id,
    )


@router.get("/accounts/{account_id}/balance")
def get_account_balance(
    account_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = db.get(LedgerAccountModel, account_id)

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ledger account not found.",
        )

    role = require_workspace_membership(
        db,
        current_user.id,
        account.workspace_id,
    )
    require_finance_role(role)

    return {
        "account_id": str(account.id),
        "workspace_id": str(account.workspace_id),
        "balance": float(account.balance),
    }