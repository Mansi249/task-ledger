from uuid import uuid4

from fastapi import status

from app.outbound.persistence_sqla.models.user import WorkspaceModel


def test_reject_task_self_dependency(client, budgeted_workspaces):
    workspace_id = "123e4567-e89b-12d3-a456-426614174000"

    task_res = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&reward_points=100&title=Standalone Task"
    )

    assert task_res.status_code == status.HTTP_201_CREATED

    task_id = task_res.json()["data"]["task_id"]

    dep_res = client.post(
        f"/api/v1/tasks/dependencies"
        f"?predecessor_id={task_id}&successor_id={task_id}"
    )

    assert dep_res.status_code == status.HTTP_400_BAD_REQUEST
    assert "cannot depend on itself" in dep_res.json()["detail"]


def test_reject_dependency_cycle(client, budgeted_workspaces):
    workspace_id = "123e4567-e89b-12d3-a456-426614174000"

    task_a_res = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&reward_points=100&title=Task A"
    )
    assert task_a_res.status_code == status.HTTP_201_CREATED
    task_a_id = task_a_res.json()["data"]["task_id"]

    task_b_res = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&reward_points=100&title=Task B"
    )
    assert task_b_res.status_code == status.HTTP_201_CREATED
    task_b_id = task_b_res.json()["data"]["task_id"]

    link_1 = client.post(
        f"/api/v1/tasks/dependencies"
        f"?predecessor_id={task_a_id}&successor_id={task_b_id}"
    )
    assert link_1.status_code == status.HTTP_201_CREATED

    link_2 = client.post(
        f"/api/v1/tasks/dependencies"
        f"?predecessor_id={task_b_id}&successor_id={task_a_id}"
    )

    assert link_2.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert "Cycle detected" in link_2.json()["detail"]


def test_prevent_cross_workspace_dependency(client, budgeted_workspaces):
    workspace_1 = "123e4567-e89b-12d3-a456-426614174000"
    workspace_2 = "987e6543-e21b-12d3-a456-426614174999"

    task_1_res = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_1}&reward_points=100&title=Task WS1"
    )
    task_2_res = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_2}&reward_points=100&title=Task WS2"
    )

    assert task_1_res.status_code == status.HTTP_201_CREATED
    assert task_2_res.status_code == status.HTTP_201_CREATED

    task_1_id = task_1_res.json()["data"]["task_id"]
    task_2_id = task_2_res.json()["data"]["task_id"]

    response = client.post(
        f"/api/v1/tasks/dependencies"
        f"?predecessor_id={task_1_id}&successor_id={task_2_id}"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert (
        "Cross-workspace task dependencies are not allowed"
        in response.json()["detail"]
    )


def test_unauthenticated_user_cannot_create_task(unauthenticated_client):
    workspace_id = "123e4567-e89b-12d3-a456-426614174000"

    response = unauthenticated_client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&reward_points=100&title=Unauthorized Task"
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_user_cannot_create_task_in_workspace_without_membership(
    client,
    db_session,
):
    # This workspace exists, but the test user has no membership in it.
    private_workspace_id = uuid4()

    db_session.add(
        WorkspaceModel(
            id=private_workspace_id,
            name="Workspace Without Membership",
        )
    )
    db_session.flush()

    response = client.post(
        f"/api/v1/tasks/?workspace_id={private_workspace_id}&reward_points=100&title=Forbidden Task"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "not a member" in response.json()["detail"]