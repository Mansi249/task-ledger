from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.repositories.task_repo import (
    TaskRepository,
)
from app.outbound.persistence_sqla.models.user import (
    workspace_memberships,
)
from app.core.commands.workspace_budget import (
    validate_budget_points,
    lock_workspace,
    calculate_workspace_budget,
    serialize_budget,
)


class CreateTaskCommand:

    def execute(
        self,
        workspace_id: UUID,
        title: str,
        description: str = None,
        reward_points: Decimal = None,
        user_id: UUID = None,
    ) -> dict:

        with UnitOfWork() as uow:
            session = uow.session
            repo = TaskRepository(session)

            workspace = lock_workspace(
                session,
                workspace_id,
            )

            if user_id is not None:
                role = session.execute(
                    select(workspace_memberships.c.role)
                    .where(
                        workspace_memberships.c.workspace_id
                        == workspace_id,
                        workspace_memberships.c.user_id
                        == user_id,
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                if role is None:
                    raise HTTPException(
                        status_code=403,
                        detail="You are not a member of this workspace.",
                    )

                if role not in {"ADMIN", "MANAGER"}:
                    raise HTTPException(
                        status_code=403,
                        detail="Only workspace managers or administrators can perform this action.",
                    )

            budget = None

            if workspace.initial_budget is not None:
                reward_points = validate_budget_points(
                    reward_points
                )

                budget = calculate_workspace_budget(
                    session,
                    workspace,
                )

                if reward_points > budget["available_points"]:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "message": "Insufficient unallocated workspace points.",
                            "available_points": float(
                                budget["available_points"]
                            ),
                            "requested_points": float(
                                reward_points
                            ),
                        },
                    )

            elif reward_points is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Workspace has no fixed initial budget.",
                )

            task = repo.create_task(
                workspace_id=workspace_id,
                title=title,
                description=description,
            )

            task.reward_points = reward_points

            session.flush()

            if budget is not None:
                budget = calculate_workspace_budget(
                    session,
                    workspace,
                )

            return {
                "status": "success",
                "message": "Task created successfully",
                "data": {
                    "task_id": str(task.id),
                    "title": task.title,
                    "status": task.status,
                    "reward_points": (
                        float(task.reward_points)
                        if task.reward_points is not None
                        else None
                    ),
                    "budget": (
                        serialize_budget(budget)
                        if budget is not None
                        else None
                    ),
                },
            }