from uuid import UUID
from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.repositories.task_repo import TaskRepository


class CreateTaskCommand:
    """
    Command handler for creating a new task.
    Isolates task creation logic from the HTTP route controller.
    """

    def execute(self, workspace_id: UUID, title: str, description: str = None) -> dict:
        with UnitOfWork() as uow:
            repo = TaskRepository(uow.session)

            task = repo.create_task(
                workspace_id=workspace_id,
                title=title,
                description=description
            )

            return {
                "status": "success",
                "message": "Task created successfully",
                "data": {
                    "task_id": str(task.id),
                    "title": task.title,
                    "status": task.status
                }
            }