from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, func

from app.outbound.persistence_sqla.models.user import (
    WorkspaceModel,
)
from app.outbound.persistence_sqla.models.task import (
    TaskModel,
)
from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    TaskRewardModel,
)


ZERO = Decimal("0.00")
MAX_POINTS = Decimal("9999999999999.99")


def validate_budget_points(value, allow_zero=False):
    try:
        amount = Decimal(str(value))
    except Exception:
        raise HTTPException(
            status_code=422,
            detail="Invalid points amount.",
        )

    if (
        not amount.is_finite()
        or amount < ZERO
        or amount > MAX_POINTS
        or (amount == ZERO and not allow_zero)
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

    return amount


def lock_workspace(session, workspace_id):
    workspace = session.execute(
        select(WorkspaceModel)
        .where(WorkspaceModel.id == workspace_id)
        .with_for_update()
    ).scalar_one_or_none()

    if workspace is None:
        raise HTTPException(
            status_code=404,
            detail="Workspace not found.",
        )

    return workspace


def calculate_workspace_budget(session, workspace):
    if workspace.initial_budget is None:
        raise HTTPException(
            status_code=409,
            detail="This legacy workspace has no fixed budget.",
        )

    treasury = session.execute(
        select(LedgerAccountModel).where(
            LedgerAccountModel.workspace_id == workspace.id,
            LedgerAccountModel.account_type == "TREASURY",
        )
    ).scalar_one_or_none()

    if treasury is None:
        raise HTTPException(
            status_code=409,
            detail="Workspace treasury is missing.",
        )

    reserved = session.execute(
        select(
            func.coalesce(
                func.sum(TaskModel.reward_points),
                ZERO,
            )
        )
        .where(
            TaskModel.workspace_id == workspace.id,
            ~select(TaskRewardModel.id)
            .where(TaskRewardModel.task_id == TaskModel.id)
            .exists(),
        )
    ).scalar_one()

    awarded = session.execute(
        select(
            func.coalesce(
                func.sum(TaskRewardModel.amount),
                ZERO,
            )
        )
        .join(
            TaskModel,
            TaskModel.id == TaskRewardModel.task_id,
        )
        .where(TaskModel.workspace_id == workspace.id)
    ).scalar_one()

    available = treasury.balance - reserved

    if (
        available < ZERO
        or treasury.balance + awarded
        != workspace.initial_budget
    ):
        raise HTTPException(
            status_code=409,
            detail="Workspace budget is inconsistent.",
        )

    return {
        "initial_budget": workspace.initial_budget,
        "available_points": available,
        "reserved_points": reserved,
        "awarded_points": awarded,
        "treasury_balance": treasury.balance,
    }


def serialize_budget(budget):
    return {
        key: float(value)
        for key, value in budget.items()
    }