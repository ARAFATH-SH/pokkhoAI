"""Tasks and deadlines: writes. Row level security limits every statement to the lawyer's own cases;
a row another lawyer owns simply is not found (404), never revealed."""

from datetime import date
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.priorities.task_quality import split_actions, title_and_description, useful_description

TASK_FIELDS = "id, case_id, title, description, due_date, source, status, completed_at"
DEADLINE_FIELDS = "id, case_id, title, due_date, source, status"


async def create_task(session: AsyncSession, *, case_id: UUID, organization_id: UUID, user_id: UUID,
                      title: str, due_date: date | None, description: str | None = None) -> dict:
    return dict((await session.execute(text(
        f"""
        INSERT INTO public.lawyer_tasks (case_id, organization_id, title, description, due_date, source, created_by)
        VALUES (:c, :o, :t, :ds, :d, 'manual', :u) RETURNING {TASK_FIELDS}
        """), {"c": case_id, "o": organization_id, "t": title, "ds": useful_description(title, description),
               "d": due_date, "u": user_id})).mappings().one())


async def set_task_done(session: AsyncSession, *, task_id: UUID, user_id: UUID, done: bool) -> dict | None:
    row = (await session.execute(text(
        f"""
        UPDATE public.lawyer_tasks
        SET status = CASE WHEN :done THEN 'done' ELSE 'open' END,
            completed_by = CASE WHEN :done THEN CAST(:u AS uuid) END,
            completed_at = CASE WHEN :done THEN now() END,
            updated_at = now()
        WHERE id = :i AND status IN ('open','done')
          AND EXISTS (SELECT 1 FROM public.cases c
                      WHERE c.id = case_id AND c.status <> 'closed' AND c.archived_at IS NULL)
        RETURNING {TASK_FIELDS}
        """), {"i": task_id, "u": user_id, "done": done})).mappings().first()
    return dict(row) if row else None


async def create_deadline(session: AsyncSession, *, case_id: UUID, organization_id: UUID, user_id: UUID,
                          title: str, due_date: date) -> dict:
    """A lawyer-entered court-order deadline: confirmed by the lawyer who typed it."""
    return dict((await session.execute(text(
        f"""
        INSERT INTO public.case_deadlines (case_id, organization_id, title, due_date, source, status,
          confirmed_by, confirmed_at, created_by)
        VALUES (:c, :o, :t, :d, 'court_order', 'confirmed', :u, now(), :u) RETURNING {DEADLINE_FIELDS}
        """), {"c": case_id, "o": organization_id, "t": title, "d": due_date, "u": user_id})).mappings().one())


_TRANSITIONS = {
    # action: (allowed from, SET clause)
    "confirm": (("draft",), "status = 'confirmed', confirmed_by = :u, confirmed_at = now(), "
                            "title = COALESCE(:t, title), due_date = COALESCE(:d, due_date)"),
    "dismiss": (("draft", "confirmed"), "status = 'dismissed'"),
    "done": (("confirmed",), "status = 'done', completed_at = now()"),
    "reopen": (("done",), "status = 'confirmed', completed_at = NULL"),
}


async def deadline_case(session: AsyncSession, deadline_id: UUID) -> UUID | None:
    """The deadline's case, if the lawyer can see it (RLS)."""
    return await session.scalar(text("SELECT case_id FROM public.case_deadlines WHERE id = :i"), {"i": deadline_id})


async def act_on_deadline(session: AsyncSession, *, deadline_id: UUID, user_id: UUID, action: str,
                          title: str | None = None, due_date: date | None = None) -> tuple[dict | None, dict | None]:
    """Returns (row, previous {status, title, due_date}); (None, None) when not found, (None, previous) when the
    transition is not allowed or the case is closed or archived (read-only)."""
    found = (await session.execute(text(
        """
        SELECT d.status, d.title, d.due_date, (c.status = 'closed' OR c.archived_at IS NOT NULL) AS locked
        FROM public.case_deadlines d JOIN public.cases c ON c.id = d.case_id WHERE d.id = :i
        """), {"i": deadline_id})).mappings().first()
    if found is None:
        return None, None
    previous = {"status": found["status"], "title": found["title"], "due_date": found["due_date"]}
    allowed, assignments = _TRANSITIONS[action]
    if found["locked"] or found["status"] not in allowed:
        return None, previous
    row = (await session.execute(text(
        f"UPDATE public.case_deadlines SET {assignments}, updated_at = now() "
        f"WHERE id = :i AND status = :s RETURNING {DEADLINE_FIELDS}"),
        {"i": deadline_id, "s": found["status"], "u": user_id, "t": title, "d": due_date})).mappings().first()
    return (dict(row) if row else None), previous


async def record_reassessment_tasks(session: AsyncSession, *, case_id: UUID, organization_id: UUID,
                                    reassessment_id: UUID, user_id: UUID, tasks: list[str]) -> dict:
    """Copy a new reassessment's tasks into the task list.

    A task already open on the case (same text) is kept, not duplicated. Open reassessment tasks the new
    reassessment no longer lists become 'superseded'. Manual tasks are never touched.
    """
    actions, _ = split_actions(tasks)  # legal elements never become tasks (they are analysis notes)
    pairs = list({t: d for t, d in (title_and_description(a) for a in actions)}.items())
    titles = [t[:500] for t, _ in pairs]
    superseded = (await session.execute(text(
        """
        UPDATE public.lawyer_tasks SET status = 'superseded', updated_at = now()
        WHERE case_id = :c AND source = 'reassessment' AND status = 'open' AND NOT (title = ANY (CAST(:t AS text[])))
        RETURNING id
        """), {"c": case_id, "t": titles})).scalars().all()
    added = (await session.execute(text(
        """
        INSERT INTO public.lawyer_tasks (case_id, organization_id, title, description, source, reassessment_id,
                                         created_by)
        SELECT :c, :o, t.title, NULLIF(t.description, ''), 'reassessment', :r, :u
        FROM unnest(CAST(:t AS text[]), CAST(:ds AS text[])) WITH ORDINALITY AS t(title, description, n)
        WHERE NOT EXISTS (SELECT 1 FROM public.lawyer_tasks x
                          WHERE x.case_id = :c AND x.status = 'open' AND x.title = t.title)
        ORDER BY t.n
        RETURNING id
        """), {"c": case_id, "o": organization_id, "r": reassessment_id, "u": user_id, "t": titles,
               "ds": [(d or "")[:2000] for _, d in pairs]})).scalars().all()
    return {"added": len(added), "superseded": len(superseded)}


async def record_draft_deadline(session: AsyncSession, *, case_id: UUID, organization_id: UUID,
                                hearing_update_id: UUID, user_id: UUID, day: date) -> UUID:
    """A date found in the order text by code: a draft until the lawyer confirms what it is (Rule 5)."""
    return await session.scalar(text(
        """
        INSERT INTO public.case_deadlines (case_id, organization_id, title, due_date, source, status,
          hearing_update_id, created_by)
        VALUES (:c, :o, 'Date in the court order (confirm what is due)', :d, 'order_text_suggestion', 'draft',
          :h, :u)
        RETURNING id
        """), {"c": case_id, "o": organization_id, "d": day, "h": hearing_update_id, "u": user_id})
