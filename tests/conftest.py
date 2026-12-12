
import os
from pathlib import Path
from uuid import UUID, uuid4

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

if not TEST_DATABASE_URL:
    raise RuntimeError(
        "TEST_DATABASE_URL is required. Configure it in the project .env "
        "file and point it to the dedicated test_db database."
    )

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, or_, select
from sqlalchemy.orm import sessionmaker

from app.main.run import app
from app.inbound.http.v1.auth import create_access_token
from app.outbound.persistence_sqla.database import get_db
from app.outbound.persistence_sqla import uow as uow_module
from app.outbound.persistence_sqla.models.user import (
    UserModel,
    WorkspaceModel,
    workspace_memberships,
)
from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)
from app.outbound.persistence_sqla.models.task import (
    TaskModel,
    task_dependencies,
)


engine = create_engine(
    TEST_DATABASE_URL,
    pool_pre_ping=True,
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    join_transaction_mode="create_savepoint",
)


TEST_WORKSPACES = [
    UUID("123e4567-e89b-12d3-a456-426614174000"),
    UUID("987e6543-e21b-12d3-a456-426614174999"),
]


def _create_test_user_and_token(session, workspace_ids):
    """Create an authenticated test user and workspace memberships."""
    user = UserModel(
        email=f"test-{uuid4()}@example.com",
        hashed_password="not-used-by-test",
        full_name="Test User",
    )

    session.add(user)
    session.flush()

    for workspace_id in workspace_ids:
        session.execute(
            workspace_memberships.insert().values(
                user_id=user.id,
                workspace_id=workspace_id,
                role="ADMIN",
            )
        )

    session.flush()

    token, _ = create_access_token(user.id)

    return user.id, token


@pytest.fixture(scope="function")
def db_session():
    """Provide an outer transaction rolled back after each test."""
    connection = engine.connect()
    outer_transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    try:
        for workspace_id in TEST_WORKSPACES:
            session.add(
                WorkspaceModel(
                    id=workspace_id,
                    name=f"Test Workspace {workspace_id}",
                )
            )

        session.flush()
        yield session

    finally:
        session.close()

        if outer_transaction.is_active:
            outer_transaction.rollback()

        connection.close()


@pytest.fixture(scope="function")
def client(db_session, monkeypatch):
    """Provide an authenticated client with rollback-isolated test data."""
    for workspace_id in TEST_WORKSPACES:
        existing_workspace = db_session.get(
            WorkspaceModel,
            workspace_id,
        )
        if existing_workspace is None:
            db_session.add(
                WorkspaceModel(
                    id=workspace_id,
                    name=f"Test Workspace {workspace_id}",
                )
            )

    db_session.flush()

    _, token = _create_test_user_and_token(
        db_session,
        TEST_WORKSPACES,
    )

    def override_get_db():
        yield db_session

    missing = object()
    previous_override = app.dependency_overrides.get(get_db, missing)
    app.dependency_overrides[get_db] = override_get_db

    test_connection = db_session.get_bind()

    monkeypatch.setattr(
        uow_module,
        "SessionLocal",
        lambda: TestingSessionLocal(bind=test_connection),
    )

    try:
        with TestClient(
            app,
            headers={"Authorization": f"Bearer {token}"},
        ) as test_client:
            yield test_client

    finally:
        if previous_override is missing:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override


@pytest.fixture(scope="function")
def unauthenticated_client(client):
    """Use the normal test setup, but send requests without a bearer token."""
    authorization = client.headers.get("Authorization")

    if authorization is not None:
        del client.headers["Authorization"]

    try:
        yield client
    finally:
        if authorization is not None:
            client.headers["Authorization"] = authorization


@pytest.fixture(scope="function")
def concurrent_client(monkeypatch):
    """Provide independent database sessions for concurrent requests."""
    concurrent_session_local = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    workspace_id = uuid4()
    test_user_id = None

    setup_session = concurrent_session_local()

    try:
        setup_session.add(
            WorkspaceModel(
                id=workspace_id,
                name="Concurrent Test Workspace",
            )
        )
        setup_session.flush()

        test_user_id, token = _create_test_user_and_token(
            setup_session,
            [workspace_id],
        )

        setup_session.commit()

    except Exception:
        setup_session.rollback()
        raise

    finally:
        setup_session.close()

    def override_get_db():
        session = concurrent_session_local()
        try:
            yield session
        finally:
            session.close()

    missing = object()
    previous_override = app.dependency_overrides.get(get_db, missing)
    app.dependency_overrides[get_db] = override_get_db

    monkeypatch.setattr(
        uow_module,
        "SessionLocal",
        concurrent_session_local,
    )

    try:
        with TestClient(
            app,
            headers={"Authorization": f"Bearer {token}"},
        ) as test_client:
            yield test_client, str(workspace_id), concurrent_session_local

    finally:
        if previous_override is missing:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override

        cleanup_session = concurrent_session_local()

        try:
            account_ids = list(
                cleanup_session.scalars(
                    select(LedgerAccountModel.id).where(
                        LedgerAccountModel.workspace_id == workspace_id
                    )
                ).all()
            )

            if account_ids:
                transaction_ids = set(
                    cleanup_session.scalars(
                        select(TransactionEntryModel.transaction_id).where(
                            TransactionEntryModel.account_id.in_(account_ids)
                        )
                    ).all()
                )

                cleanup_session.execute(
                    delete(TransactionEntryModel).where(
                        TransactionEntryModel.account_id.in_(account_ids)
                    )
                )

                if transaction_ids:
                    cleanup_session.execute(
                        delete(LedgerTransactionModel).where(
                            LedgerTransactionModel.id.in_(transaction_ids)
                        )
                    )

                cleanup_session.execute(
                    delete(LedgerAccountModel).where(
                        LedgerAccountModel.id.in_(account_ids)
                    )
                )

            task_ids = list(
                cleanup_session.scalars(
                    select(TaskModel.id).where(
                        TaskModel.workspace_id == workspace_id
                    )
                ).all()
            )

            if task_ids:
                cleanup_session.execute(
                    delete(task_dependencies).where(
                        or_(
                            task_dependencies.c.predecessor_id.in_(task_ids),
                            task_dependencies.c.successor_id.in_(task_ids),
                        )
                    )
                )

                cleanup_session.execute(
                    delete(TaskModel).where(
                        TaskModel.id.in_(task_ids)
                    )
                )

            cleanup_session.execute(
                delete(WorkspaceModel).where(
                    WorkspaceModel.id == workspace_id
                )
            )

            if test_user_id is not None:
                cleanup_session.execute(
                    delete(UserModel).where(
                        UserModel.id == test_user_id
                    )
                )

            cleanup_session.commit()

        except Exception:
            cleanup_session.rollback()
            raise

        finally:
            cleanup_session.close()


@pytest.fixture
def budgeted_workspaces(client):
    for workspace_id in TEST_WORKSPACES:
        response = client.post(
            f"/api/v1/ledger/workspaces/{workspace_id}/treasury",
            json={"initial_points": 1000},
        )

        assert response.status_code == 201, response.text

    return TEST_WORKSPACES
