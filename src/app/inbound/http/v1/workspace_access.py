from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.outbound.persistence_sqla.models.user import workspace_memberships


def require_workspace_membership(
    db: Session,
    user_id: UUID,
    workspace_id: UUID,
) -> str:
    """
    Require workspace membership and lock the membership row.

    The lock remains held by this request's database session while
    the endpoint executes. Concurrent role changes or membership
    removal must wait for this transaction to finish.
    """

    statement = (
        select(workspace_memberships.c.role)
        .where(
            workspace_memberships.c.user_id == user_id,
            workspace_memberships.c.workspace_id == workspace_id,
        )
        .with_for_update()
    )

    role = db.execute(statement).scalar_one_or_none()

    if role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this workspace.",
        )

    return role