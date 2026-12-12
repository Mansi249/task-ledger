from uuid import UUID


WORKSPACE_A = UUID("123e4567-e89b-12d3-a456-426614174000")
WORKSPACE_B = UUID("987e6543-e21b-12d3-a456-426614174999")


def create_task(client, workspace_id, title):
    response = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&reward_points=100&title={title}"
    )

    assert response.status_code == 201, response.text
    return response.json()["data"]["task_id"]


def add_dependency(client, predecessor_id, successor_id):
    response = client.post(
        "/api/v1/tasks/dependencies",
        params={
            "predecessor_id": predecessor_id,
            "successor_id": successor_id,
        },
    )

    assert response.status_code == 201, response.text


def test_workspace_dag_does_not_expose_other_workspace_dependencies(
    client, budgeted_workspaces
):
    # Create two tasks in each workspace.
    a1 = create_task(client, WORKSPACE_A, "A1")
    a2 = create_task(client, WORKSPACE_A, "A2")

    b1 = create_task(client, WORKSPACE_B, "B1")
    b2 = create_task(client, WORKSPACE_B, "B2")

    # Add one dependency within each workspace.
    add_dependency(client, a1, a2)
    add_dependency(client, b1, b2)

    # Request only Workspace A's DAG.
    response = client.get(f"/api/v1/tasks/dag/{WORKSPACE_A}")

    assert response.status_code == 200, response.text

    dag = response.json()

    # Only Workspace A's tasks should be present.
    returned_task_ids = {task["id"] for task in dag["tasks"]}
    assert returned_task_ids == {a1, a2}

    # Only Workspace A's dependency should be present.
    returned_dependencies = {
        (edge["predecessor"], edge["successor"])
        for edge in dag["dependencies"]
    }

    assert returned_dependencies == {(a1, a2)}