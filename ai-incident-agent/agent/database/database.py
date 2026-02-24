"""Async SQLAlchemy database setup for AI Incident Agent."""

import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool, QueuePool
from sqlalchemy.sql import text

from agent.utils.logging import get_logger

logger = get_logger(__name__)

# Database URL from environment or default
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://incident_agent:password@localhost:5432/incident_agent",
)

# For SQLite async support (testing)
SQLITE_URL = os.getenv("SQLITE_URL", "sqlite+aiosqlite:///:memory:")


def get_database_url() -> str:
    """Get the database URL based on environment."""
    if os.getenv("TESTING", "").lower() == "true":
        return SQLITE_URL
    return DATABASE_URL


def create_engine_with_config(
    url: str | None = None,
    pool_size: int = 5,
    max_overflow: int = 10,
    pool_timeout: int = 30,
    pool_recycle: int = 1800,
    echo: bool = False,
) -> AsyncEngine:
    """Create an async engine with connection pooling configuration.

    Args:
        url: Database URL. If None, uses environment configuration.
        pool_size: Number of connections in the pool.
        max_overflow: Maximum overflow connections.
        pool_timeout: Timeout waiting for a connection.
        pool_recycle: Time to recycle connections (in seconds).
        echo: Whether to echo SQL statements.

    Returns:
        Configured AsyncEngine instance.
    """
    db_url = url or get_database_url()

    # SQLite doesn't support connection pooling the same way
    if "sqlite" in db_url:
        return create_async_engine(
            db_url,
            echo=echo,
            poolclass=NullPool,
            connect_args={"check_same_thread": False},
        )

    return create_async_engine(
        db_url,
        echo=echo,
        poolclass=QueuePool,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        pool_pre_ping=True,
    )


# Global engine instance
engine = create_engine_with_config()

# Session factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency that yields database sessions.

    Usage with FastAPI:
        @app.get("/")
        async def handler(session: AsyncSession = Depends(get_session)):
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def async_session() -> AsyncGenerator[AsyncSession, None]:
    """Context manager for database sessions.

    Usage:
        async with async_session() as session:
            result = await session.execute(query)
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_database(engine_instance: AsyncEngine | None = None) -> None:
    """Initialize the database by creating all tables.

    Args:
        engine_instance: Optional engine to use. Defaults to global engine.
    """
    from agent.database.models import Base

    target_engine = engine_instance or engine
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database initialized successfully")


async def drop_database(engine_instance: AsyncEngine | None = None) -> None:
    """Drop all tables from the database.

    Args:
        engine_instance: Optional engine to use. Defaults to global engine.
    """
    from agent.database.models import Base

    target_engine = engine_instance or engine
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    logger.info("Database tables dropped")


async def check_database_health(engine_instance: AsyncEngine | None = None) -> dict:
    """Check database connectivity and return health status.

    Args:
        engine_instance: Optional engine to use. Defaults to global engine.

    Returns:
        Dict with health check results.
    """
    target_engine = engine_instance or engine
    health = {
        "status": "unhealthy",
        "database": "disconnected",
        "pool_size": None,
        "checked_out": None,
    }

    try:
        async with target_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            health["status"] = "healthy"
            health["database"] = "connected"

            # Get pool stats if available (not for SQLite)
            pool = target_engine.pool
            if hasattr(pool, "size"):
                health["pool_size"] = pool.size()
            if hasattr(pool, "checkedout"):
                health["checked_out"] = pool.checkedout()

        logger.debug("Database health check passed", health=health)
    except Exception as e:
        logger.error("Database health check failed", error=str(e))
        health["error"] = str(e)

    return health


async def close_database() -> None:
    """Close the database connection pool."""
    await engine.dispose()
    logger.info("Database connection pool closed")
