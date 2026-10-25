from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import aliased

from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.models.task import (
    TaskModel,
    task_dependencies,
)


class GetTaskDagQuery:
    """
    Fetch tasks and dependency edges belonging to one workspace only.
    """

    def execute(self, workspace_id: UUID) -> dict:
        with UnitOfWork() as uow:
            # Fetch only tasks in the requested workspace.
            tasks_stmt = select(TaskModel).where(
                TaskModel.workspace_id == workspace_id
            )
            tasks = uow.session.execute(tasks_stmt).scalars().all()

            # Use two aliases to identify the predecessor and successor
            # tasks independently.
            predecessor = aliased(TaskModel)
            successor = aliased(TaskModel)

            # Return an edge only when BOTH tasks belong to this workspace.
            edges_stmt = (
                select(
                    task_dependencies.c.predecessor_id,
                    task_dependencies.c.successor_id,
                )
                .join(
                    predecessor,
                    predecessor.id == task_dependencies.c.predecessor_id,
                )
                .join(
                    successor,
                    successor.id == task_dependencies.c.successor_id,
                )
                .where(
                    predecessor.workspace_id == workspace_id,
                    successor.workspace_id == workspace_id,
                )
            )

            edges = uow.session.execute(edges_stmt).all()

            return {
                "workspace_id": str(workspace_id),
                "tasks": [
                    {
                        "id": str(task.id),
                        "title": task.title,
                        "status": task.status,
                    }
                    for task in tasks
                ],
                "dependencies": [
                    {
                        "predecessor": str(edge.predecessor_id),
                        "successor": str(edge.successor_id),
                    }
                    for edge in edges
                ],
            }