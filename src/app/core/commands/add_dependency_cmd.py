from uuid import UUID

from fastapi import HTTPException, status

from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.repositories.task_repo import TaskRepository
from app.outbound.persistence_sqla.models.task import TaskModel
from app.outbound.persistence_sqla.models.user import WorkspaceModel


class AddTaskDependencyCommand:
    """
    Business logic command handler for creating a task dependency edge.

    The workspace row is locked while checking and inserting the dependency.
    This prevents concurrent requests in the same workspace from passing
    the cycle check independently and creating a cycle together.
    """

    def __init__(self):
        pass

    def execute(self, predecessor_id: UUID, successor_id: UUID) -> dict:
        # 1. A task cannot depend on itself.
        if predecessor_id == successor_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A task cannot depend on itself.",
            )

        # 2. Run the complete workflow in one database transaction.
        with UnitOfWork() as uow:
            repo = TaskRepository(uow.session)

            # 3. Find both tasks.
            pred_task = (
                uow.session.query(TaskModel)
                .filter_by(id=predecessor_id)
                .first()
            )
            succ_task = (
                uow.session.query(TaskModel)
                .filter_by(id=successor_id)
                .first()
            )

            if not pred_task or not succ_task:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Predecessor or successor task not found.",
                )

            # 4. Dependencies cannot cross workspace boundaries.
            if pred_task.workspace_id != succ_task.workspace_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cross-workspace task dependencies are not allowed.",
                )

            workspace_id = pred_task.workspace_id

            # 5. Lock the shared workspace row.
            # Concurrent dependency requests for this workspace must wait
            # until the current transaction commits or rolls back.
            workspace = (
                uow.session.query(WorkspaceModel)
                .filter_by(id=workspace_id)
                .with_for_update()
                .first()
            )

            if not workspace:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Workspace not found.",
                )

            # 6. Check for a cycle AFTER acquiring the lock.
            # Under PostgreSQL's default READ COMMITTED isolation, this
            # query can see a dependency committed by the preceding request.
            has_cycle = repo.check_dependency_cycle(
                predecessor_id,
                successor_id,
            )

            if has_cycle:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        "Cycle detected: This dependency creates an "
                        "infinite loop in the workflow graph."
                    ),
                )

            # 7. Save the dependency within the same transaction.
            repo.add_dependency(predecessor_id, successor_id)

            return {
                "status": "success",
                "message": "Task dependency link established successfully",
                "predecessor_id": str(predecessor_id),
                "successor_id": str(successor_id),
            }