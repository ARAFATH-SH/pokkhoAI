"""Daily in-app digest at DIGEST_HOUR_DHAKA (default 08:00 Asia/Dhaka).

app.digest_recipients(day) (SECURITY DEFINER) lists lawyers still without today's digest; each digest is
then built inside that lawyer's own transaction, so row level security limits it to their cases. The
unique (user_id, dedupe_key) index makes a second run on the same day (restart, two workers) a no-op.
SMS and email are off (Settings.digest_sms_enabled / digest_email_enabled) until a provider is approved.
"""

import json
import logging
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.database import user_transaction
from app.priorities.service import DHAKA, Filters, dhaka_today, load_dashboard

logger = logging.getLogger("app.priorities.digest")


def digest_content(dashboard: dict, today: date) -> dict | None:
    """Counts and items for today's digest, or None when there is nothing to report."""
    hearings = [h for h in dashboard["hearings"] if h["bucket"] in ("today", "tomorrow")]
    soon = [d for d in dashboard["deadlines"] if 0 <= d["days_remaining"] <= 3]
    overdue_tasks = [t for t in dashboard["tasks"] if t["overdue"]]
    overdue_deadlines = [d for d in dashboard["deadlines"] if d["kind"] == "deadline" and d["overdue"]]
    if not (hearings or soon or overdue_tasks or overdue_deadlines):
        return None
    return {
        "day": today.isoformat(),
        "hearings_today": sum(1 for h in hearings if h["bucket"] == "today"),
        "hearings_tomorrow": sum(1 for h in hearings if h["bucket"] == "tomorrow"),
        "deadlines_soon": len(soon),
        "overdue_tasks": len(overdue_tasks),
        "overdue_deadlines": len(overdue_deadlines),
        # Counts and case ids only: no titles or case numbers, so nothing about a case stays readable in the
        # notification after the lawyer leaves it. The UI links to the live dashboard for details.
        "case_ids": sorted({str(i["case_id"]) for i in hearings + soon + overdue_deadlines + overdue_tasks}),
    }


def digest_title_body(content: dict) -> tuple[str, str]:
    """English fallback text; the UI renders `data` in the lawyer's language."""
    parts = [f"{content['hearings_today']} hearing(s) today", f"{content['hearings_tomorrow']} tomorrow",
             f"{content['deadlines_soon']} deadline(s) within 3 days",
             f"{content['overdue_tasks'] + content['overdue_deadlines']} overdue"]
    return "Today's priorities", "; ".join(parts) + "."


async def write_digest(session: AsyncSession, user_id: UUID, now: datetime, settings: Settings) -> bool:
    today = dhaka_today(now)
    dashboard = await load_dashboard(session, user_id=user_id, now=now, weights=settings.priority_weights,
                                     filters=Filters())
    content = digest_content(dashboard, today)
    if content is None:
        return False
    title, body = digest_title_body(content)
    inserted = await session.scalar(text(
        """
        INSERT INTO public.notifications (user_id, audience, kind, title, body, data, dedupe_key)
        VALUES (:u, 'lawyer', 'daily_digest', :t, :b, CAST(:d AS jsonb), :k)
        ON CONFLICT (user_id, dedupe_key) WHERE dedupe_key IS NOT NULL DO NOTHING
        RETURNING id
        """), {"u": user_id, "t": title, "b": body, "d": json.dumps(content, ensure_ascii=False),
               "k": f"digest:{today.isoformat()}"})
    return inserted is not None


def digest_due(now: datetime, settings: Settings) -> bool:
    return settings.digest_enabled and now.astimezone(DHAKA).hour >= settings.digest_hour_dhaka


async def run_daily_digest(session_factory: async_sessionmaker[AsyncSession], settings: Settings,
                           now: datetime) -> int:
    """Write today's digest for every lawyer who has none yet. Returns how many were written."""
    if not digest_due(now, settings):
        return 0
    today = dhaka_today(now)
    async with session_factory() as session:
        recipients = (await session.execute(text("SELECT app.digest_recipients(:d)"), {"d": today})).scalars().all()
    written = 0
    for user_id in recipients:
        try:
            async with user_transaction(session_factory, user_id) as session:
                written += await write_digest(session, user_id, now, settings)
        except Exception as error:  # one lawyer's failure never blocks the others
            logger.warning("digest.failed", extra={"event": "digest.failed", "error_type": type(error).__name__})
    if written:
        logger.info("digest.written", extra={"event": "digest.written", "count": written})
    return written


async def digest_tick(app, now: datetime) -> None:
    """Called by the worker loop: runs the digest once per Dhaka day, after the digest hour.
    After a restart it runs again; the dedupe key keeps that to one notification per lawyer."""
    settings: Settings = app.state.settings
    today = dhaka_today(now)
    if getattr(app.state, "digest_day", None) == today or not digest_due(now, settings):
        return
    await run_daily_digest(app.state.session_factory, settings, now)
    app.state.digest_day = today
