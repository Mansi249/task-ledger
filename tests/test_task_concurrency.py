from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def test_concurrent_dependency_insertions_cannot_create_cycle(
    concurrent_client,
):
    client, workspace_id, _ = concurrent_client

    response = client.post(
        f"/api/v1/ledger/workspaces/{workspace_id}/treasury",
        json={"initial_points": 1000},
    )

    assert response.status_code == 201, response.text

    # Create two independent tasks.
    task_a_response = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&reward_points=100&title=Task A"
    )

    task_b_response = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&reward_points=100&title=Task B"
    )

    assert task_a_response.status_code == 201, task_a_response.text
    assert task_b_response.status_code == 201, task_b_response.text

    task_a_id = task_a_response.json()["data"]["task_id"]
    task_b_id = task_b_response.json()["data"]["task_id"]

    barrier = Barrier(2)

    def add_dependency(predecessor_id, successor_id):
        barrier.wait()

        return client.post(
            "/api/v1/tasks/dependencies",
            params={
                "predecessor_id": predecessor_id,
                "successor_id": successor_id,
            },
        )

    # Attempt A -> B and B -> A concurrently.
    with ThreadPoolExecutor(max_workers=2) as executor:
        future_ab = executor.submit(
            add_dependency,
            task_a_id,
            task_b_id,
        )

        future_ba = executor.submit(
            add_dependency,
            task_b_id,
            task_a_id,
        )

        response_ab = future_ab.result()
        response_ba = future_ba.result()

    successful_responses = sum(
        response.status_code < 400
        for response in (response_ab, response_ba)
    )

    assert successful_responses == 1, (
        "Expected exactly one dependency to succeed. "
        f"A -> B: {response_ab.status_code}, {response_ab.text}; "
        f"B -> A: {response_ba.status_code}, {response_ba.text}"
    )


# --------------------------------------------------
# CONCURRENT BUDGET ALLOCATION
# --------------------------------------------------

def test_concurrent_task_creation_cannot_exceed_budget(
    concurrent_client,
):
    client, workspace_id, _ = concurrent_client

    response = client.post(
        f"/api/v1/ledger/workspaces/{workspace_id}/treasury",
        json={"initial_points": 1000},
    )

    assert response.status_code == 201, response.text

    barrier = Barrier(2)

    def create_task(title):
        barrier.wait()

        return client.post(
            "/api/v1/tasks/",
            params={
                "workspace_id": workspace_id,
                "title": title,
                "reward_points": 700,
            },
        )

    # Both requests attempt to reserve 700 points
    # from the same 1000-point workspace.
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(create_task, "Task A")
        second = executor.submit(create_task, "Task B")

        responses = [
            first.result(),
            second.result(),
        ]

    # Exactly one task must succeed.
    assert sorted(
        response.status_code for response in responses
    ) == [201, 409]

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/budget"
    )

    assert response.status_code == 200, response.text

    budget = response.json()["data"]

    assert budget["initial_budget"] == 1000
    assert budget["available_points"] == 300
    assert budget["reserved_points"] == 700
    assert budget["awarded_points"] == 0
    assert budget["treasury_balance"] == 1000

    # Verify budget conservation.
    assert (
        budget["available_points"]
        + budget["reserved_points"]
        + budget["awarded_points"]
        == budget["initial_budget"]
    )

    # Verify that the rejected request created no task.
    response = client.get(
        f"/api/v1/tasks/dag/{workspace_id}"
    )

    assert response.status_code == 200, response.text
    assert len(response.json()["tasks"]) == 1