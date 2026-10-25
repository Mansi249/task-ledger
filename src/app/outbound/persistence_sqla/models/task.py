import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    String,
    Integer,
    DateTime,
    ForeignKey,
    Table,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.outbound.persistence_sqla.database import Base


# Junction table for task dependencies.
# A predecessor must be completed before its successor can start.
task_dependencies = Table(
    "task_dependencies",
    Base.metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    ),
    Column(
        "predecessor_id",
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "successor_id",
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    ),
    UniqueConstraint(
        "predecessor_id",
        "successor_id",
        name="uq_task_dependency",
    ),
)


class TaskModel(Base):
    __tablename__ = "tasks"

    # Unique task identifier
    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    # Workspace this task belongs to
    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id"),
        nullable=False,
        index=True,
    )

    # Task details
    title = Column(String(255), nullable=False)
    description = Column(String, nullable=True)

    # Task status
    status = Column(
        String(50),
        default="TODO",
        nullable=False,
    )

    # Optimistic concurrency control
    version_id = Column(
        Integer,
        default=1,
        nullable=False,
    )

    # Audit timestamps
    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at = Column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    # Task dependency relationships
    predecessors = relationship(
        "TaskModel",
        secondary=task_dependencies,
        primaryjoin=id == task_dependencies.c.successor_id,
        secondaryjoin=id == task_dependencies.c.predecessor_id,
        backref="successors",
    )