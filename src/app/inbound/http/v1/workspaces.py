from datetime import datetime
from decimal import Decimal

from app.core.commands.workspace_budget import (
    validate_budget_points,
    calculate_workspace_budget,
    serialize_budget,
)
from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
)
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
    WorkspaceJoinRequestModel,
    workspace_memberships,
)
from app.outbound.persistence_sqla.uow import UnitOfWork


router = APIRouter(prefix="/workspaces", tags=["Workspaces"])

ALLOWED_ROLES = {"ADMIN", "MANAGER", "MEMBER", "DEVELOPER"}
MANAGEMENT_ROLES = {"ADMIN", "MANAGER"}


class CreateWorkspaceRequest(BaseModel):
    name: str
    initial_budget: Decimal


class AddWorkspaceMemberRequest(BaseModel):
    email: str
    role: str = "MEMBER"


class ReviewJoinRequest(BaseModel):
    approved: bool


def get_membership_role_for_update(
    db: Session,
    workspace_id: UUID,
    user_id: UUID,
):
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
    statement = delete(workspace_memberships).where(
        workspace_memberships.c.workspace_id == workspace_id,
        workspace_memberships.c.user_id == user_id,
    )

    return db.execute(statement)


def lock_workspace(db: Session, workspace_id: UUID):
    statement = (
        select(WorkspaceModel)
        .where(WorkspaceModel.id == workspace_id)
        .with_for_update()
    )

    workspace = db.execute(statement).scalar_one_or_none()

    if workspace is None:
        raise HTTPException(
            status_code=404,
            detail="Workspace not found.",
        )

    return workspace


def require_manager(
    db: Session,
    workspace_id: UUID,
    user_id: UUID,
):
    role = get_membership_role_for_update(
        db, workspace_id, user_id
    )

    if role is None:
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this workspace.",
        )

    if role not in MANAGEMENT_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Only workspace managers or administrators can perform this action.",
        )

    return role


# --------------------------------------------------
# CREATE WORKSPACE
# --------------------------------------------------

@router.post("/", status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: CreateWorkspaceRequest,
    current_user: UserModel = Depends(get_current_user),
):
    name = payload.name.strip()

    if not name:
        raise HTTPException(
            status_code=422,
            detail="Workspace name cannot be empty.",
        )

    if len(name) > 255:
        raise HTTPException(
            status_code=422,
            detail="Workspace name cannot exceed 255 characters.",
        )

    initial_budget = validate_budget_points(
        payload.initial_budget
    )

    with UnitOfWork() as uow:
        workspace = WorkspaceModel(
            name=name,
            initial_budget=initial_budget,
        )

        uow.session.add(workspace)
        uow.session.flush()

        uow.session.execute(
            workspace_memberships.insert().values(
                user_id=current_user.id,
                workspace_id=workspace.id,
                role="ADMIN",
            )
        )

        treasury = LedgerAccountModel(
            workspace_id=workspace.id,
            owner_id=None,
            account_type="TREASURY",
            balance=initial_budget,
        )

        uow.session.add(treasury)
        uow.session.flush()

        budget = calculate_workspace_budget(
            uow.session,
            workspace,
        )

        return {
            "status": "success",
            "message": "Workspace created successfully",
            "data": {
                "workspace_id": str(workspace.id),
                "name": workspace.name,
                "role": "ADMIN",
                "initial_budget": float(initial_budget),
                "budget": serialize_budget(budget),
            },
        }


# --------------------------------------------------
# MY WORKSPACES
# --------------------------------------------------

@router.get("/")
def list_my_workspaces(
    current_user: UserModel = Depends(get_current_user),
):
    with UnitOfWork() as uow:
        statement = (
            select(
                WorkspaceModel.id,
                WorkspaceModel.name,
                WorkspaceModel.initial_budget,
                workspace_memberships.c.role,
            )
            .join(
                workspace_memberships,
                workspace_memberships.c.workspace_id
                == WorkspaceModel.id,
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
                    "initial_budget": (
                        float(row.initial_budget)
                        if row.initial_budget is not None
                        else None
                    ),
                }
                for row in rows
            ],
        }


# --------------------------------------------------
# DISCOVER ALL WORKSPACES
# --------------------------------------------------

