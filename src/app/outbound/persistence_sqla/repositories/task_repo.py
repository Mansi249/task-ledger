
from sqlalchemy.orm import Session
from sqlalchemy import text
from uuid import UUID

# Import your task model and junction table definitions
from app.outbound.persistence_sqla.models.task import (
    TaskModel,
    task_dependencies,
)


class TaskRepository:
    """
    The TaskRepository manages all database interactions related to tasks
    and dependencies.

    Why do we use a Repository?
    It separates raw database queries from business logic. Services will
    call methods on this repository instead of writing raw SQL or
    SQLAlchemy filters directly.
    """

    def __init__(self, session: Session):
        # We accept an active database session.
        # This session is handed down safely by our Unit of Work pattern.
        self.session = session

    def create_task(
        self,
        workspace_id: UUID,
        title: str,
        description: str = None,
    ) -> TaskModel:
        """Insert a new task record into the tasks table."""
        task = TaskModel(
            workspace_id=workspace_id,
            title=title,
            description=description,
        )

        # Add the task to the active session.
        self.session.add(task)

        # Flush sends the insert to PostgreSQL without committing.
        self.session.flush()

        return task

    def check_dependency_cycle(
        self,
        predecessor_id: UUID,
        successor_id: UUID,
    ) -> bool:
        """
        Check whether adding a dependency edge introduces a cycle.

        PostgreSQL's recursive CTE traverses the existing dependency
        chain instead of loading the graph into Python.
        """
        # A task cannot depend on itself.
        if predecessor_id == successor_id:
            return True

        query = text("""
            WITH RECURSIVE dependency_path AS (
                -- Base case: find links where the successor is our predecessor.
                SELECT predecessor_id, successor_id
                FROM task_dependencies
                WHERE successor_id = :pred_id

                UNION

                -- Recursively follow the chain further upstream.
                SELECT d.predecessor_id, d.successor_id
                FROM task_dependencies d
                JOIN dependency_path dp
                    ON d.successor_id = dp.predecessor_id
            )
            -- Check whether the proposed successor appears in that path.
            SELECT 1
            FROM dependency_path
            WHERE predecessor_id = :succ_id;
        """)

        # Bind parameters rather than interpolating values into SQL.
        result = self.session.execute(
            query,
            {
                "pred_id": str(predecessor_id),
                "succ_id": str(successor_id),
            },
        ).first()

        # A returned row means a cycle was detected.
        return result is not None

    def add_dependency(
        self,
        predecessor_id: UUID,
        successor_id: UUID,
    ):
        """Insert a directed edge into the task_dependencies table."""
        statement = task_dependencies.insert().values(
            predecessor_id=predecessor_id,
            successor_id=successor_id,
        )

        # Execute within the active session and its transaction.
        self.session.execute(statement)
