"""The one aggregated query behind the lawyer's Today / Priorities workspace.

One statement, one row per active case the lawyer is an active member of (row level security also
applies). Every per-case signal is a LATERAL subquery on an indexed (case_id, ...) column, so the
dashboard costs one round trip whatever the number of cases (no N+1).

"Outdated" here is the cheap SQL form of app.case_analysis.provenance: a confirmed fact was added or
removed since the latest analysis, a document was uploaded after it, or a hearing update was entered
after it. A strategy is outdated when it was built from an older analysis or its analysis is outdated.
The matter page runs the full provenance check.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

LAWYER_ROLES = "('lead_lawyer','team_lawyer','assistant')"

DASHBOARD_SQL = f"""
WITH mine AS (
  SELECT c.id, c.reference_no, c.title, c.case_type, c.court, c.court_case_no, c.updated_at
  FROM public.cases c
  WHERE c.status <> 'closed' AND c.archived_at IS NULL
    AND EXISTS (SELECT 1 FROM public.case_members m
                WHERE m.case_id = c.id AND m.user_id = :u AND m.status = 'active' AND m.role IN {LAWYER_ROLES})
)
SELECT c.id, c.reference_no, c.title, c.case_type, c.court, c.court_case_no,
       cl.clients, nh.next_hearing_id, nh.next_hearing_at, nh.next_court_room, nh.next_purpose,
       hr.hearings, fx.facts_to_confirm, dc.documents_processing, dc.documents_failed, dc.last_upload,
       an.analysis_id, an.analysis_at,
       (an.analysis_id IS NOT NULL AND (
          EXISTS (SELECT 1 FROM public.case_facts_for_analysis f
                  WHERE f.case_id = c.id AND f.id <> ALL (an.fact_ids))
          OR (SELECT count(*) FROM public.case_facts_for_analysis f
              WHERE f.case_id = c.id AND f.id = ANY (an.fact_ids)) < cardinality(an.fact_ids)
          OR dc.last_upload > an.analysis_at
          OR hu.last_update_at > an.analysis_at)) AS analysis_outdated,
       st.tree_analysis_id, st.tree_at,
       hu.last_update_at, cu.last_published_at,
       tk.open_tasks, tk.last_task_change, tk.tasks,
       dl.deadlines,
       GREATEST(c.updated_at, dc.last_upload, fx.last_fact_at, an.analysis_at, hu.last_update_at,
                nh.last_hearing_created, tk.last_task_change, cu.last_published_at) AS last_activity
