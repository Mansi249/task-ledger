from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.commands.process_payout_cmd import ProcessPayoutCommand
from app.core.commands.reverse_payout_cmd import ReversePayoutCommand
from app.core.commands.award_task_reward_cmd import AwardTaskRewardCommand

from app.inbound.http.v1.auth import get_current_user
from app.inbound.http.v1.workspace_access import require_workspace_membership
from app.inbound.http.v1.workspaces import lock_workspace, require_manager

from app.outbound.persistence_sqla.database import get_db

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
    TaskRewardModel,
)

from app.outbound.persistence_sqla.models.task import TaskModel

from app.outbound.persistence_sqla.models.user import (
    UserModel,
    WorkspaceModel,
    workspace_memberships,
)


router = APIRouter(
    prefix="/ledger",
    tags=["Points & Rewards"],
)

FINANCE_ROLES = {"ADMIN", "MANAGER"}
MAX_BALANCE = Decimal("9999999999999.99")


class PayoutRequestSchema(BaseModel):
    source_account_id: UUID
    destination_account_id: UUID
    amount: Decimal
    description: str = "Task Payout"


class TreasuryRequest(BaseModel):
    initial_points: Decimal


class TaskRewardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: UUID


def require_finance_role(role: str):
    if role not in FINANCE_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Your workspace role cannot perform this ledger operation.",
        )


def check_finance_access(
    db: Session,
    user_id: UUID,
    workspace_id: UUID,
):
    role = db.execute(
        select(workspace_memberships.c.role).where(
            workspace_memberships.c.user_id == user_id,
            workspace_memberships.c.workspace_id == workspace_id,
        )
    ).scalar_one_or_none()

    if role is None:
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this workspace.",
        )

    require_finance_role(role)


def validate_points(amount: Decimal):
    if (
        not amount.is_finite()
        or amount < 0
        or amount > MAX_BALANCE
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid points amount.",
        )

    if amount != amount.quantize(Decimal("0.01")):
        raise HTTPException(
            status_code=422,
            detail="Points must have at most two decimal places.",
        )


def serialize_account(account):
    return {
        "account_id": str(account.id),
        "workspace_id": str(account.workspace_id),
        "account_type": account.account_type,
        "owner_id": (
            str(account.owner_id)
            if account.owner_id
            else None
        ),
        "balance": float(account.balance),
    }


# --------------------------------------------------
# LEGACY WORKSPACE TREASURY INITIALIZATION
# --------------------------------------------------

@router.post(
    "/workspaces/{workspace_id}/treasury",
    status_code=status.HTTP_201_CREATED,
)
def initialize_treasury(
    workspace_id: UUID,
    payload: TreasuryRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_points(payload.initial_points)

    workspace = lock_workspace(db, workspace_id)

    require_manager(
        db,
        workspace_id,
        current_user.id,
    )

    existing = db.execute(
        select(LedgerAccountModel).where(
            LedgerAccountModel.workspace_id == workspace_id,
            LedgerAccountModel.account_type == "TREASURY",
        )
    ).scalar_one_or_none()

    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="Workspace treasury already exists.",
        )

    if workspace.initial_budget is not None:
        raise HTTPException(
            status_code=409,
            detail="Workspace budget is already fixed.",
        )

    if payload.initial_points <= 0:
        raise HTTPException(
            status_code=422,
            detail="Initial budget must be positive.",
        )

    workspace.initial_budget = payload.initial_points

    account = LedgerAccountModel(
        workspace_id=workspace_id,
        account_type="TREASURY",
        balance=payload.initial_points,
    )

    db.add(account)
    db.flush()

    result = {
        "status": "success",
        "message": "Workspace treasury initialized",
        "data": serialize_account(account),
    }

    db.commit()

    return result


# --------------------------------------------------
# MANAGER: WORKSPACE TREASURY ONLY
# --------------------------------------------------

