from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.inbound.http.v1.auth import get_current_user
from app.outbound.persistence_sqla.database import get_db
from app.outbound.persistence_sqla.models.user import (
    UserModel,
    WorkspaceModel,
    workspace_memberships,
)
from app.outbound.persistence_sqla.uow import UnitOfWork


router = APIRouter(prefix="/workspaces", tags=["Workspaces"])

ALLOWED_ROLES = {"ADMIN", "MANAGER", "MEMBER", "DEVELOPER"}


class CreateWorkspaceRequest(BaseModel):
    name: str


class AddWorkspaceMemberRequest(BaseModel):
    email: str
    role: str = "MEMBER"


def get_membership_role_for_update(
    db: Session,
    workspace_id: UUID,
    user_id: UUID,
):
    """Read and lock a user's membership row, if one exists."""

    statement = (
        select(workspace_memberships.c.role)
        .where(
            workspace_memberships.c.workspace_id == workspace_id,
            workspace_memberships.c.user_id == user_id,
        )
        .with_for_update()
    )

    return db.execute(statement).scalar_one_or_none()


def delete_workspace_membership(
    db: Session,
    workspace_id: UUID,
    user_id: UUID,
):
    """Delete a membership without committing the caller's transaction."""

    statement = delete(workspace_memberships).where(
        workspace_memberships.c.workspace_id == workspace_id,
        workspace_memberships.c.user_id == user_id,
    )

    return db.execute(statement)


def lock_workspace(db: Session, workspace_id: UUID):
    """Lock a workspace while changing its membership."""

    statement = (
        select(WorkspaceModel)
        .where(WorkspaceModel.id == workspace_id)
        .with_for_update()
    )

    workspace = db.execute(statement).scalar_one_or_none()

    if workspace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        )

    return workspace


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: CreateWorkspaceRequest,
    current_user: UserModel = Depends(get_current_user),
):
    name = payload.name.strip()

    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Workspace name cannot be empty.",
        )

    with UnitOfWork() as uow:
        workspace = WorkspaceModel(name=name)
        uow.session.add(workspace)
        uow.session.flush()

        # The creator becomes administrator of this workspace only.
        uow.session.execute(
            workspace_memberships.insert().values(
                user_id=current_user.id,
                workspace_id=workspace.id,
                role="ADMIN",
            )
        )

        return {
            "status": "success",
            "message": "Workspace created successfully",
            "data": {
                "workspace_id": str(workspace.id),
                "name": workspace.name,
                "role": "ADMIN",
            },
        }


@router.get("/")
def list_my_workspaces(
    current_user: UserModel = Depends(get_current_user),
):
    with UnitOfWork() as uow:
        statement = (
            select(
                WorkspaceModel.id,
                WorkspaceModel.name,
                workspace_memberships.c.role,
            )
            .join(
                workspace_memberships,
                workspace_memberships.c.workspace_id == WorkspaceModel.id,
            )
            .where(
                workspace_memberships.c.user_id == current_user.id
            )
            .order_by(WorkspaceModel.name)
        )

        rows = uow.session.execute(statement).all()

        return {
            "status": "success",
            "data": [
                {
                    "workspace_id": str(row.id),
                    "name": row.name,
                    "role": row.role,
                }
                for row in rows
            ],
        }


@router.post(
    "/{workspace_id}/members",
    status_code=status.HTTP_201_CREATED,
)
def add_workspace_member(
    workspace_id: UUID,
    payload: AddWorkspaceMemberRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    email = payload.email.strip().lower()
    role = payload.role.strip().upper()

    if role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Role must be one of: "
                f"{', '.join(sorted(ALLOWED_ROLES))}."
            ),
        )

    # Membership mutations for one workspace are serialized by this lock.
    lock_workspace(db, workspace_id)

    administrator_role = get_membership_role_for_update(
        db,
        workspace_id,
        current_user.id,
    )

    if administrator_role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this workspace.",
        )

    if administrator_role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace administrators can add members.",
        )

    member = db.execute(
        select(UserModel).where(func.lower(UserModel.email) == email)
    ).scalar_one_or_none()

    if member is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No user is registered with that email address.",
        )

    existing_role = get_membership_role_for_update(
        db,
        workspace_id,
        member.id,
    )

    if existing_role is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This user is already a member of the workspace.",
        )

    db.execute(
        workspace_memberships.insert().values(
            user_id=member.id,
            workspace_id=workspace_id,
            role=role,
        )
    )
    db.commit()

    return {
        "status": "success",
        "message": "Workspace member added successfully",
        "data": {
            "workspace_id": str(workspace_id),
            "user_id": str(member.id),
            "email": member.email,
            "role": role,
        },
    }


@router.delete(
    "/{workspace_id}/members/{member_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_workspace_member(
    workspace_id: UUID,
    member_user_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Revoke one workspace membership.

    The workspace lock serializes membership changes. The target membership
    row lock coordinates revocation with operations such as payouts that
    lock that same membership while checking authorization.
    """

    lock_workspace(db, workspace_id)

    administrator_role = get_membership_role_for_update(
        db,
        workspace_id,
        current_user.id,
    )

    if administrator_role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this workspace.",
        )

    if administrator_role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace administrators can revoke memberships.",
        )

    target_role = get_membership_role_for_update(
        db,
        workspace_id,
        member_user_id,
    )

    if target_role is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace membership not found.",
        )

    if target_role == "ADMIN":
        other_admin_count = db.execute(
            select(func.count())
            .select_from(workspace_memberships)
            .where(
                workspace_memberships.c.workspace_id == workspace_id,
                workspace_memberships.c.role == "ADMIN",
                workspace_memberships.c.user_id != member_user_id,
            )
        ).scalar_one()

        if other_admin_count == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot remove the last workspace administrator.",
            )

    result = delete_workspace_membership(
        db,
        workspace_id,
        member_user_id,
    )

    if result.rowcount != 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace membership not found.",
        )

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)