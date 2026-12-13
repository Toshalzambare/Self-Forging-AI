"""
Async SQLAlchemy engine and session factory for PostgreSQL.
All database consumers use get_db() or the engine directly.
"""
from contextlib import asynccontextmanager
from typing import AsyncGenerator
import os
import socket
import sys
from urllib.parse import urlsplit, urlunsplit

# Ensure backend root is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy import text
from config import config


def _prefer_ipv4_localhost(db_url: str) -> str:
    """Resolve localhost to IPv4 on Windows to avoid 2s IPv6 (::1) connection stalls."""
    try:
        parts = urlsplit(db_url)
        if os.name == "nt" and parts.hostname == "localhost":
            ipv4 = socket.getaddrinfo("localhost", parts.port or 5432, socket.AF_INET)[0][4][0]
            auth = ""
            if parts.username:
                auth = parts.username
                if parts.password:
                    auth += f":{parts.password}"
                auth += "@"
            port_str = f":{parts.port}" if parts.port else ""
            return urlunsplit((parts.scheme, f"{auth}{ipv4}{port_str}", parts.path, parts.query, parts.fragment))
    except Exception:
        pass
    return db_url


_EFFECTIVE_DB_URL = _prefer_ipv4_localhost(config.POSTGRES_URL)
_IS_PYTEST = ("pytest" in sys.modules) or bool(os.getenv("PYTEST_CURRENT_TEST"))

# Keep NullPool under pytest (multi-loop safety); use connection pooling for fast runtime APIs
if _IS_PYTEST:
    engine = create_async_engine(_EFFECTIVE_DB_URL, echo=False, poolclass=NullPool)
else:
    engine = create_async_engine(
        _EFFECTIVE_DB_URL,
        echo=False,
        pool_size=10,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,
    )

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


@asynccontextmanager
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Async context manager for DB sessions. Use with `async with get_db() as db:`"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency for DB sessions. Use with `db: AsyncSession = Depends(get_db_session)`"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_db_connection() -> bool:
    """Health check — returns True if DB is reachable."""
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
