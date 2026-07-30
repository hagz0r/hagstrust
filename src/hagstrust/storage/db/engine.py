from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from hagstrust.storage.db.config import DBConfig


def create_async_engine_from_config(config: DBConfig) -> AsyncEngine:
    return create_async_engine(
        config.db_url,
        echo=config.echo_sql,
        pool_size=config.pool_size,
        max_overflow=config.pool_max_overflow,
        pool_pre_ping=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