@router.get("/discover")
def discover_workspaces(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    workspaces = db.execute(
        select(WorkspaceModel)
        .order_by(WorkspaceModel.created_at.desc())
    ).scalars().all()

    memberships = db.execute(
        select(
            workspace_memberships.c.workspace_id,
            workspace_memberships.c.role,
        ).where(
            workspace_memberships.c.user_id == current_user.id
        )
    ).all()

    membership_map = {
        row.workspace_id: row.role
        for row in memberships
    }

    requests = db.execute(
        select(WorkspaceJoinRequestModel).where(
            WorkspaceJoinRequestModel.user_id == current_user.id
        )
    ).scalars().all()

    request_map = {
        request.workspace_id: request.status
        for request in requests
    }

    result = []

    for workspace in workspaces:
        role = membership_map.get(workspace.id)

        if role is not None:
            membership_status = "MEMBER"
        else:
            membership_status = request_map.get(
                workspace.id,
                "NOT_JOINED",
            )

            if membership_status == "APPROVED":
                membership_status = "NOT_JOINED"

        result.append({
            "workspace_id": str(workspace.id),
            "name": workspace.name,
            "initial_budget": (
                float(workspace.initial_budget)
                if workspace.initial_budget is not None
                else None
            ),
            "created_at": workspace.created_at.isoformat(),
            "membership_status": membership_status,
            "role": role,
        })

    return {
        "status": "success",
        "data": result,
    }


# --------------------------------------------------
# REQUEST TO JOIN WORKSPACE
# --------------------------------------------------

@router.post(
    "/{workspace_id}/join",
    status_code=status.HTTP_201_CREATED,
)
def request_to_join_workspace(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lock_workspace(db, workspace_id)

    existing_role = get_membership_role_for_update(
        db, workspace_id, current_user.id
    )

    if existing_role is not None:
        raise HTTPException(
            status_code=409,
            detail="You are already a member of this workspace.",
        )

    join_request = db.execute(
        select(WorkspaceJoinRequestModel)
        .where(
            WorkspaceJoinRequestModel.workspace_id == workspace_id,
            WorkspaceJoinRequestModel.user_id == current_user.id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if join_request is not None:
        if join_request.status == "PENDING":
            raise HTTPException(
                status_code=409,
                detail="Your join request is already pending.",
            )

        join_request.status = "PENDING"
        join_request.created_at = datetime.utcnow()
        join_request.reviewed_at = None
        join_request.reviewed_by = None

    else:
        join_request = WorkspaceJoinRequestModel(
            workspace_id=workspace_id,
            user_id=current_user.id,
            status="PENDING",
        )

        db.add(join_request)

    db.flush()

    result = {
        "status": "success",
        "message": "Join request submitted successfully",
        "data": {
            "request_id": str(join_request.id),
            "workspace_id": str(workspace_id),
            "status": "PENDING",
        },
    }

    db.commit()

    return result


# --------------------------------------------------
# MANAGER: VIEW JOIN REQUESTS
# --------------------------------------------------

@router.get("/{workspace_id}/join-requests")
def list_join_requests(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lock_workspace(db, workspace_id)

    require_manager(
        db, workspace_id, current_user.id
    )

    rows = db.execute(
        select(WorkspaceJoinRequestModel, UserModel)
        .join(
            UserModel,
            UserModel.id == WorkspaceJoinRequestModel.user_id,
        )
        .where(
            WorkspaceJoinRequestModel.workspace_id == workspace_id
        )
        .order_by(WorkspaceJoinRequestModel.created_at)
    ).all()

    return {
        "status": "success",
        "data": [
            {
                "request_id": str(request.id),
                "user_id": str(user.id),
                "full_name": user.full_name,
                "email": user.email,
                "status": request.status,
                "created_at": request.created_at.isoformat(),
                "reviewed_at": (
                    request.reviewed_at.isoformat()
                    if request.reviewed_at
                    else None
                ),
            }
            for request, user in rows
        ],
    }


# --------------------------------------------------
# MANAGER: APPROVE OR REJECT JOIN REQUEST
# --------------------------------------------------

@router.patch("/{workspace_id}/join-requests/{request_id}")
def review_join_request(
    workspace_id: UUID,
    request_id: UUID,
    payload: ReviewJoinRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lock_workspace(db, workspace_id)

    require_manager(
        db, workspace_id, current_user.id
    )

    join_request = db.execute(
        select(WorkspaceJoinRequestModel)
        .where(
            WorkspaceJoinRequestModel.id == request_id,
            WorkspaceJoinRequestModel.workspace_id == workspace_id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if join_request is None:
        raise HTTPException(
            status_code=404,
            detail="Join request not found.",
        )

    if join_request.status != "PENDING":
        raise HTTPException(
            status_code=409,
            detail="This request has already been reviewed.",
        )

    if payload.approved:
        existing_role = get_membership_role_for_update(
            db,
            workspace_id,
            join_request.user_id,
        )

        if existing_role is None:
            db.execute(
                workspace_memberships.insert().values(
                    workspace_id=workspace_id,
                    user_id=join_request.user_id,
                    role="DEVELOPER",
                )
            )

        join_request.status = "APPROVED"

    else:
        join_request.status = "REJECTED"

    join_request.reviewed_at = datetime.utcnow()
    join_request.reviewed_by = current_user.id

    result = {
        "status": "success",
        "message": f"Join request {join_request.status.lower()}",
        "data": {
            "request_id": str(join_request.id),
            "workspace_id": str(workspace_id),
            "user_id": str(join_request.user_id),
            "status": join_request.status,
        },
    }

    db.commit()

    return result


# --------------------------------------------------
# MANAGER: VIEW WORKSPACE MEMBERS
# --------------------------------------------------

@router.get("/{workspace_id}/members")
def list_workspace_members(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lock_workspace(db, workspace_id)

    require_manager(
        db, workspace_id, current_user.id
    )

    rows = db.execute(
        select(
            UserModel.id,
            UserModel.full_name,
            UserModel.email,
            workspace_memberships.c.role,
        )
        .join(
            workspace_memberships,
            workspace_memberships.c.user_id == UserModel.id,
        )
        .where(
            workspace_memberships.c.workspace_id == workspace_id
        )
        .order_by(UserModel.email)
    ).all()

    return {
        "status": "success",
        "data": [
            {
                "user_id": str(row.id),
                "full_name": row.full_name,
                "email": row.email,
                "role": row.role,
            }
            for row in rows
        ],
    }


# --------------------------------------------------
# ADMIN: DIRECTLY ADD MEMBER
# --------------------------------------------------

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
            status_code=422,
            detail=(
                f"Role must be one of: "
                f"{', '.join(sorted(ALLOWED_ROLES))}."
            ),
        )

    lock_workspace(db, workspace_id)

    administrator_role = get_membership_role_for_update(
        db, workspace_id, current_user.id
    )

    if administrator_role is None:
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this workspace.",
        )

    if administrator_role != "ADMIN":
        raise HTTPException(
            status_code=403,
            detail="Only workspace administrators can add members.",
        )

    member = db.execute(
        select(UserModel).where(
            func.lower(UserModel.email) == email
        )
    ).scalar_one_or_none()

    if member is None:
        raise HTTPException(
            status_code=404,
            detail="No user is registered with that email address.",
        )

    existing_role = get_membership_role_for_update(
        db, workspace_id, member.id
    )

    if existing_role is not None:
        raise HTTPException(
            status_code=409,
            detail="This user is already a member of the workspace.",
        )

    db.execute(
        workspace_memberships.insert().values(
            user_id=member.id,
            workspace_id=workspace_id,
            role=role,
        )
    )

    pending_request = db.execute(
        select(WorkspaceJoinRequestModel)
        .where(
            WorkspaceJoinRequestModel.workspace_id == workspace_id,
            WorkspaceJoinRequestModel.user_id == member.id,
            WorkspaceJoinRequestModel.status == "PENDING",
        )
        .with_for_update()
    ).scalar_one_or_none()

    if pending_request is not None:
        pending_request.status = "APPROVED"
        pending_request.reviewed_at = datetime.utcnow()
        pending_request.reviewed_by = current_user.id

    result = {
        "status": "success",
        "message": "Workspace member added successfully",
        "data": {
            "workspace_id": str(workspace_id),
            "user_id": str(member.id),
            "email": member.email,
            "role": role,
        },
    }

    db.commit()

    return result


# --------------------------------------------------
# ADMIN: REVOKE MEMBERSHIP
# --------------------------------------------------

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
    lock_workspace(db, workspace_id)

    administrator_role = get_membership_role_for_update(
        db, workspace_id, current_user.id
    )

    if administrator_role is None:
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this workspace.",
        )

    if administrator_role != "ADMIN":
        raise HTTPException(
            status_code=403,
            detail="Only workspace administrators can revoke memberships.",
        )

    target_role = get_membership_role_for_update(
        db, workspace_id, member_user_id
    )

    if target_role is None:
        raise HTTPException(
            status_code=404,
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
                status_code=409,
                detail="Cannot remove the last workspace administrator.",
            )

    result = delete_workspace_membership(
        db, workspace_id, member_user_id
    )

    if result.rowcount != 1:
        raise HTTPException(
            status_code=404,
            detail="Workspace membership not found.",
        )

    db.commit()

    return Response(
        status_code=status.HTTP_204_NO_CONTENT
    )

# --------------------------------------------------
# MANAGER: WORKSPACE BUDGET
# --------------------------------------------------

@router.get("/{workspace_id}/budget")
def get_workspace_budget(
    workspace_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    workspace = lock_workspace(db, workspace_id)

    require_manager(
        db,
        workspace_id,
        current_user.id,
    )

    budget = calculate_workspace_budget(
        db,
        workspace,
    )

    return {
        "status": "success",
        "data": serialize_budget(budget),
    }
