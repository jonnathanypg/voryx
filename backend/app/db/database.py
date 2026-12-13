from collections.abc import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import text

from app.config import get_settings

settings = get_settings()


def _prepare_async_db_url(raw_url: str) -> tuple[str, dict]:
    """Normalize Neon/Postgres URLs for asyncpg (handles sslmode & channel_binding cleanly)."""
    url = raw_url.strip()
    connect_args: dict = {}
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql+asyncpg://"):
        parsed = urlparse(url)
        query = dict(parse_qsl(parsed.query))
        if query.pop("sslmode", None) in ("require", "verify-ca", "verify-full"):
            connect_args["ssl"] = True
        query.pop("channel_binding", None)
        url = urlunparse(parsed._replace(query=urlencode(query)))
    return url, connect_args


db_url, connect_args = _prepare_async_db_url(settings.database_url)
engine_kwargs: dict = {"echo": False, "pool_pre_ping": True, "connect_args": connect_args}
if settings.is_postgres or db_url.startswith("postgresql"):
    engine_kwargs.update({"pool_size": 5, "max_overflow": 5, "pool_recycle": 300})

engine = create_async_engine(db_url, **engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


async def init_db() -> None:
    """Create tables and enable Postgres extensions if running on Neon/PostgreSQL."""
    async with engine.begin() as conn:
        if settings.is_postgres:
            for ext in ("postgis", "vector", "pg_trgm"):
                try:
                    await conn.execute(text(f"CREATE EXTENSION IF NOT EXISTS {ext};"))
                except Exception:
                    # Extension may require superuser or already be enabled on Neon
                    pass
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
