from datetime import datetime
from decimal import Decimal
from app.outbound.persistence_sqla.models.ledger import TaskRewardModel
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.commands.create_task_cmd import CreateTaskCommand
from app.core.commands.add_dependency_cmd import AddTaskDependencyCommand
from app.core.queries.get_task_dag_query import GetTaskDagQuery

from app.inbound.http.v1.auth import get_current_user
from app.inbound.http.v1.workspace_access import (
    require_workspace_membership,
)

from app.inbound.http.v1.workspaces import (
    lock_workspace,
    get_membership_role_for_update,
    require_manager,
)

from app.outbound.persistence_sqla.database import get_db

from app.outbound.persistence_sqla.models.task import (
    TaskModel,
    TaskSubmissionModel,
    task_dependencies,
)

from app.outbound.persistence_sqla.models.user import UserModel


router = APIRouter(
    prefix="/tasks",
    tags=["Tasks & Workflows"],
)


class SubmitTaskRequest(BaseModel):
    submission_url: HttpUrl
    notes: str | None = None


class ReviewSubmissionRequest(BaseModel):
    approved: bool
    feedback: str | None = None


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def get_task_or_404(db: Session, task_id: UUID):
    task = db.get(TaskModel, task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found.",
        )

    return task


def require_developer(
    db: Session,
    workspace_id: UUID,
    user_id: UUID,
):
    role = get_membership_role_for_update(
        db,
        workspace_id,
        user_id,
    )

    if role != "DEVELOPER":
        raise HTTPException(
            status_code=403,
            detail="Only approved workspace developers can submit tasks.",
        )


def get_missing_prerequisites(
    db: Session,
    task_id: UUID,
    developer_id: UUID,
):
    predecessors = db.execute(
        select(TaskModel.id, TaskModel.title)
        .join(
            task_dependencies,
            TaskModel.id == task_dependencies.c.predecessor_id,
        )
        .where(
            task_dependencies.c.successor_id == task_id
        )
    ).all()

    if not predecessors:
        return []

    predecessor_ids = [
        predecessor.id
        for predecessor in predecessors
    ]

    approved_ids = set(
        db.execute(
            select(TaskSubmissionModel.task_id)
            .where(
                TaskSubmissionModel.developer_id == developer_id,
                TaskSubmissionModel.task_id.in_(predecessor_ids),
                TaskSubmissionModel.status == "APPROVED",
            )
        ).scalars().all()
    )

    return [
        {
            "task_id": str(predecessor.id),
            "title": predecessor.title,
        }
        for predecessor in predecessors
        if predecessor.id not in approved_ids
    ]


def serialize_submission(submission):
    return {
        "submission_id": str(submission.id),
        "task_id": str(submission.task_id),
        "developer_id": str(submission.developer_id),
        "attempt_number": submission.attempt_number,
        "submission_url": submission.submission_url,
        "notes": submission.notes,
        "status": submission.status,
        "submitted_at": submission.submitted_at.isoformat(),
        "reviewed_at": (
            submission.reviewed_at.isoformat()
            if submission.reviewed_at
            else None
        ),
        "reviewed_by": (
            str(submission.reviewed_by)
            if submission.reviewed_by
            else None
        ),
        "review_feedback": submission.review_feedback,
    }


# --------------------------------------------------
# MANAGER: CREATE TASK
# --------------------------------------------------

@router.post("/", status_code=status.HTTP_201_CREATED)
def create_new_task(
    workspace_id: UUID,
    title: str,
    reward_points: Decimal,
    description: str = None,
    current_user: UserModel = Depends(get_current_user),
):

    title = title.strip()

    if not title or len(title) > 255:
        raise HTTPException(
            status_code=422,
            detail="Task title must contain 1 to 255 characters.",
        )

    command = CreateTaskCommand()

    return command.execute(
        workspace_id=workspace_id,
        title=title,
        description=description,
        reward_points=reward_points,
        user_id=current_user.id,
    )


# --------------------------------------------------
# MANAGER: CREATE DEPENDENCY
# --------------------------------------------------

@router.post(
    "/dependencies",
    status_code=status.HTTP_201_CREATED,
)
def add_task_dependency(
    predecessor_id: UUID,
    successor_id: UUID,
    current_user: UserModel = Depends(get_current_user),
):
    command = AddTaskDependencyCommand()

    return command.execute(
        predecessor_id=predecessor_id,
        successor_id=successor_id,
        user_id=current_user.id,
    )


