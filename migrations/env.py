"""Alembic migration entry point; credentials are provided externally."""

from alembic import context
from sqlalchemy.engine import make_url

from bingo_studio.infrastructure.db.connection import create_database_engine, database_url
from bingo_studio.infrastructure.db.models import Base

config = context.config
url = make_url(config.attributes.get("database_url", database_url()))


def run_migrations_offline() -> None:
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_database_engine(url)
    try:
        with engine.begin() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