FROM mine c
LEFT JOIN LATERAL (
  SELECT COALESCE(json_agg(json_build_object('id', cp.id, 'name', cp.display_name::text)
                           ORDER BY cm.granted_at, cm.id), '[]'::json) AS clients
  FROM public.case_members cm
  JOIN public.client_profiles cp ON cp.id = cm.client_profile_id AND cp.organization_id = cm.organization_id
  WHERE cm.case_id = c.id AND cm.role = 'client' AND cm.status <> 'revoked'
) cl ON true
LEFT JOIN LATERAL (
  SELECT h.id AS next_hearing_id, h.scheduled_at AS next_hearing_at, h.court_room AS next_court_room,
         h.purpose AS next_purpose,
         (SELECT max(created_at) FROM public.hearings WHERE case_id = c.id) AS last_hearing_created
  FROM (SELECT 1) one
  LEFT JOIN LATERAL (
    SELECT id, scheduled_at, court_room, purpose FROM public.hearings
    WHERE case_id = c.id AND date_status = 'confirmed' AND scheduled_at >= :today_start
    ORDER BY scheduled_at, id LIMIT 1
  ) h ON true
) nh ON true
LEFT JOIN LATERAL (
  SELECT COALESCE(json_agg(json_build_object('id', h.id, 'scheduled_at', h.scheduled_at,
                                             'court_room', h.court_room, 'purpose', h.purpose)
                           ORDER BY h.scheduled_at, h.id), '[]'::json) AS hearings
  FROM public.hearings h
  WHERE h.case_id = c.id AND h.date_status = 'confirmed'
    AND h.scheduled_at >= :range_start AND h.scheduled_at < :range_end
) hr ON true
LEFT JOIN LATERAL (
  SELECT count(*) FILTER (WHERE f.review_status = 'draft' AND f.statement_type <> 'lawyer_entered')::int
           AS facts_to_confirm,
         max(f.created_at) AS last_fact_at
  FROM public.case_facts f WHERE f.case_id = c.id AND f.is_current
) fx ON true
LEFT JOIN LATERAL (
  SELECT count(*) FILTER (WHERE d.processing_status IN ('queued','processing'))::int AS documents_processing,
         count(*) FILTER (WHERE d.processing_status = 'failed')::int AS documents_failed,
         max(d.uploaded_at) AS last_upload
  FROM public.documents d
  WHERE d.case_id = c.id AND d.deleted_at IS NULL AND d.uploaded_at IS NOT NULL
) dc ON true
LEFT JOIN LATERAL (
  SELECT a.id AS analysis_id, a.created_at AS analysis_at, a.fact_ids
  FROM public.case_analyses a WHERE a.case_id = c.id ORDER BY a.version DESC LIMIT 1
) an ON true
LEFT JOIN LATERAL (
  SELECT t.analysis_id AS tree_analysis_id, t.created_at AS tree_at
  FROM public.strategy_trees t WHERE t.case_id = c.id ORDER BY t.version DESC LIMIT 1
) st ON true
LEFT JOIN LATERAL (
  SELECT max(created_at) AS last_update_at FROM public.hearing_updates WHERE case_id = c.id
) hu ON true
LEFT JOIN LATERAL (
  SELECT max(published_at) AS last_published_at FROM public.client_visible_updates
  WHERE case_id = c.id AND status = 'published'
) cu ON true
LEFT JOIN LATERAL (
  SELECT count(*) FILTER (WHERE t.status = 'open')::int AS open_tasks,
         max(t.updated_at) AS last_task_change,
         COALESCE(json_agg(json_build_object('id', t.id, 'title', t.title, 'description', t.description,
                                             'due_date', t.due_date, 'source', t.source, 'status', t.status,
                                             'completed_at', t.completed_at, 'created_at', t.created_at,
                                             'reassessment_number', r.number, 'hearing_at', h.scheduled_at)
                           ORDER BY t.due_date NULLS LAST, t.created_at, t.id)
                  FILTER (WHERE t.status = 'open' OR t.completed_at >= :today_start - interval '30 days'),
                  '[]'::json) AS tasks
  FROM public.lawyer_tasks t
  LEFT JOIN LATERAL (
    SELECT x.hearing_id, (SELECT count(*) FROM public.case_reassessments y
                          WHERE y.case_id = x.case_id AND (y.created_at, y.id) <= (x.created_at, x.id))::int AS number
    FROM public.case_reassessments x WHERE x.id = t.reassessment_id
  ) r ON true
  LEFT JOIN public.hearings h ON h.id = r.hearing_id
  WHERE t.case_id = c.id AND t.status IN ('open','done')
) tk ON true
LEFT JOIN LATERAL (
  SELECT COALESCE(json_agg(json_build_object('id', d.id, 'title', d.title, 'due_date', d.due_date,
                                             'source', d.source, 'status', d.status)
                           ORDER BY d.due_date, d.id), '[]'::json) AS deadlines
  FROM public.case_deadlines d WHERE d.case_id = c.id AND d.status IN ('draft','confirmed')
) dl ON true
ORDER BY c.reference_no, c.id
"""


async def fetch_dashboard_rows(session: AsyncSession, *, user_id: UUID, today_start: datetime,
                               range_start: datetime, range_end: datetime) -> list[dict]:
    result = await session.execute(text(DASHBOARD_SQL), {
        "u": user_id, "today_start": today_start, "range_start": range_start, "range_end": range_end})
    return [dict(r) for r in result.mappings()]


def parse_day(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])
