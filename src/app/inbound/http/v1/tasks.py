from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.commands.create_task_cmd import CreateTaskCommand
from app.core.commands.add_dependency_cmd import AddTaskDependencyCommand
from app.core.queries.get_task_dag_query import GetTaskDagQuery

from app.inbound.http.v1.auth import get_current_user
from app.inbound.http.v1.workspace_access import require_workspace_membership

from app.outbound.persistence_sqla.database import get_db
from app.outbound.persistence_sqla.models.task import TaskModel
from app.outbound.persistence_sqla.models.user import UserModel


router = APIRouter(prefix="/tasks", tags=["Tasks & Workflows"])


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_new_task(
    workspace_id: UUID,
    title: str,
    description: str = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_workspace_membership(
        db,
        current_user.id,
        workspace_id,
    )

    command = CreateTaskCommand()

    return command.execute(
        workspace_id=workspace_id,
        title=title,
        description=description,
    )


@router.post("/dependencies", status_code=status.HTTP_201_CREATED)
def add_task_dependency(
    predecessor_id: UUID,
    successor_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Determine which workspace owns the predecessor.
    predecessor = (
        db.query(TaskModel)
        .filter(TaskModel.id == predecessor_id)
        .first()
    )

    if predecessor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Predecessor or successor task not found.",
        )

    require_workspace_membership(
        db,
        current_user.id,
        predecessor.workspace_id,
    )

    command = AddTaskDependencyCommand()

    return command.execute(predecessor_id, successor_id)


@router.get("/dag/{workspace_id}")
def get_workspace_dag(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_workspace_membership(
        db,
        current_user.id,
        workspace_id,
    )

    query = GetTaskDagQuery()

    return query.execute(workspace_id)