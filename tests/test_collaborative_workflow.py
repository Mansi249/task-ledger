from uuid import uuid4

import pytest


BASE = "/api/v1"


def assert_success(response):
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]


def register_developer(client):
    email = f"developer-{uuid4().hex}@example.com"
    password = "TestPassword123!"

    response = client.post(
        f"{BASE}/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Test Developer",
        },
    )

    user = assert_success(response)

    response = client.post(
        f"{BASE}/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    login = assert_success(response)

    return {
        "user_id": user["user_id"],
        "email": email,
        "headers": {
            "Authorization": f"Bearer {login['access_token']}"
        },
    }


def create_workspace(client):
    response = client.post(
        f"{BASE}/workspaces/",
        json={
            "name": f"Collaborative Workspace {uuid4().hex}",
            "initial_budget": 1000
        },
    )

    return assert_success(response)["workspace_id"]


def request_join(client, workspace_id, developer):
    response = client.post(
        f"{BASE}/workspaces/{workspace_id}/join",
        headers=developer["headers"],
    )

    data = assert_success(response)

    assert data["status"] == "PENDING"

    return data["request_id"]


def approve_join(client, workspace_id, request_id):
    response = client.patch(
        f"{BASE}/workspaces/{workspace_id}/join-requests/{request_id}",
        json={"approved": True},
    )

    data = assert_success(response)

    assert data["status"] == "APPROVED"


def create_task(client, workspace_id, title, reward_points=100):
    response = client.post(
        f"{BASE}/tasks/",
        params={
            "workspace_id": workspace_id,
            "title": title,
            "description": f"Complete {title}",
            "reward_points": reward_points,
        },
    )

    assert response.status_code in (200, 201), response.text

    response = client.get(
        f"{BASE}/tasks/dag/{workspace_id}"
    )

    assert response.status_code == 200, response.text

    return next(
        task["id"]
        for task in response.json()["tasks"]
        if task["title"] == title
    )


def add_dependency(client, predecessor_id, successor_id):
    response = client.post(
        f"{BASE}/tasks/dependencies",
        params={
            "predecessor_id": predecessor_id,
            "successor_id": successor_id,
        },
    )

    assert response.status_code in (200, 201), response.text


def submit_task(client, task_id, developer):
    return client.post(
        f"{BASE}/tasks/{task_id}/submissions",
        headers=developer["headers"],
        json={
            "submission_url": (
                f"https://github.com/example/{uuid4().hex}"
            ),
            "notes": "Completed implementation and testing.",
        },
    )


def review_submission(
    client,
    task_id,
    submission_id,
    approved=True,
):
    response = client.patch(
        f"{BASE}/tasks/{task_id}/submissions/"
        f"{submission_id}/review",
        json={
            "approved": approved,
            "feedback": (
                "Good implementation"
                if approved
                else "Needs improvement"
            ),
        },
    )

    data = assert_success(response)

    expected = "APPROVED" if approved else "REJECTED"

    assert data["status"] == expected

    return data


def initialize_treasury(client, workspace_id):
    response = client.get(
        f"{BASE}/ledger/workspaces/{workspace_id}/accounts"
    )

    accounts = assert_success(response)

    treasury = next(
        account for account in accounts
        if account["account_type"] == "TREASURY"
    )

    assert treasury["balance"] == 1000


def award_reward(
    client,
    task_id,
    submission_id,
    key=None,
    headers=None,
):
    request_headers = {
        "X-Idempotency-Key": key or str(uuid4()),
    }

    if headers:
        request_headers.update(headers)

    return client.post(
        f"{BASE}/ledger/tasks/{task_id}/reward",
        headers=request_headers,
        json={
            "submission_id": submission_id,
        },
    )


def get_personal_history(client, task_id, developer):
    response = client.get(
        f"{BASE}/tasks/{task_id}/submissions/me",
        headers=developer["headers"],
    )

    return assert_success(response)


def get_personal_task(
    client,
    workspace_id,
    task_id,
    developer,
):
    response = client.get(
        f"{BASE}/tasks/workspace/{workspace_id}",
        headers=developer["headers"],
    )

    tasks = assert_success(response)

    return next(
        task
        for task in tasks
        if task["task_id"] == task_id
    )


@pytest.fixture
def collaborative_workspace(client):
    workspace_id = create_workspace(client)

    developer_one = register_developer(client)
    developer_two = register_developer(client)

    request_one = request_join(
        client,
        workspace_id,
        developer_one,
    )

    request_two = request_join(
        client,
        workspace_id,
        developer_two,
    )

    approve_join(client, workspace_id, request_one)
    approve_join(client, workspace_id, request_two)

    return workspace_id, developer_one, developer_two


# --------------------------------------------------
# 1. WORKSPACE DISCOVERY
# --------------------------------------------------

def test_developer_can_discover_workspace(client):
    workspace_id = create_workspace(client)
    developer = register_developer(client)

    response = client.get(
        f"{BASE}/workspaces/discover",
        headers=developer["headers"],
    )

    workspaces = assert_success(response)

    workspace = next(
        item
        for item in workspaces
        if item["workspace_id"] == workspace_id
    )

    assert workspace["membership_status"] == "NOT_JOINED"
    assert workspace["role"] is None


# --------------------------------------------------
# 2. JOIN REQUEST AND APPROVAL
# --------------------------------------------------

def test_workspace_join_request_and_approval(client):
    workspace_id = create_workspace(client)
    developer = register_developer(client)

    request_id = request_join(
        client,
        workspace_id,
        developer,
    )

    response = client.get(
        f"{BASE}/workspaces/{workspace_id}/join-requests"
    )

    requests = assert_success(response)

    assert any(
        item["request_id"] == request_id
        and item["status"] == "PENDING"
        for item in requests
    )

    approve_join(client, workspace_id, request_id)

    response = client.get(
        f"{BASE}/workspaces/",
        headers=developer["headers"],
    )

    workspaces = assert_success(response)

    assert any(
        item["workspace_id"] == workspace_id
        and item["role"] == "DEVELOPER"
        for item in workspaces
    )


# --------------------------------------------------
# 3. DUPLICATE JOIN REQUEST PREVENTION
# --------------------------------------------------

def test_duplicate_join_request_rejected(client):
    workspace_id = create_workspace(client)
    developer = register_developer(client)

    request_join(client, workspace_id, developer)

    response = client.post(
        f"{BASE}/workspaces/{workspace_id}/join",
        headers=developer["headers"],
    )

    assert response.status_code == 409


# --------------------------------------------------
# 4. NON-MEMBER CANNOT ACCESS TASKS
# --------------------------------------------------

def test_non_member_cannot_access_workspace_tasks(client):
    workspace_id = create_workspace(client)
    developer = register_developer(client)

    response = client.get(
        f"{BASE}/tasks/workspace/{workspace_id}",
        headers=developer["headers"],
    )

    assert response.status_code == 403


# --------------------------------------------------
# 5. MULTIPLE DEVELOPERS CAN SUBMIT SAME TASK
# --------------------------------------------------

def test_multiple_developers_can_submit_same_task(
    client,
    collaborative_workspace,
):
    workspace_id, developer_one, developer_two = (
        collaborative_workspace
    )

    task_id = create_task(
        client,
        workspace_id,
        "Implement Authentication",
    )

    submission_one = assert_success(
        submit_task(client, task_id, developer_one)
    )

    submission_two = assert_success(
        submit_task(client, task_id, developer_two)
    )

    assert submission_one["status"] == "PENDING"
    assert submission_two["status"] == "PENDING"

    assert submission_one["attempt_number"] == 1
    assert submission_two["attempt_number"] == 1

    assert (
        submission_one["submission_id"]
        != submission_two["submission_id"]
    )

    response = client.get(
        f"{BASE}/tasks/{task_id}/submissions"
    )

    submissions = assert_success(response)

    assert len(submissions) == 2


# --------------------------------------------------
# 6. DUPLICATE PENDING SUBMISSION PREVENTION
# --------------------------------------------------

def test_duplicate_pending_submission_rejected(
    client,
    collaborative_workspace,
):
    workspace_id, developer, _ = collaborative_workspace

    task_id = create_task(
        client,
        workspace_id,
        "Build API",
    )

    assert_success(
        submit_task(client, task_id, developer)
    )

    response = submit_task(
        client,
        task_id,
        developer,
    )

    assert response.status_code == 409

    history = get_personal_history(
        client,
        task_id,
        developer,
    )

    assert len(history) == 1


# --------------------------------------------------
# 7. INDIVIDUAL DAG ELIGIBILITY
# --------------------------------------------------

def test_dag_eligibility_is_individual(
    client,
    collaborative_workspace,
):
    workspace_id, developer_one, developer_two = (
        collaborative_workspace
    )

    task_a = create_task(
        client,
        workspace_id,
        "Design Database",
    )

    task_b = create_task(
        client,
        workspace_id,
        "Implement Database API",
    )

    add_dependency(client, task_a, task_b)

    response = submit_task(
        client,
        task_b,
        developer_one,
    )

    assert response.status_code == 409

    response = submit_task(
        client,
        task_b,
        developer_two,
    )

    assert response.status_code == 409

    submission = assert_success(
        submit_task(client, task_a, developer_one)
    )

    review_submission(
        client,
        task_a,
        submission["submission_id"],
    )

    assert_success(
        submit_task(client, task_b, developer_one)
    )

    response = submit_task(
        client,
        task_b,
        developer_two,
    )

    assert response.status_code == 409

    submission_two = assert_success(
        submit_task(client, task_a, developer_two)
    )

    review_submission(
        client,
        task_a,
        submission_two["submission_id"],
    )

    assert_success(
        submit_task(client, task_b, developer_two)
    )


# --------------------------------------------------
# 8. COMPLETE SUBMISSION ATTEMPT HISTORY
# --------------------------------------------------

def test_rejected_submission_can_be_resubmitted(
    client,
    collaborative_workspace,
):
    workspace_id, developer, _ = collaborative_workspace

    task_id = create_task(
        client,
        workspace_id,
        "Build Dashboard",
    )

    first = assert_success(
        submit_task(client, task_id, developer)
    )

    assert first["attempt_number"] == 1

    first_review = review_submission(
        client,
        task_id,
        first["submission_id"],
        approved=False,
    )

    second = assert_success(
        submit_task(client, task_id, developer)
    )

    assert second["attempt_number"] == 2
    assert second["status"] == "PENDING"

    assert (
        second["submission_id"]
        != first["submission_id"]
    )

    assert (
        second["submission_url"]
        != first["submission_url"]
    )

    # A pending attempt cannot be submitted again.

    response = submit_task(client, task_id, developer)

    assert response.status_code == 409

    second_review = review_submission(
        client,
        task_id,
        second["submission_id"],
        approved=False,
    )

    third = assert_success(
        submit_task(client, task_id, developer)
    )

    assert third["attempt_number"] == 3

    third_review = review_submission(
        client,
        task_id,
        third["submission_id"],
        approved=True,
    )

    # All three attempts have independent IDs.

    assert len({
        first["submission_id"],
        second["submission_id"],
        third["submission_id"],
    }) == 3

    # Developer sees complete history, latest first.

    history = get_personal_history(
        client,
        task_id,
        developer,
    )

    assert len(history) == 3

    assert [
        item["attempt_number"]
        for item in history
    ] == [3, 2, 1]

    assert [
        item["status"]
        for item in history
    ] == ["APPROVED", "REJECTED", "REJECTED"]

    # Every original timestamp, URL, note and review
    # must remain unchanged.

    assert history[0] == third_review
    assert history[1] == second_review
    assert history[2] == first_review

    assert history[2]["submitted_at"] == first["submitted_at"]
    assert history[2]["submission_url"] == first["submission_url"]
    assert history[2]["notes"] == first["notes"]
    assert history[2]["review_feedback"] == "Needs improvement"
    assert history[2]["reviewed_at"] is not None
    assert history[2]["reviewed_by"] is not None

    # Manager also sees all three attempts.

    response = client.get(
        f"{BASE}/tasks/{task_id}/submissions"
    )

    manager_history = assert_success(response)

    assert len(manager_history) == 3

    assert {
        item["submission_id"]
        for item in manager_history
    } == {
        first["submission_id"],
        second["submission_id"],
        third["submission_id"],
    }

    manager_by_id = {
        item["submission_id"]: item
        for item in manager_history
    }

    for expected in history:
        actual = manager_by_id[expected["submission_id"]]

        for key, value in expected.items():
            assert actual[key] == value

    # Workspace task displays latest personal status
    # without losing previous attempts.

    task = get_personal_task(
        client,
        workspace_id,
        task_id,
        developer,
    )

    assert task["personal_status"] == "APPROVED"
    assert task["submission_count"] == 3
    assert task["submission_history"] == history
    assert task["my_submission"] == third_review
    assert task["can_submit"] is False

    # No further submission after approval.

    response = submit_task(client, task_id, developer)

    assert response.status_code == 409

    # Historical reviews cannot be modified.

    response = client.patch(
        f"{BASE}/tasks/{task_id}/submissions/"
        f"{first['submission_id']}/review",
        json={
            "approved": True,
            "feedback": "Changed historical review",
        },
    )

    assert response.status_code == 409

    assert get_personal_history(
        client,
        task_id,
        developer,
    ) == history


# --------------------------------------------------
# 9. MULTIPLE APPROVALS BUT ONLY ONE REWARD
# --------------------------------------------------

def test_multiple_approvals_single_winner(
    client,
    collaborative_workspace,
):
    workspace_id, developer_one, developer_two = (
        collaborative_workspace
    )

    initialize_treasury(client, workspace_id)

    task_id = create_task(
        client,
        workspace_id,
        "Implement Payment Service",
        reward_points=250,
    )

    submission_one = assert_success(
        submit_task(client, task_id, developer_one)
    )

    submission_two = assert_success(
        submit_task(client, task_id, developer_two)
    )

    review_submission(
        client,
        task_id,
        submission_one["submission_id"],
    )

    review_submission(
        client,
        task_id,
        submission_two["submission_id"],
    )

    reward = assert_success(
        award_reward(
            client,
            task_id,
            submission_two["submission_id"],
        )
    )

    assert reward["developer_id"] == developer_two["user_id"]
    assert reward["amount"] == 250

    response = award_reward(
        client,
        task_id,
        submission_one["submission_id"],
    )

    assert response.status_code == 409

    response = client.get(
        f"{BASE}/tasks/{task_id}/submissions"
    )

    submissions = assert_success(response)

    assert len(submissions) == 2

    assert all(
        item["status"] == "APPROVED"
        for item in submissions
    )


# --------------------------------------------------
# 10. PERSONAL BALANCE AND REWARD HISTORY
# --------------------------------------------------

def test_personal_balance_and_reward_history(
    client,
    collaborative_workspace,
):
    workspace_id, developer_one, developer_two = (
        collaborative_workspace
    )

    initialize_treasury(client, workspace_id)

    task_id = create_task(
        client,
        workspace_id,
        "Implement Search",
        reward_points=300,
    )

    submission = assert_success(
        submit_task(client, task_id, developer_one)
    )

    review_submission(
        client,
        task_id,
        submission["submission_id"],
    )

    reward = assert_success(
        award_reward(
            client,
            task_id,
            submission["submission_id"],
        )
    )

    # Developer can access their own balance.

    response = client.get(
        f"{BASE}/ledger/me/balance",
        headers=developer_one["headers"],
    )

    balance = assert_success(response)

    assert balance["total_points"] == 300

    developer_account = next(
        account
        for account in balance["accounts"]
        if account["workspace_id"] == workspace_id
    )

    assert developer_account["balance"] == 300
    assert developer_account["owner_id"] == developer_one["user_id"]

    account_id = developer_account["account_id"]

    # Developer can access their own account directly.

    response = client.get(
        f"{BASE}/ledger/accounts/{account_id}/balance",
        headers=developer_one["headers"],
    )

    assert response.status_code == 200
    assert response.json()["balance"] == 300

    # Other developer has no earned points.

    response = client.get(
        f"{BASE}/ledger/me/balance",
        headers=developer_two["headers"],
    )

    assert assert_success(response)["total_points"] == 0

    # Personal reward history remains available.

    response = client.get(
        f"{BASE}/ledger/me/rewards",
        headers=developer_one["headers"],
    )

    rewards = assert_success(response)

    assert len(rewards) == 1
    assert rewards[0]["task_id"] == task_id
    assert rewards[0]["points"] == 300

    response = client.get(
        f"{BASE}/ledger/me/rewards",
        headers=developer_two["headers"],
    )

    assert assert_success(response) == []

    # Manager can see only the workspace treasury.

    response = client.get(
        f"{BASE}/ledger/workspaces/{workspace_id}/accounts"
    )

    accounts = assert_success(response)

    assert len(accounts) == 1
    assert accounts[0]["account_type"] == "TREASURY"
    assert accounts[0]["balance"] == 700
    assert accounts[0]["owner_id"] is None

    # Manager cannot directly retrieve developer balance.

    response = client.get(
        f"{BASE}/ledger/accounts/{account_id}/balance"
    )

    assert response.status_code == 404

    # Another developer cannot retrieve the balance.

    response = client.get(
        f"{BASE}/ledger/accounts/{account_id}/balance",
        headers=developer_two["headers"],
    )

    assert response.status_code == 404

    # Manager can see the transaction they issued.

    response = client.get(
        f"{BASE}/ledger/workspaces/{workspace_id}/rewards"
    )

    transactions = assert_success(response)

    assert len(transactions) == 1
    assert transactions[0]["reward_id"] == reward["reward_id"]
    assert transactions[0]["developer_id"] == developer_one["user_id"]
    assert transactions[0]["points"] == 300
    assert transactions[0]["transaction_id"] == reward["transaction_id"]


def test_manager_transaction_history_is_private(
    client,
    collaborative_workspace,
):
    workspace_id, developer_one, developer_two = (
        collaborative_workspace
    )

    second_manager = register_developer(client)

    response = client.post(
        f"{BASE}/workspaces/{workspace_id}/members",
        json={
            "email": second_manager["email"],
            "role": "MANAGER",
        },
    )

    assert response.status_code in (200, 201), response.text

    first_task = create_task(
        client,
        workspace_id,
        "First Manager Task",
        reward_points=200,
    )

    second_task = create_task(
        client,
        workspace_id,
        "Second Manager Task",
        reward_points=300,
    )

    first_submission = assert_success(
        submit_task(client, first_task, developer_one)
    )

    second_submission = assert_success(
        submit_task(client, second_task, developer_two)
    )

    review_submission(
        client,
        first_task,
        first_submission["submission_id"],
    )

    review_submission(
        client,
        second_task,
        second_submission["submission_id"],
    )

    first_reward = assert_success(
        award_reward(
            client,
            first_task,
            first_submission["submission_id"],
        )
    )

    second_reward = assert_success(
        award_reward(
            client,
            second_task,
            second_submission["submission_id"],
            headers=second_manager["headers"],
        )
    )

    # First manager sees only their own transaction.

    first_history = assert_success(
        client.get(
            f"{BASE}/ledger/workspaces/{workspace_id}/rewards"
        )
    )

    assert len(first_history) == 1
    assert first_history[0]["reward_id"] == first_reward["reward_id"]
    assert first_history[0]["points"] == 200

    # Second manager sees only their own transaction.

    second_history = assert_success(
        client.get(
            f"{BASE}/ledger/workspaces/{workspace_id}/rewards",
            headers=second_manager["headers"],
        )
    )

    assert len(second_history) == 1
    assert second_history[0]["reward_id"] == second_reward["reward_id"]
    assert second_history[0]["points"] == 300

    # Workspace treasury still reflects both transactions.

    budget = assert_success(
        client.get(
            f"{BASE}/workspaces/{workspace_id}/budget"
        )
    )

    assert budget["treasury_balance"] == 500
    assert budget["awarded_points"] == 500


# --------------------------------------------------
# 11. UNAPPROVED SUBMISSION CANNOT RECEIVE REWARD
# --------------------------------------------------

def test_pending_submission_cannot_receive_reward(
    client,
    collaborative_workspace,
):
    workspace_id, developer, _ = collaborative_workspace

    initialize_treasury(client, workspace_id)

    task_id = create_task(
        client,
        workspace_id,
        "Implement Notifications",
    )

    submission = assert_success(
        submit_task(client, task_id, developer)
    )

    response = award_reward(
        client,
        task_id,
        submission["submission_id"],
    )

    assert response.status_code == 409


# --------------------------------------------------
# 12. REWARD IDEMPOTENCY
# --------------------------------------------------

def test_reward_idempotency(
    client,
    collaborative_workspace,
):
    workspace_id, developer, _ = collaborative_workspace

    initialize_treasury(client, workspace_id)

    task_id = create_task(
        client,
        workspace_id,
        "Implement Logging",
        reward_points=200,
    )

    submission = assert_success(
        submit_task(client, task_id, developer)
    )

    review_submission(
        client,
        task_id,
        submission["submission_id"],
    )

    key = str(uuid4())

    first = assert_success(
        award_reward(
            client,
            task_id,
            submission["submission_id"],
            key=key,
        )
    )

    second = assert_success(
        award_reward(
            client,
            task_id,
            submission["submission_id"],
            key=key,
        )
    )

    assert first["reward_id"] == second["reward_id"]

    assert (
        first["transaction_id"]
        == second["transaction_id"]
    )

    response = award_reward(
        client,
        task_id,
        str(uuid4()),
        key=key,
    )

    assert response.status_code == 409

    response = client.get(
        f"{BASE}/ledger/me/balance",
        headers=developer["headers"],
    )

    assert assert_success(response)["total_points"] == 200


# --------------------------------------------------
# 13. INSUFFICIENT TREASURY BALANCE
# --------------------------------------------------

def test_insufficient_treasury_balance(
    client,
    collaborative_workspace,
):
    workspace_id, developer, _ = collaborative_workspace

    create_task(
        client,
        workspace_id,
        "First Allocation",
        reward_points=800,
    )

    response = client.post(
        f"{BASE}/tasks/",
        params={
            "workspace_id": workspace_id,
            "title": "Excessive Allocation",
            "reward_points": 300,
        },
    )

    assert response.status_code == 409

    budget = assert_success(
        client.get(
            f"{BASE}/workspaces/{workspace_id}/budget"
        )
    )

    assert budget["initial_budget"] == 1000
    assert budget["available_points"] == 200
    assert budget["reserved_points"] == 800
    assert budget["awarded_points"] == 0
    assert budget["treasury_balance"] == 1000


def test_developer_cannot_perform_manager_operations(
    client,
    collaborative_workspace,
):
    workspace_id, developer, _ = collaborative_workspace

    initialize_treasury(client, workspace_id)

    task_id = create_task(
        client,
        workspace_id,
        "Implement Authorization",
    )

    submission = assert_success(
        submit_task(client, task_id, developer)
    )

    response = client.post(
        f"{BASE}/tasks/",
        headers=developer["headers"],
        params={
            "workspace_id": workspace_id,
            "title": "Unauthorized Task",
            "reward_points": 100,
        },
    )

    assert response.status_code == 403

    response = client.get(
        f"{BASE}/tasks/{task_id}/submissions",
        headers=developer["headers"],
    )

    assert response.status_code == 403

    response = client.patch(
        f"{BASE}/tasks/{task_id}/submissions/"
        f"{submission['submission_id']}/review",
        headers=developer["headers"],
        json={"approved": True},
    )

    assert response.status_code == 403

    response = client.get(
        f"{BASE}/ledger/workspaces/{workspace_id}/accounts",
        headers=developer["headers"],
    )

    assert response.status_code == 403

    response = client.get(
        f"{BASE}/ledger/workspaces/{workspace_id}/rewards",
        headers=developer["headers"],
    )

    assert response.status_code == 403

    response = award_reward(
        client,
        task_id,
        submission["submission_id"],
        headers=developer["headers"],
    )

    assert response.status_code == 403


# --------------------------------------------------
# 15. PERSONAL SUBMISSION HISTORY PRIVACY
# --------------------------------------------------

def test_submission_history_is_private(
    client,
    collaborative_workspace,
):
    workspace_id, developer_one, developer_two = (
        collaborative_workspace
    )

    task_id = create_task(
        client,
        workspace_id,
        "Implement User Profile",
    )

    first = assert_success(
        submit_task(client, task_id, developer_one)
    )

    review_submission(
        client,
        task_id,
        first["submission_id"],
        approved=False,
    )

    second = assert_success(
        submit_task(client, task_id, developer_one)
    )

    other = assert_success(
        submit_task(client, task_id, developer_two)
    )

    history_one = get_personal_history(
        client,
        task_id,
        developer_one,
    )

    history_two = get_personal_history(
        client,
        task_id,
        developer_two,
    )

    assert len(history_one) == 2
    assert len(history_two) == 1

    assert {
        item["submission_id"]
        for item in history_one
    } == {
        first["submission_id"],
        second["submission_id"],
    }

    assert (
        history_two[0]["submission_id"]
        == other["submission_id"]
    )

    assert all(
        item["developer_id"] == developer_one["user_id"]
        for item in history_one
    )

    assert all(
        item["developer_id"] == developer_two["user_id"]
        for item in history_two
    )

    task_one = get_personal_task(
        client,
        workspace_id,
        task_id,
        developer_one,
    )

    task_two = get_personal_task(
        client,
        workspace_id,
        task_id,
        developer_two,
    )

    assert task_one["submission_count"] == 2
    assert task_two["submission_count"] == 1

    assert task_one["submission_history"] == history_one
    assert task_two["submission_history"] == history_two

    # Manager sees all attempts from both developers.

    response = client.get(
        f"{BASE}/tasks/{task_id}/submissions"
    )

    assert len(assert_success(response)) == 3

    # An outsider cannot access submission history.

    outsider = register_developer(client)

    response = client.get(
        f"{BASE}/tasks/{task_id}/submissions/me",
        headers=outsider["headers"],
    )

    assert response.status_code == 403


# --------------------------------------------------
# 16. DAG AND REWARDS AFTER RESUBMISSION
# --------------------------------------------------

def test_dag_and_rewards_after_resubmission(
    client,
    collaborative_workspace,
):
    workspace_id, developer_one, developer_two = (
        collaborative_workspace
    )

    initialize_treasury(client, workspace_id)

    task_a = create_task(
        client,
        workspace_id,
        "Build Data Model",
        reward_points=200,
    )

    task_b = create_task(
        client,
        workspace_id,
        "Build Data Service",
    )

    add_dependency(client, task_a, task_b)

    first = assert_success(
        submit_task(client, task_a, developer_one)
    )

    review_submission(
        client,
        task_a,
        first["submission_id"],
        approved=False,
    )

    task = get_personal_task(
        client,
        workspace_id,
        task_a,
        developer_one,
    )

    assert task["personal_status"] == "REJECTED"
    assert task["can_submit"] is True

    # Rejected prerequisite does not unlock next task.

    response = submit_task(
        client,
        task_b,
        developer_one,
    )

    assert response.status_code == 409

    second = assert_success(
        submit_task(client, task_a, developer_one)
    )

    assert second["attempt_number"] == 2

    # Pending resubmission does not unlock next task.

    response = submit_task(
        client,
        task_b,
        developer_one,
    )

    assert response.status_code == 409

    review_submission(
        client,
        task_a,
        second["submission_id"],
        approved=True,
    )

    # Approval unlocks the next task without a reward.

    task = get_personal_task(
        client,
        workspace_id,
        task_b,
        developer_one,
    )

    assert task["personal_status"] == "AVAILABLE"
    assert task["can_submit"] is True
    assert task["missing_prerequisites"] == []

    assert_success(
        submit_task(client, task_b, developer_one)
    )

    # Other developer remains locked.

    task = get_personal_task(
        client,
        workspace_id,
        task_b,
        developer_two,
    )

    assert task["personal_status"] == "LOCKED"
    assert task["can_submit"] is False

    response = submit_task(
        client,
        task_b,
        developer_two,
    )

    assert response.status_code == 409

    # Historical rejected attempt cannot receive reward.

    response = award_reward(
        client,
        task_a,
        first["submission_id"],
    )

    assert response.status_code == 409

    # Approved second attempt can receive reward.

    reward = assert_success(
        award_reward(
            client,
            task_a,
            second["submission_id"],
        )
    )

    assert reward["submission_id"] == second["submission_id"]
    assert reward["developer_id"] == developer_one["user_id"]
    assert reward["amount"] == 200

    response = client.get(
        f"{BASE}/ledger/me/balance",
        headers=developer_one["headers"],
    )

    assert assert_success(response)["total_points"] == 200

    # Rewarding the task must not change its history.

    history = get_personal_history(
        client,
        task_a,
        developer_one,
    )

    assert len(history) == 2
    assert history[0]["status"] == "APPROVED"
    assert history[1]["status"] == "REJECTED"

    assert history[0]["submission_id"] == second["submission_id"]
    assert history[1]["submission_id"] == first["submission_id"]

def get_budget(client, workspace_id):
    return assert_success(
        client.get(
            f"{BASE}/workspaces/{workspace_id}/budget"
        )
    )


def test_workspace_budget_initialized_automatically(client):
    workspace_id = create_workspace(client)

    assert get_budget(client, workspace_id) == {
        "initial_budget": 1000,
        "available_points": 1000,
        "reserved_points": 0,
        "awarded_points": 0,
        "treasury_balance": 1000,
    }

    initialize_treasury(client, workspace_id)


def test_workspace_budget_cannot_be_increased(client):
    workspace_id = create_workspace(client)

    response = client.post(
        f"{BASE}/ledger/workspaces/{workspace_id}/treasury",
        json={"initial_points": 2000},
    )

    assert response.status_code == 409

    assert get_budget(
        client, workspace_id
    )["initial_budget"] == 1000


@pytest.mark.parametrize("points", [0, -100, 1.123])
def test_invalid_task_reward_rejected(client, points):
    workspace_id = create_workspace(client)

    response = client.post(
        f"{BASE}/tasks/",
        params={
            "workspace_id": workspace_id,
            "title": "Invalid Reward",
            "reward_points": points,
        },
    )

    assert response.status_code == 422

    assert get_budget(
        client, workspace_id
    )["available_points"] == 1000


def test_budget_conservation_after_reward(
    client,
    collaborative_workspace,
):
    workspace_id, developer, _ = collaborative_workspace

    task_a = create_task(
        client,
        workspace_id,
        "Task A",
        reward_points=300,
    )

    create_task(
        client,
        workspace_id,
        "Task B",
        reward_points=500,
    )

    before = get_budget(client, workspace_id)

    assert before == {
        "initial_budget": 1000,
        "available_points": 200,
        "reserved_points": 800,
        "awarded_points": 0,
        "treasury_balance": 1000,
    }

    rejected = assert_success(
        submit_task(client, task_a, developer)
    )

    review_submission(
        client,
        task_a,
        rejected["submission_id"],
        approved=False,
    )

    assert get_budget(client, workspace_id) == before

    approved = assert_success(
        submit_task(client, task_a, developer)
    )

    review_submission(
        client,
        task_a,
        approved["submission_id"],
    )

    assert get_budget(client, workspace_id) == before

    # Manager cannot override the advertised reward.

    response = client.post(
        f"{BASE}/ledger/tasks/{task_a}/reward",
        headers={"X-Idempotency-Key": str(uuid4())},
        json={
            "submission_id": approved["submission_id"],
            "amount": 900,
        },
    )

    assert response.status_code == 422

    assert get_budget(client, workspace_id) == before

    reward = assert_success(
        award_reward(
            client,
            task_a,
            approved["submission_id"],
        )
    )

    assert reward["amount"] == 300

    after = get_budget(client, workspace_id)

    assert after == {
        "initial_budget": 1000,
        "available_points": 200,
        "reserved_points": 500,
        "awarded_points": 300,
        "treasury_balance": 700,
    }

    assert (
        after["available_points"]
        + after["reserved_points"]
        + after["awarded_points"]
        == after["initial_budget"]
    )


def test_manual_account_disabled_for_budgeted_workspace(client):
    workspace_id = create_workspace(client)

    response = client.post(
        f"{BASE}/ledger/accounts",
        params={
            "workspace_id": workspace_id,
            "initial_balance": 500,
        },
    )

    assert response.status_code == 409
