import uuid
from sqlalchemy import Column, String, DateTime, ForeignKey, Table, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from datetime import datetime

# Import the Base class from the database module
from app.outbound.persistence_sqla.database import Base

# Junction table for User to Workspace membership (Many-to-Many)
# Allows users to belong to multiple organization workspaces
workspace_memberships = Table(
    "workspace_memberships",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("workspace_id", UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("role", String(50), default="MEMBER", nullable=False),  # e.g., ADMIN, MANAGER, DEVELOPER
    UniqueConstraint("user_id", "workspace_id", name="uq_user_workspace")
)


class WorkspaceModel(Base):
    __tablename__ = "workspaces"

    # Unique identifier for the workspace
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Workspace name
    name = Column(String(255), nullable=False)

    # Audit timestamp
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class UserModel(Base):
    __tablename__ = "users"

    # Unique identifier for the user
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Unique email address used for authentication
    email = Column(String(255), unique=True, nullable=False, index=True)

    # Securely hashed password string
    hashed_password = Column(String, nullable=False)

    # User full name
    full_name = Column(String(255), nullable=True)

    # Audit timestamp
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
