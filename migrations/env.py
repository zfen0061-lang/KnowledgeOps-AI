from alembic import context
from ktem.db.engine import engine
from ktem.db.schema import application_metadata


if engine.dialect.name != "mysql":
    raise RuntimeError(
        "These Alembic revisions target MySQL. Select the MySQL backend."
    )
if context.is_offline_mode():
    context.configure(dialect_name="mysql", target_metadata=application_metadata())
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=application_metadata())
        with context.begin_transaction():
            context.run_migrations()
