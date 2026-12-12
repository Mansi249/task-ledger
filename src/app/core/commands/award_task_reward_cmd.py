from decimal import Decimal

from app.core.commands.workspace_budget import (
    calculate_workspace_budget,
    validate_budget_points,
)
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.outbound.persistence_sqla.uow import UnitOfWork

from app.outbound.persistence_sqla.repositories.ledger_repo import (
    LedgerRepository,
)

from app.outbound.persistence_sqla.models.user import (
    WorkspaceModel,
    workspace_memberships,
)

from app.outbound.persistence_sqla.models.task import (
    TaskModel,
    TaskSubmissionModel,
)

from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    TaskRewardModel,
)


class AwardTaskRewardCommand:

    def execute(
        self,
        task_id: UUID,
        submission_id: UUID,
        idempotency_key: str,
        user_id: UUID,
    ) -> dict:

        if (
            not idempotency_key.strip()
            or len(idempotency_key) > 255
        ):
            raise HTTPException(
                status_code=422,
                detail="Invalid idempotency key.",
            )

        try:
            with UnitOfWork() as uow:
                session = uow.session
                repo = LedgerRepository(session)

                task = session.get(TaskModel, task_id)

                if task is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Task not found.",
                    )

                workspace_id = task.workspace_id

                # Serialize workspace-level reward operations.
                workspace = session.execute(
                    select(WorkspaceModel)
                    .where(
                        WorkspaceModel.id == workspace_id
                    )
                    .with_for_update()
                ).scalar_one()

                manager_role = session.execute(
                    select(workspace_memberships.c.role)
                    .where(
                        workspace_memberships.c.workspace_id
                        == workspace_id,
                        workspace_memberships.c.user_id
                        == user_id,
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                if manager_role not in {"ADMIN", "MANAGER"}:
                    raise HTTPException(
                        status_code=403,
                        detail="Only managers can award task rewards.",
                    )

                session.refresh(task)

                existing_transaction = (
                    repo.get_transaction_by_idempotency_key(
                        idempotency_key
                    )
                )

                if existing_transaction is not None:

                    existing_reward = session.execute(
                        select(TaskRewardModel).where(
                            TaskRewardModel.transaction_id
                            == existing_transaction.id
                        )
                    ).scalar_one_or_none()

                    if (
                        existing_reward is None
                        or existing_reward.task_id != task_id
                        or existing_reward.submission_id
                        != submission_id
                    ):
                        raise HTTPException(
                            status_code=409,
                            detail="Idempotency key already used for another operation.",
                        )

                    return self.build_response(
                        existing_reward
                    )

                existing_reward = session.execute(
                    select(TaskRewardModel).where(
                        TaskRewardModel.task_id == task_id
                    )
                ).scalar_one_or_none()

                if existing_reward is not None:
                    raise HTTPException(
                        status_code=409,
                        detail="This task has already been rewarded.",
                    )

                if task.reward_points is None:
                    raise HTTPException(
                        status_code=409,
                        detail="This task has no advertised reward.",
                    )

                amount = validate_budget_points(
                    task.reward_points
                )

                calculate_workspace_budget(
                    session,
                    workspace,
                )

                submission = session.execute(
                    select(TaskSubmissionModel)
                    .where(
                        TaskSubmissionModel.id
                        == submission_id,
                        TaskSubmissionModel.task_id
                        == task_id,
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                if submission is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Submission not found.",
                    )

                if submission.status != "APPROVED":
                    raise HTTPException(
                        status_code=409,
                        detail="Only approved submissions can receive rewards.",
                    )

                developer_role = session.execute(
                    select(workspace_memberships.c.role)
                    .where(
                        workspace_memberships.c.workspace_id
                        == workspace_id,
                        workspace_memberships.c.user_id
                        == submission.developer_id,
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                if developer_role != "DEVELOPER":
                    raise HTTPException(
                        status_code=409,
                        detail="The recipient is not an active workspace developer.",
                    )

                treasury_id = session.execute(
                    select(LedgerAccountModel.id).where(
                        LedgerAccountModel.workspace_id
                        == workspace_id,
                        LedgerAccountModel.account_type
                        == "TREASURY",
                    )
                ).scalar_one_or_none()

                if treasury_id is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Initialize the workspace treasury first.",
                    )

                developer_account = session.execute(
                    select(LedgerAccountModel).where(
                        LedgerAccountModel.workspace_id
                        == workspace_id,
                        LedgerAccountModel.owner_id
                        == submission.developer_id,
                        LedgerAccountModel.account_type
                        == "DEVELOPER",
                    )
                ).scalar_one_or_none()

                if developer_account is None:
                    developer_account = LedgerAccountModel(
                        workspace_id=workspace_id,
                        owner_id=submission.developer_id,
                        account_type="DEVELOPER",
                        balance=Decimal("0.00"),
                    )

                    session.add(developer_account)
                    session.flush()

                accounts = repo.get_accounts_locked(
                    [
                        treasury_id,
                        developer_account.id,
                    ]
                )

                treasury = accounts[treasury_id]

                recipient = accounts[
                    developer_account.id
                ]

                session.refresh(treasury)
                session.refresh(recipient)

                if treasury.balance < amount:
                    raise HTTPException(
                        status_code=422,
                        detail="Insufficient points in workspace treasury.",
                    )

                if (
                    recipient.balance + amount
                    > Decimal("9999999999999.99")
                ):
                    raise HTTPException(
                        status_code=422,
                        detail="Recipient balance exceeds the supported limit.",
                    )

                transaction = repo.create_transaction_batch(
                    idempotency_key=idempotency_key,
                    description=f"Reward for task: {task.title}",
                    entries_data=[
                        {
                            "account_id": treasury.id,
                            "amount": amount,
                            "direction": "DEBIT",
                        },
                        {
                            "account_id": recipient.id,
                            "amount": amount,
                            "direction": "CREDIT",
                        },
                    ],
                )

                reward = TaskRewardModel(
                    task_id=task.id,
                    submission_id=submission.id,
                    developer_id=submission.developer_id,
                    transaction_id=transaction.id,
                    awarded_by=user_id,
                    amount=amount,
                )

                session.add(reward)
                session.flush()

                return self.build_response(reward)

        except IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail="Conflicting reward transaction. Retry using the same idempotency key.",
            ) from exc

    @staticmethod
    def build_response(reward):

        return {
            "status": "success",
            "message": "Task reward awarded successfully",
            "data": {
                "reward_id": str(reward.id),
                "task_id": str(reward.task_id),
                "submission_id": str(
                    reward.submission_id
                ),
                "developer_id": str(
                    reward.developer_id
                ),
                "transaction_id": str(
                    reward.transaction_id
                ),
                "amount": float(reward.amount),
                "created_at": reward.created_at.isoformat(),
            },
        }