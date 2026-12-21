from uuid import uuid4
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from app.config import settings


def connect_args(url: str) -> dict:
    """asyncpg connect() options shared by the app engine and Alembic."""
    args = {
        'timeout': settings.DB_CONNECT_TIMEOUT_SECONDS,
        'command_timeout': settings.DB_COMMAND_TIMEOUT_SECONDS,
    }
    host = urlsplit(url).hostname or ''
    if '-pooler.' in host or 'pgbouncer' in host:
        # PgBouncer in transaction mode (Neon "-pooler" hosts) can hand a
        # connection to another client between statements; unique names stop
        # "prepared statement already exists" errors.
        args['prepared_statement_name_func'] = lambda: f'__asyncpg_{uuid4()}__'
    return args


engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    # Neon suspends idle computes and closes their connections; check a pooled
    # connection before use instead of failing the first request after a pause.
    pool_pre_ping=True,
    pool_recycle=settings.DB_POOL_RECYCLE_SECONDS,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=30,
    connect_args=connect_args(settings.DATABASE_URL),
)

async_session_maker = sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)

Base = declarative_base()

async def get_db():
    async with async_session_maker() as session:
        yield session
