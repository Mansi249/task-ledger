from sqlalchemy import Numeric, CheckConstraint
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
    CheckConstraint,
    Index,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.outbound.persistence_sqla.database import Base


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

    __table_args__ = (
        CheckConstraint(
            "reward_points > 0",
            name="ck_task_reward_points",
        ),
    )

    reward_points = Column(Numeric(15, 2), nullable=True)

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id"),
        nullable=False,
        index=True,
    )

    title = Column(String(255), nullable=False)

    description = Column(String, nullable=True)

    status = Column(
        String(50),
        default="TODO",
        nullable=False,
    )

    version_id = Column(
        Integer,
        default=1,
        nullable=False,
    )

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

    predecessors = relationship(
        "TaskModel",
        secondary=task_dependencies,
        primaryjoin=id == task_dependencies.c.successor_id,
        secondaryjoin=id == task_dependencies.c.predecessor_id,
        backref="successors",
    )


class TaskSubmissionModel(Base):
    __tablename__ = "task_submissions"

    __table_args__ = (
        UniqueConstraint(
            "task_id",
            "developer_id",
            "attempt_number",
            name="uq_task_developer_attempt",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_task_submission_status",
        ),
        CheckConstraint(
            "attempt_number >= 1",
            name="ck_task_submission_attempt_number",
        ),
        Index(
            "uq_task_developer_active_submission",
            "task_id",
            "developer_id",
            unique=True,
            postgresql_where=text(
                "status IN ('PENDING', 'APPROVED')"
            ),
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    task_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    developer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    attempt_number = Column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )

    submission_url = Column(
        String(2048),
        nullable=False,
    )

    notes = Column(String, nullable=True)

    status = Column(
        String(20),
        default="PENDING",
        nullable=False,
    )

    submitted_at = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    reviewed_at = Column(
        DateTime,
        nullable=True,
    )

    reviewed_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
    )

    review_feedback = Column(
        String,
        nullable=True,
    )