# --------------------------------------------------
# EXISTING DAG ENDPOINT
# --------------------------------------------------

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


# --------------------------------------------------
# WORKSPACE TASKS WITH PERSONAL PROGRESS
# --------------------------------------------------

@router.get("/workspace/{workspace_id}")
def list_workspace_tasks(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role = get_membership_role_for_update(
        db,
        workspace_id,
        current_user.id,
    )

    if role is None:
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this workspace.",
        )

    tasks = db.execute(
        select(TaskModel)
        .where(
            TaskModel.workspace_id == workspace_id
        )
        .order_by(TaskModel.created_at)
    ).scalars().all()

    submissions = db.execute(
        select(TaskSubmissionModel)
        .join(
            TaskModel,
            TaskModel.id == TaskSubmissionModel.task_id,
        )
        .where(
            TaskModel.workspace_id == workspace_id,
            TaskSubmissionModel.developer_id == current_user.id,
        )
        .order_by(
            TaskSubmissionModel.task_id,
            TaskSubmissionModel.attempt_number.desc(),
        )
    ).scalars().all()

    rewarded_task_ids = set(
        db.execute(
            select(TaskRewardModel.task_id)
            .join(
                TaskModel,
                TaskModel.id == TaskRewardModel.task_id,
            )
            .where(TaskModel.workspace_id == workspace_id)
        ).scalars().all()
    )

    submission_history_map = {}

    for submission in submissions:
        submission_history_map.setdefault(
            submission.task_id,
            [],
        ).append(submission)

    result = []

    for task in tasks:
        history = submission_history_map.get(
            task.id,
            [],
        )

        latest_submission = (
            history[0] if history else None
        )

        missing = get_missing_prerequisites(
            db,
            task.id,
            current_user.id,
        )

        if latest_submission is not None:
            personal_status = latest_submission.status

        elif missing:
            personal_status = "LOCKED"

        else:
            personal_status = "AVAILABLE"

        can_submit = (
            role == "DEVELOPER"
            and not missing
            and (
                latest_submission is None
                or latest_submission.status == "REJECTED"
            )
        )

        result.append({
            "task_id": str(task.id),
            "title": task.title,
            "description": task.description,
            "created_at": task.created_at.isoformat(),
            "reward_points": (
                float(task.reward_points)
                if task.reward_points is not None
                else None
            ),
            "reward_awarded": task.id in rewarded_task_ids,
            "status": task.status,
            "personal_status": (
                personal_status
                if role == "DEVELOPER"
                else None
            ),
            "can_submit": can_submit,
            "missing_prerequisites": (
                missing
                if role == "DEVELOPER"
                else []
            ),
            "my_submission": (
                serialize_submission(latest_submission)
                if latest_submission is not None
                else None
            ),
            "submission_count": len(history),
            "submission_history": [
                serialize_submission(submission)
                for submission in history
            ],
        })

    return {
        "status": "success",
        "data": result,
    }


# --------------------------------------------------
# DEVELOPER: SUBMIT TASK
# Every attempt creates a separate record.
# --------------------------------------------------

@router.post(
    "/{task_id}/submissions",
    status_code=status.HTTP_201_CREATED,
)
def submit_task(
    task_id: UUID,
    payload: SubmitTaskRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = get_task_or_404(db, task_id)

    lock_workspace(
        db,
        task.workspace_id,
    )

    require_developer(
        db,
        task.workspace_id,
        current_user.id,
    )

    missing = get_missing_prerequisites(
        db,
        task_id,
        current_user.id,
    )

    if missing:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Complete all prerequisites before submitting this task.",
                "missing_prerequisites": missing,
            },
        )

    previous_submissions = db.execute(
        select(TaskSubmissionModel)
        .where(
            TaskSubmissionModel.task_id == task_id,
            TaskSubmissionModel.developer_id == current_user.id,
        )
        .order_by(
            TaskSubmissionModel.attempt_number.desc()
        )
        .with_for_update()
    ).scalars().all()

    if any(
        submission.status == "APPROVED"
        for submission in previous_submissions
    ):
        raise HTTPException(
            status_code=409,
            detail="You have already completed this task.",
        )

    if any(
        submission.status == "PENDING"
        for submission in previous_submissions
    ):
        raise HTTPException(
            status_code=409,
            detail="Your submission is awaiting manager review.",
        )

    next_attempt_number = (
        previous_submissions[0].attempt_number + 1
        if previous_submissions
        else 1
    )

    submission = TaskSubmissionModel(
        task_id=task_id,
        developer_id=current_user.id,
        attempt_number=next_attempt_number,
        submission_url=str(payload.submission_url),
        notes=payload.notes,
        status="PENDING",
        submitted_at=datetime.utcnow(),
    )

    db.add(submission)
    db.flush()

    result = {
        "status": "success",
        "message": "Task submitted successfully",
        "data": serialize_submission(submission),
    }

    db.commit()

    return result


