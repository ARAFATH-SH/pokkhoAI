"""One-time cleanup: reject duplicate draft facts in one lawyer's cases. Dry run by default.

  DATABASE_URL=postgresql+asyncpg://app_user:...  uv run python scripts/dedupe_facts.py --actor-id <lawyer uuid>
  ... --apply                                      # write the changes

Runs through the normal row level security as that lawyer (app_user), exactly like the API, so it
only sees and changes cases the lawyer is a member of and every rejection is attributed to them in
the audit log (action fact.rejected, details.reason=duplicate, details.bulk=true). Run it once per
lawyer. Confirmed facts are never touched. The earliest fact (or the confirmed one) is kept; later
drafts that duplicate it are marked lawyer_rejected with the reason "duplicate". Nothing is deleted.
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from app.auth.repository import write_audit_event  # noqa: E402
from app.database import create_database_engine, user_transaction  # noqa: E402
from app.facts import repository as repo  # noqa: E402
from app.facts.cleanup import REJECT_REASON, plan_duplicate_rejections  # noqa: E402


async def run(apply: bool, actor_id: UUID) -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL (the app_user role) is required")
    engine = create_database_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    total = 0
    async with user_transaction(factory, actor_id) as session:
        case_ids = (await session.execute(text("SELECT DISTINCT case_id FROM public.case_facts"))).scalars().all()
    for case_id in case_ids:
        async with user_transaction(factory, actor_id) as session:
            facts = await repo.list_facts(session, case_id, None, None, False)
            plan = plan_duplicate_rejections(facts)
            if not plan:
                continue
            total += len(plan)
            print(f"case {case_id}: {len(plan)} duplicate draft(s) of {len(facts)} current fact(s)")
            if not apply:
                continue
            for item in plan:
                await session.execute(
                    text("UPDATE public.case_facts SET review_status = 'lawyer_rejected', reviewed_by = :u, "
                         "reviewed_at = now(), review_note = :n WHERE id = :id AND is_current "
                         "AND review_status = 'draft'"),
                    {"u": actor_id, "n": REJECT_REASON, "id": item["id"]},
                )
                await write_audit_event(
                    session, action="fact.rejected", actor_user_id=actor_id, actor_role="lawyer",
                    object_type="case_fact", object_id=item["id"], case_id=case_id, ip_address=None,
                    user_agent=None, request_id=None, details={"reason": REJECT_REASON, "bulk": True},
                )
    await engine.dispose()
    print(f"{'rejected' if apply else 'would reject'} {total} duplicate draft fact(s)")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--actor-id", type=UUID, required=True, help="lawyer user id whose cases are cleaned")
    parser.add_argument("--apply", action="store_true", help="write changes (default is a dry run)")
    args = parser.parse_args()
    asyncio.run(run(args.apply, args.actor_id))


if __name__ == "__main__":
    main()