@router.get("/workspaces/{workspace_id}/accounts")
def list_workspace_accounts(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_manager(
        db,
        workspace_id,
        current_user.id,
    )

    accounts = db.execute(
        select(LedgerAccountModel)
        .where(
            LedgerAccountModel.workspace_id == workspace_id,
            LedgerAccountModel.account_type == "TREASURY",
        )
        .order_by(LedgerAccountModel.created_at)
    ).scalars().all()

    return {
        "status": "success",
        "data": [
            {
                **serialize_account(account),
                "owner_name": None,
                "owner_email": None,
            }
            for account in accounts
        ],
    }


# --------------------------------------------------
# MANAGER: REWARD AN APPROVED SUBMISSION
# --------------------------------------------------

@router.post("/tasks/{task_id}/reward")
def award_task_reward(
    task_id: UUID,
    payload: TaskRewardRequest,
    x_idempotency_key: str = Header(
        ...,
        alias="X-Idempotency-Key",
    ),
    current_user: UserModel = Depends(get_current_user),
):
    command = AwardTaskRewardCommand()

    return command.execute(
        task_id=task_id,
        submission_id=payload.submission_id,
        idempotency_key=x_idempotency_key,
        user_id=current_user.id,
    )


# --------------------------------------------------
# PERSONAL POINTS BALANCE
# --------------------------------------------------

@router.get("/me/balance")
def get_my_points_balance(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(LedgerAccountModel, WorkspaceModel)
        .join(
            WorkspaceModel,
            WorkspaceModel.id == LedgerAccountModel.workspace_id,
        )
        .where(
            LedgerAccountModel.owner_id == current_user.id,
            LedgerAccountModel.account_type == "DEVELOPER",
        )
        .order_by(WorkspaceModel.name)
    ).all()

    total = sum(
        (
            account.balance
            for account, workspace in rows
        ),
        Decimal("0.00"),
    )

    return {
        "status": "success",
        "data": {
            "total_points": float(total),
            "accounts": [
                {
                    **serialize_account(account),
                    "workspace_name": workspace.name,
                }
                for account, workspace in rows
            ],
        },
    }


# --------------------------------------------------
# PERSONAL RECEIVED REWARD HISTORY
# --------------------------------------------------

@router.get("/me/rewards")
def get_my_rewards(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            TaskRewardModel,
            TaskModel,
            WorkspaceModel,
        )
        .join(
            TaskModel,
            TaskModel.id == TaskRewardModel.task_id,
        )
        .join(
            WorkspaceModel,
            WorkspaceModel.id == TaskModel.workspace_id,
        )
        .where(
            TaskRewardModel.developer_id == current_user.id
        )
        .order_by(TaskRewardModel.created_at.desc())
    ).all()

    return {
        "status": "success",
        "data": [
            {
                "reward_id": str(reward.id),
                "task_id": str(task.id),
                "task_title": task.title,
                "workspace_id": str(workspace.id),
                "workspace_name": workspace.name,
                "transaction_id": str(reward.transaction_id),
                "points": float(reward.amount),
                "received_at": reward.created_at.isoformat(),
            }
            for reward, task, workspace in rows
        ],
    }


# --------------------------------------------------
# MANAGER: PERSONALLY ISSUED WORKSPACE REWARDS
# --------------------------------------------------