# --------------------------------------------------
# DEVELOPER: VIEW PERSONAL SUBMISSION HISTORY
# --------------------------------------------------

@router.get("/{task_id}/submissions/me")
def get_my_submission_history(
    task_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = get_task_or_404(db, task_id)

    require_workspace_membership(
        db,
        current_user.id,
        task.workspace_id,
    )

    submissions = db.execute(
        select(TaskSubmissionModel)
        .where(
            TaskSubmissionModel.task_id == task_id,
            TaskSubmissionModel.developer_id == current_user.id,
        )
        .order_by(
            TaskSubmissionModel.attempt_number.desc()
        )
    ).scalars().all()

    return {
        "status": "success",
        "data": [
            serialize_submission(submission)
            for submission in submissions
        ],
    }


# --------------------------------------------------
# MANAGER: VIEW ALL SUBMISSION ATTEMPTS
# --------------------------------------------------

@router.get("/{task_id}/submissions")
def list_task_submissions(
    task_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = get_task_or_404(db, task_id)

    require_manager(
        db,
        task.workspace_id,
        current_user.id,
    )

    rows = db.execute(
        select(TaskSubmissionModel, UserModel)
        .join(
            UserModel,
            UserModel.id == TaskSubmissionModel.developer_id,
        )
        .where(
            TaskSubmissionModel.task_id == task_id
        )
        .order_by(
            TaskSubmissionModel.submitted_at.asc(),
            TaskSubmissionModel.id.asc(),
        )
    ).all()

    result = []

    for submission, developer in rows:
        data = serialize_submission(submission)

        data["developer_name"] = developer.full_name
        data["developer_email"] = developer.email

        result.append(data)

    return {
        "status": "success",
        "data": result,
    }


# --------------------------------------------------
# MANAGER: APPROVE OR REJECT INDIVIDUAL ATTEMPT
# --------------------------------------------------

@router.patch(
    "/{task_id}/submissions/{submission_id}/review"
)
def review_task_submission(
    task_id: UUID,
    submission_id: UUID,
    payload: ReviewSubmissionRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = get_task_or_404(db, task_id)

    lock_workspace(
        db,
        task.workspace_id,
    )

    require_manager(
        db,
        task.workspace_id,
        current_user.id,
    )

    submission = db.execute(
        select(TaskSubmissionModel)
        .where(
            TaskSubmissionModel.id == submission_id,
            TaskSubmissionModel.task_id == task_id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if submission is None:
        raise HTTPException(
            status_code=404,
            detail="Submission not found.",
        )

    if submission.status != "PENDING":
        raise HTTPException(
            status_code=409,
            detail="This submission has already been reviewed.",
        )

    if payload.approved:
        require_developer(
            db,
            task.workspace_id,
            submission.developer_id,
        )

        missing = get_missing_prerequisites(
            db,
            task_id,
            submission.developer_id,
        )

        if missing:
            raise HTTPException(
                status_code=409,
                detail="Developer has incomplete prerequisites.",
            )

        submission.status = "APPROVED"

    else:
        submission.status = "REJECTED"

    submission.reviewed_by = current_user.id
    submission.reviewed_at = datetime.utcnow()
    submission.review_feedback = payload.feedback

    db.flush()

    result = {
        "status": "success",
        "message": f"Submission {submission.status.lower()}",
        "data": serialize_submission(submission),
    }

    db.commit()

    return result