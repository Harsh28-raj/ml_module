import asyncio
import logging
import sys
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

from app.config import settings
from app.database.database import connect_args
from app.database.models import Base
from app.database.url import describe_database_url

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata

# settings.DATABASE_URL is already normalised for asyncpg (see app/database/url.py).
# ConfigParser treats "%" as interpolation, so escape URL-encoded passwords.
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))
logger = logging.getLogger("alembic.env")

def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """In this scenario we need to create an Engine
    and associate a connection with the context.

    """

    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args(settings.DATABASE_URL),
    )

    target = describe_database_url(settings.DATABASE_URL)
    logger.info("Connecting to database %s (timeout %ss)", target, settings.DB_CONNECT_TIMEOUT_SECONDS)
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    except (OSError, asyncio.TimeoutError, TimeoutError) as exc:
        # Fail fast with one readable line instead of a long driver traceback,
        # so hosting logs show why the service did not start.
        detail = str(exc) or f"no answer within {settings.DB_CONNECT_TIMEOUT_SECONDS}s"
        logger.error("Could not connect to database %s: %s: %s. Check DATABASE_URL.",
                     target, type(exc).__name__, detail)
        sys.exit(1)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
