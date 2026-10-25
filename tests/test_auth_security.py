import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt

from app.inbound.http.v1.auth import JWT_ALGORITHM


def test_invalid_token_is_rejected(client):
    response = client.get(
        "/api/v1/workspaces/",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )

    assert response.status_code == 401


def test_token_with_invalid_signature_is_rejected(client):
    secret = os.environ["JWT_SECRET_KEY"]

    forged_token = jwt.encode(
        {
            "sub": str(uuid4()),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        secret + "-wrong",
        algorithm=JWT_ALGORITHM,
    )

    response = client.get(
        "/api/v1/workspaces/",
        headers={"Authorization": f"Bearer {forged_token}"},
    )

    assert response.status_code == 401


def test_expired_token_is_rejected(client):
    secret = os.environ["JWT_SECRET_KEY"]

    expired_token = jwt.encode(
        {
            "sub": str(uuid4()),
            "iat": datetime.now(timezone.utc) - timedelta(hours=2),
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        },
        secret,
        algorithm=JWT_ALGORITHM,
    )

    response = client.get(
        "/api/v1/workspaces/",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401


def test_token_for_nonexistent_user_is_rejected(client):
    secret = os.environ["JWT_SECRET_KEY"]

    token = jwt.encode(
        {
            "sub": str(uuid4()),
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        secret,
        algorithm=JWT_ALGORITHM,
    )

    response = client.get(
        "/api/v1/workspaces/",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401