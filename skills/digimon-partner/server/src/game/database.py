import os
import sqlite3

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from .models import Base

db_dir = os.path.expanduser("~/.digimon")
os.makedirs(db_dir, exist_ok=True)
DATABASE_URL = f"sqlite+aiosqlite:///{db_dir}/brain.sqlite"

# SQLite requires a special event handler to enable strict WAL mode for high concurrency
engine = create_async_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 15},
    poolclass=AsyncAdaptedQueuePool,
    pool_size=10,
    max_overflow=20,
)


# Enable WAL mode on connection (must intercept sync engine dialect events under the hood)
@event.listens_for(engine.sync_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA cache_size=-64000")  # 64MB cache
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


# Async session factory
SessionLocal = async_sessionmaker(
    bind=engine, class_=AsyncSession, autocommit=False, autoflush=False
)


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    async with SessionLocal() as db:
        yield db