@router.get("/workspaces/{workspace_id}/rewards")
def list_workspace_rewards(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_manager(
        db,
        workspace_id,
        current_user.id,
    )

    rows = db.execute(
        select(
            TaskRewardModel,
            TaskModel,
            UserModel,
        )
        .join(
            TaskModel,
            TaskModel.id == TaskRewardModel.task_id,
        )
        .join(
            UserModel,
            UserModel.id == TaskRewardModel.developer_id,
        )
        .where(
            TaskModel.workspace_id == workspace_id,
            TaskRewardModel.awarded_by == current_user.id,
        )
        .order_by(TaskRewardModel.created_at.desc())
    ).all()

    return {
        "status": "success",
        "data": [
            {
                "reward_id": str(reward.id),
                "task_id": str(task.id),
                "task_title": task.title,
                "submission_id": str(reward.submission_id),
                "developer_id": str(developer.id),
                "developer_name": developer.full_name,
                "developer_email": developer.email,
                "transaction_id": str(reward.transaction_id),
                "awarded_by": str(reward.awarded_by),
                "points": float(reward.amount),
                "created_at": reward.created_at.isoformat(),
            }
            for reward, task, developer in rows
        ],
    }


# --------------------------------------------------
# LEGACY ACCOUNT CREATION
# --------------------------------------------------

@router.post(
    "/accounts",
    status_code=status.HTTP_201_CREATED,
)
def create_ledger_account(
    workspace_id: UUID,
    initial_balance: Decimal = Decimal("0.00"),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lock_workspace(db, workspace_id)

    require_manager(
        db,
        workspace_id,
        current_user.id,
    )

    workspace = db.get(WorkspaceModel, workspace_id)

    if workspace.initial_budget is not None:
        raise HTTPException(
            status_code=409,
            detail="Manual accounts are disabled for fixed-budget workspaces.",
        )

    validate_points(initial_balance)

    account = LedgerAccountModel(
        workspace_id=workspace_id,
        account_type="LEGACY",
        balance=initial_balance,
    )

    db.add(account)
    db.flush()

    result = {
        "status": "success",
        "message": "Ledger account created successfully",
        "data": serialize_account(account),
    }

    db.commit()

    return result


# --------------------------------------------------
# LEGACY PAYOUT
# --------------------------------------------------

@router.post("/payouts")
def process_payout(
    payload: PayoutRequestSchema,
    x_idempotency_key: str = Header(
        ...,
        alias="X-Idempotency-Key",
    ),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    source = db.get(
        LedgerAccountModel,
        payload.source_account_id,
    )

    destination = db.get(
        LedgerAccountModel,
        payload.destination_account_id,
    )

    if source is None or destination is None:
        raise HTTPException(
            status_code=404,
            detail="One or both accounts not found.",
        )

    check_finance_access(
        db,
        current_user.id,
        source.workspace_id,
    )

    if source.workspace_id != destination.workspace_id:
        raise HTTPException(
            status_code=403,
            detail="Accounts must belong to the same workspace.",
        )

    if (
        source.account_type != "LEGACY"
        or destination.account_type != "LEGACY"
    ):
        raise HTTPException(
            status_code=403,
            detail="Managed points accounts require the task reward endpoint.",
        )

    validate_points(payload.amount)

    command = ProcessPayoutCommand()

    return command.execute(
        source_account_id=payload.source_account_id,
        destination_account_id=payload.destination_account_id,
        amount=payload.amount,
        description=payload.description,
        idempotency_key=x_idempotency_key,
        user_id=current_user.id,
    )


# --------------------------------------------------
# LEGACY REVERSAL
# --------------------------------------------------

@router.post("/transactions/{transaction_id}/reversal")
def reverse_payout(
    transaction_id: UUID,
    x_idempotency_key: str = Header(
        ...,
        alias="X-Idempotency-Key",
    ),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    transaction = db.get(
        LedgerTransactionModel,
        transaction_id,
    )

    if transaction is None:
        raise HTTPException(
            status_code=404,
            detail="Transaction not found.",
        )

    accounts = db.execute(
        select(LedgerAccountModel)
        .join(
            TransactionEntryModel,
            TransactionEntryModel.account_id == LedgerAccountModel.id,
        )
        .where(
            TransactionEntryModel.transaction_id == transaction_id
        )
    ).scalars().all()

    if not accounts:
        raise HTTPException(
            status_code=409,
            detail="Transaction has no ledger accounts.",
        )

    for account in accounts:
        check_finance_access(
            db,
            current_user.id,
            account.workspace_id,
        )

        if account.account_type != "LEGACY":
            raise HTTPException(
                status_code=409,
                detail="Task rewards cannot be reversed through the legacy payout endpoint.",
            )

    command = ReversePayoutCommand()

    return command.execute(
        original_transaction_id=transaction_id,
        idempotency_key=x_idempotency_key,
        user_id=current_user.id,
    )


# --------------------------------------------------
# ACCOUNT BALANCE WITH OWNER PRIVACY
# --------------------------------------------------

@router.get("/accounts/{account_id}/balance")
def get_account_balance(
    account_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = db.get(
        LedgerAccountModel,
        account_id,
    )

    if account is None:
        raise HTTPException(
            status_code=404,
            detail="Ledger account not found.",
        )

    # Developer accounts are strictly private.
    # Even workspace administrators cannot inspect them.
    if account.account_type == "DEVELOPER":
        if account.owner_id != current_user.id:
            raise HTTPException(
                status_code=404,
                detail="Ledger account not found.",
            )

        return serialize_account(account)

    # Treasury and legacy accounts retain finance permissions.
    role = require_workspace_membership(
        db,
        current_user.id,
        account.workspace_id,
    )

    require_finance_role(role)

    return serialize_account(account)