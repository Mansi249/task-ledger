
import os
import sys
from pathlib import Path
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool


# Resolve the project root and load its environment variables.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

# Ensure application imports work when Alembic runs.
sys.path.insert(0, str(PROJECT_ROOT / "src"))

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Require an explicitly configured database URL.
# Environment variables take precedence over values in .env.
database_url = os.getenv("DATABASE_URL")

if not database_url:
    raise RuntimeError(
        "DATABASE_URL is required. Set it in the project .env "
        "file or in the environment before running Alembic."
    )

config.set_main_option(
    "sqlalchemy.url",
    database_url.replace("%", "%%"),
)

# Import all models so Alembic can inspect the complete metadata.
from app.outbound.persistence_sqla.database import Base
from app.outbound.persistence_sqla.models.user import (
    UserModel,
    WorkspaceModel,
)
from app.outbound.persistence_sqla.models.task import TaskModel
from app.outbound.persistence_sqla.models.ledger import (
    LedgerAccountModel,
    LedgerTransactionModel,
    TransactionEntryModel,
)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations without opening a database connection."""
    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations using a live database connection."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
