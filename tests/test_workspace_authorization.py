from uuid import UUID, uuid4

from fastapi import status
from sqlalchemy import select

from app.inbound.http.v1.auth import create_access_token
from app.outbound.persistence_sqla.models.user import (
    UserModel,
    workspace_memberships,
)


WORKSPACE_ID = UUID("123e4567-e89b-12d3-a456-426614174000")


def create_test_user(db_session, role=None):
    user = UserModel(
        email=f"user-{uuid4()}@example.com",
        hashed_password="not-used-by-this-test",
        full_name="Authorization Test User",
    )
    db_session.add(user)
    db_session.flush()

    if role is not None:
        db_session.execute(
            workspace_memberships.insert().values(
                user_id=user.id,
                workspace_id=WORKSPACE_ID,
                role=role,
            )
        )
        db_session.flush()

    return user


def test_workspace_creator_becomes_admin(client):
    response = client.post(
        "/api/v1/workspaces/",
        json={
            "name": "Authorization Test Workspace",
            "initial_budget": 1000,
        },
    )

    assert response.status_code == status.HTTP_201_CREATED, response.text
    assert response.json()["data"]["role"] == "ADMIN"


def test_admin_can_add_workspace_member(client, db_session):
    member = create_test_user(db_session)

    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/members",
        json={
            "email": member.email,
            "role": "MEMBER",
        },
    )

    assert response.status_code == status.HTTP_201_CREATED, response.text
    assert response.json()["data"]["role"] == "MEMBER"

    stored_role = db_session.execute(
        select(workspace_memberships.c.role).where(
            workspace_memberships.c.user_id == member.id,
            workspace_memberships.c.workspace_id == WORKSPACE_ID,
        )
    ).scalar_one()

    assert stored_role == "MEMBER"


def test_member_cannot_add_another_member(client, db_session):
    ordinary_member = create_test_user(db_session, role="MEMBER")
    target_user = create_test_user(db_session)

    token, _ = create_access_token(ordinary_member.id)

    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/members",
        json={
            "email": target_user.email,
            "role": "MEMBER",
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "Only workspace administrators" in response.json()["detail"]


def test_duplicate_workspace_membership_is_rejected(
    client,
    db_session,
):
    member = create_test_user(db_session)

    payload = {
        "email": member.email,
        "role": "MEMBER",
    }
    url = f"/api/v1/workspaces/{WORKSPACE_ID}/members"

    first_response = client.post(url, json=payload)
    assert first_response.status_code == status.HTTP_201_CREATED

    second_response = client.post(url, json=payload)

    assert second_response.status_code == status.HTTP_409_CONFLICT
    assert "already a member" in second_response.json()["detail"]


def test_invalid_workspace_role_is_rejected(client, db_session):
    target_user = create_test_user(db_session)

    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/members",
        json={
            "email": target_user.email,
            "role": "SUPERADMIN",
        },
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_unauthenticated_user_cannot_create_workspace(
    unauthenticated_client,
):
    response = unauthenticated_client.post(
        "/api/v1/workspaces/",
        json={
            "name": "Unauthorized Workspace",
            "initial_budget": 1000,
        },
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED