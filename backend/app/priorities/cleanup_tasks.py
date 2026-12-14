"""One-time cleanup: open reassessment tasks that are not actions become 'moved_to_analysis'.

Legal elements and open facts ("The petitioner must be aggrieved ...") were copied from older reassessments
into the task list. They stay in the reassessment (case_reassessments.diff) as analysis content; this marks
the task rows, never deletes them, and writes one audit event per case.

    ALEMBIC_DATABASE_URL=... uv run python -m app.priorities.cleanup_tasks            # dry run (default)
    ALEMBIC_DATABASE_URL=... uv run python -m app.priorities.cleanup_tasks --apply

It connects as app_owner (the migration URL) because it spans every organization. The dry run prints
ids and counts only; --show-text also prints each task's text (it may quote case documents).
"""

import argparse
import asyncio
import json
import os
from collections import Counter

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import asyncpg_url
from app.priorities.task_quality import is_action_task


async def find_non_action_tasks(session: AsyncSession) -> list[dict]:
    rows = await session.execute(text(
        "SELECT id, case_id, organization_id, title FROM public.lawyer_tasks "
        "WHERE source = 'reassessment' AND status = 'open' ORDER BY case_id, created_at, id"))
    return [dict(r) for r in rows.mappings() if not is_action_task(r["title"])]


async def mark_moved(session: AsyncSession, rows: list[dict]) -> int:
    if not rows:
        return 0
    moved = (await session.execute(text(
        "UPDATE public.lawyer_tasks SET status = 'moved_to_analysis', updated_at = now() "
        "WHERE id = ANY (CAST(:i AS uuid[])) AND status = 'open' RETURNING id, case_id"),
        {"i": [r["id"] for r in rows]})).all()
    organizations = {r["case_id"]: r["organization_id"] for r in rows}
    for case_id, count in Counter(case for _, case in moved).items():
        await session.execute(text(
            "SELECT app.write_audit_event(:o, :c, NULL, 'system', 'tasks.moved_to_analysis', 'case', :c, "
            "NULL, NULL, NULL, CAST(:d AS jsonb))"),
            {"o": organizations[case_id], "c": case_id,
             "d": json.dumps({"count": count, "reason": "not an action (legal element or open fact)"})})
    return len(moved)


def _report(rows: list[dict], show_text: bool) -> None:
    by_case = Counter(str(r["case_id"]) for r in rows)
    print(f"{len(rows)} open reassessment task(s) in {len(by_case)} case(s) are not actions.")
    for row in rows:
        suffix = f"  {row['title'][:120]!r}" if show_text else ""
        print(f"  task {row['id']}  case {row['case_id']}{suffix}")


async def main(apply: bool, show_text: bool) -> int:
    url = os.getenv("ALEMBIC_DATABASE_URL")
    if not url:
        raise SystemExit("ALEMBIC_DATABASE_URL (the app_owner migration URL) is required")
    engine = create_async_engine(asyncpg_url(url))
    try:
        async with async_sessionmaker(engine)() as session:
            async with session.begin():
                rows = await find_non_action_tasks(session)
                _report(rows, show_text)
                if not apply:
                    print("Dry run: nothing changed. Re-run with --apply to mark them 'moved_to_analysis'.")
                    return 0
                moved = await mark_moved(session, rows)
        print(f"Marked {moved} task(s) 'moved_to_analysis' (not deleted).")
        return moved
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="change the rows (default: dry run)")
    parser.add_argument("--show-text", action="store_true", help="print each task's text in the report")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.apply, arguments.show_text))

