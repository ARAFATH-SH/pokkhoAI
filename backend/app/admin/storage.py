"""Storage guard: database size and the text held per case, with a warning near the Neon limit.

The numbers come from app.storage_stats() (SECURITY DEFINER, admin users only). Nothing here reads
document text: only its size in bytes.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.database import user_transaction

logger = logging.getLogger("app.storage")


@dataclass(frozen=True)
class StorageReport:
    database_bytes: int
    limit_bytes: int
    usage_ratio: float
    warning: bool
    cases: list[dict]
    total_text_bytes: int
    total_pages: int


def build_report(rows: list[dict], settings: Settings, top: int = 50) -> StorageReport:
    limit = settings.db_size_limit_mb * 1024 * 1024
    database_bytes = int(rows[0]["database_bytes"]) if rows else 0
    cases = sorted(({"case_id": r["case_id"], "text_bytes": int(r["text_bytes"]), "pages": int(r["pages"]),
                     "documents": int(r["documents"])} for r in rows), key=lambda c: -c["text_bytes"])
    ratio = database_bytes / limit
    return StorageReport(database_bytes, limit, round(ratio, 4), ratio >= settings.db_size_warn_ratio,
                         cases[:top], sum(c["text_bytes"] for c in cases), sum(c["pages"] for c in cases))


async def storage_report(session_factory: async_sessionmaker[AsyncSession], admin_id: UUID,
                         settings: Settings, top: int = 50) -> StorageReport:
    async with user_transaction(session_factory, admin_id) as session:
        rows = (await session.execute(text("SELECT * FROM app.storage_stats()"))).mappings().all()
    return build_report([dict(r) for r in rows], settings, top)


async def database_size_bytes(session_factory: async_sessionmaker[AsyncSession]) -> int:
    """pg_database_size needs no table access, so the worker can read it without a user."""
    async with session_factory() as session:
        return int(await session.scalar(text("SELECT pg_database_size(current_database())")))


async def check_database_size(session_factory: async_sessionmaker[AsyncSession], settings: Settings) -> bool:
    """Logs a warning when usage passes the configured share of the limit; True when it does."""
    size = await database_size_bytes(session_factory)
    limit = settings.db_size_limit_mb * 1024 * 1024
    over = size / limit >= settings.db_size_warn_ratio
    if over:
        logger.warning("storage.database_near_limit", extra={
            "event": "storage.database_near_limit", "database_mb": round(size / 1024 / 1024, 1),
            "limit_mb": settings.db_size_limit_mb, "usage_percent": round(100 * size / limit, 1)})
    return over
