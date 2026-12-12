from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select

from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.repositories.task_repo import TaskRepository

from app.outbound.persistence_sqla.models.task import (
    TaskModel,
    TaskSubmissionModel,
)

from app.outbound.persistence_sqla.models.user import (
    WorkspaceModel,
    workspace_memberships,
)


class AddTaskDependencyCommand:

    def execute(
        self,
        predecessor_id: UUID,
        successor_id: UUID,
        user_id: UUID = None,
    ) -> dict:

        if predecessor_id == successor_id:
            raise HTTPException(
                status_code=400,
                detail="A task cannot depend on itself.",
            )

        with UnitOfWork() as uow:

            session = uow.session
            repo = TaskRepository(session)

            pred_task = session.get(
                TaskModel, predecessor_id
            )

            succ_task = session.get(
                TaskModel, successor_id
            )

            if not pred_task or not succ_task:
                raise HTTPException(
                    status_code=404,
                    detail="Predecessor or successor task not found.",
                )

            if pred_task.workspace_id != succ_task.workspace_id:
                raise HTTPException(
                    status_code=403,
                    detail="Cross-workspace task dependencies are not allowed.",
                )

            workspace_id = pred_task.workspace_id

            workspace = session.execute(
                select(WorkspaceModel)
                .where(
                    WorkspaceModel.id == workspace_id
                )
                .with_for_update()
            ).scalar_one_or_none()

            if workspace is None:
                raise HTTPException(
                    status_code=404,
                    detail="Workspace not found.",
                )

            # Authorization inside the same transaction.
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

                if role not in {"ADMIN", "MANAGER"}:
                    raise HTTPException(
                        status_code=403,
                        detail="Only managers can create task dependencies.",
                    )

            # Prevent changes to prerequisites once
            # developers have submitted the successor task.
            existing_submission = session.execute(
                select(TaskSubmissionModel.id)
                .where(
                    TaskSubmissionModel.task_id
                    == successor_id
                )
                .limit(1)
            ).scalar_one_or_none()

            if existing_submission is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot add prerequisites to a task that already has submissions.",
                )

            has_cycle = repo.check_dependency_cycle(
                predecessor_id,
                successor_id,
            )

            if has_cycle:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Cycle detected: This dependency creates an "
                        "infinite loop in the workflow graph."
                    ),
                )

            repo.add_dependency(
                predecessor_id,
                successor_id,
            )

            return {
                "status": "success",
                "message": "Task dependency link established successfully",
                "predecessor_id": str(predecessor_id),
                "successor_id": str(successor_id),
            }