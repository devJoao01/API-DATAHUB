from alembic import context
from sqlalchemy import Connection

from app.core.logging.log_redaction import create_redacting_formatter
from app.core.logging.logging_config import configure_logging
from app.database import Base, create_database, get_database_url
from app.modules.clients.models import Client, PendingClient
from app.modules.imports.models import (
    ImportAttempt,
    ImportExecution,
    ValidationResultRecord,
)

# Register models with the shared metadata before migration discovery.
assert all(
    model.metadata is Base.metadata for model in (Client, PendingClient, ImportAttempt, ImportExecution, ValidationResultRecord)
)
configure_logging(create_redacting_formatter)
target_metadata = Base.metadata


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        run_migrations(connection)
        return

    database = create_database()
    try:
        with database.engine.connect() as connection:
            run_migrations(connection)
    finally:
        database.close()


if context.is_offline_mode():
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run_migrations_online()
