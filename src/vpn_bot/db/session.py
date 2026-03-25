"""Async engine and session factory (SQLite / PostgreSQL)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import text

from vpn_bot.config.settings import Settings


def create_engine(settings: Settings):
    return create_async_engine(
        settings.database_url,
        echo=False,
        future=True,
    )


def create_session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@asynccontextmanager
async def get_session(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    session = session_factory()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def migrate_db(engine) -> None:
    """Auto-migrate DB: add missing columns and tables."""
    async with engine.begin() as conn:
        # Check DB type
        db_url = str(engine.url)
        is_postgres = "postgresql" in db_url

        if is_postgres:
            # For PostgreSQL
            # Check columns
            result = await conn.execute(text("""
                SELECT column_name FROM information_schema.columns 
                WHERE table_name = 'payments' AND table_schema = 'public'
            """))
            columns = [row[0] for row in result.fetchall()]
            if "receipt_file_id" not in columns:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN receipt_file_id VARCHAR(256)"))
            if "admin_notes" not in columns:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN admin_notes TEXT"))

            # Create admin_logs if not exists
            await conn.execute(text("""
                CREATE TABLE IF NOT EXISTS admin_logs (
                    id SERIAL PRIMARY KEY,
                    admin_id BIGINT NOT NULL,
                    payment_id INTEGER NOT NULL,
                    user_id BIGINT NOT NULL,
                    action VARCHAR(32) NOT NULL,
                    note TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (payment_id) REFERENCES payments(id) ON DELETE CASCADE
                )
            """))
        else:
            # SQLite
            result = await conn.execute(text("PRAGMA table_info(payments)"))
            columns = [row[1] for row in result.fetchall()]
            if "receipt_file_id" not in columns:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN receipt_file_id VARCHAR(256)"))
            if "admin_notes" not in columns:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN admin_notes TEXT"))

            await conn.execute(text("""
                CREATE TABLE IF NOT EXISTS admin_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    admin_id BIGINT NOT NULL,
                    payment_id INTEGER NOT NULL,
                    user_id BIGINT NOT NULL,
                    action VARCHAR(32) NOT NULL,
                    note TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (payment_id) REFERENCES payments(id) ON DELETE CASCADE
                )
            """))


def create_engine(settings: Settings):
    return create_async_engine(
        settings.database_url,
        echo=False,
        future=True,
    )


def create_session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@asynccontextmanager
async def get_session(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    session = session_factory()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()
