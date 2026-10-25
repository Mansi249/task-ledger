from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def test_concurrent_dependency_insertions_cannot_create_cycle(
    concurrent_client,
):
    client, workspace_id, _ = concurrent_client

    # Create two independent tasks.
    task_a_response = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&title=Task A"
    )
    task_b_response = client.post(
        f"/api/v1/tasks/?workspace_id={workspace_id}&title=Task B"
    )

    assert task_a_response.status_code == 201, task_a_response.text
    assert task_b_response.status_code == 201, task_b_response.text

    # Your API returns IDs under data.task_id.
    task_a_id = task_a_response.json()["data"]["task_id"]
    task_b_id = task_b_response.json()["data"]["task_id"]

    # Make both dependency requests start together.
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