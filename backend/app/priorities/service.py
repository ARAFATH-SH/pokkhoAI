"""Builds the Today / Priorities dashboard from the aggregated rows (pure functions + one query)."""

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import PriorityWeights
from app.priorities.repository import fetch_dashboard_rows, parse_day
from app.priorities.task_quality import useful_description
from app.priorities.scoring import CaseSignals, days_between, score_case, sort_key

DHAKA = ZoneInfo("Asia/Dhaka")


@dataclass(frozen=True)
class Filters:
    court: str | None = None
    case_type: str | None = None
    client_id: UUID | None = None
    urgent_only: bool = False
    q: str | None = None


@dataclass(frozen=True)
class TaskFilters:
    case_id: UUID | None = None
    status: str = "open"  # "open" (done ones only with show_done) or "done"
    due: str | None = None  # "week" (due within 7 days) or "overdue"
    show_done: bool = False


def dhaka_today(now: datetime) -> date:
    return now.astimezone(DHAKA).date()


def dhaka_midnight(day: date) -> datetime:
    return datetime.combine(day, time(0), tzinfo=DHAKA).astimezone(UTC)


def month_bounds(month: str | None, today: date) -> tuple[str, date, date]:
    """(YYYY-MM, first day, first day of next month). Invalid input falls back to the current month."""
    try:
        year, number = (int(p) for p in (month or "").split("-"))
        first = date(year, number, 1)
    except ValueError:
        first = today.replace(day=1)
    last = calendar.monthrange(first.year, first.month)[1]
    return first.strftime("%Y-%m"), first, first + timedelta(days=last)


def _ref(row: dict) -> dict:
    return {"case_id": row["id"], "reference_no": row["reference_no"], "title": row["title"],
            "court": row["court"], "case_type": row["case_type"]}


def signals(row: dict, today: date) -> CaseSignals:
    open_dated = [parse_day(t["due_date"]) for t in row["tasks"] if t["status"] == "open" and t["due_date"]]
    confirmed = [parse_day(d["due_date"]) for d in row["deadlines"] if d["status"] == "confirmed"]
    dues = sorted(open_dated + confirmed)
    hearing_day = row["next_hearing_at"].astimezone(DHAKA).date() if row["next_hearing_at"] else None
    activity = row["last_activity"]
    return CaseSignals(
        reference_no=row["reference_no"],
        days_to_hearing=days_between(today, hearing_day),
        days_to_deadline=days_between(today, dues[0]) if dues else None,
        overdue_deadlines=sum(1 for d in dues if d < today),
        facts_to_confirm=row["facts_to_confirm"] or 0,
        documents_processing=row["documents_processing"] or 0,
        documents_failed=row["documents_failed"] or 0,
        has_analysis=row["analysis_id"] is not None,
        analysis_outdated=bool(row["analysis_outdated"]),
        has_strategy=row["tree_analysis_id"] is not None,
        strategy_outdated=row["tree_analysis_id"] is not None and (
            row["tree_analysis_id"] != row["analysis_id"] or bool(row["analysis_outdated"])),
        open_tasks=row["open_tasks"] or 0,
        client_not_updated=row["last_update_at"] is not None and (
            row["last_published_at"] is None or row["last_published_at"] < row["last_update_at"]),
        days_inactive=(today - activity.astimezone(DHAKA).date()).days if activity else 0,
    )


def matches(row: dict, f: Filters) -> bool:
    if f.court and (row["court"] or "") != f.court:
        return False
    if f.case_type and row["case_type"] != f.case_type:
        return False
    if f.client_id and all(str(c["id"]) != str(f.client_id) for c in row["clients"]):
        return False
    if f.q:
        needle = f.q.casefold()
        haystack = " ".join(filter(None, (row["reference_no"], row["title"], row["court_case_no"]))).casefold()
        if needle not in haystack:
            return False
    return True


def _bucket(day: date, today: date) -> str:
    delta = (day - today).days
    return "today" if delta == 0 else "tomorrow" if delta == 1 else "this_week" if 0 <= delta <= 7 else "later"


def _filter_options(rows: list[dict]) -> dict:
    clients = {str(c["id"]): c for r in rows for c in r["clients"]}
    return {"courts": sorted({r["court"] for r in rows if r["court"]}),
            "case_types": sorted({r["case_type"] for r in rows}),
            "clients": sorted(clients.values(), key=lambda c: (c["name"].casefold(), str(c["id"])))}


def _deadline_items(row: dict, today: date) -> list[dict]:
    items = [{**_ref(row), "id": d["id"], "kind": "deadline", "title": d["title"], "due_date": parse_day(d["due_date"]),
              "source": d["source"], "status": d["status"]} for d in row["deadlines"]]
    items += [{**_ref(row), "id": t["id"], "kind": "task", "title": t["title"], "due_date": parse_day(t["due_date"]),
               "source": t["source"], "status": "open"} for t in row["tasks"] if t["status"] == "open" and t["due_date"]]
    return [{**i, "days_remaining": (i["due_date"] - today).days, "overdue": i["due_date"] < today} for i in items]


def _task_item(row: dict, t: dict, today: date) -> dict:
    due = parse_day(t["due_date"])
    return {**_ref(row), "id": t["id"], "title": t["title"],
            "description": useful_description(t["title"], t.get("description")), "due_date": due,
            "source": t["source"], "status": t["status"], "reassessment_number": t.get("reassessment_number"),
            "hearing_at": t.get("hearing_at"), "created_at": t["created_at"], "completed_at": t["completed_at"],
            "overdue": t["status"] == "open" and due is not None and due < today}


def _task_visible(t: dict, f: TaskFilters, today: date) -> bool:
    if f.status == "done" and t["status"] != "done":
        return False
    if f.status != "done" and t["status"] == "done" and not f.show_done:
        return False
    due = t["due_date"]
    if f.due == "overdue":
        return t["overdue"]
    if f.due == "week":
        return due is not None and today <= due <= today + timedelta(days=7)
    return True


def _ordered_tasks(tasks: list[dict]) -> list[dict]:
    """Open by due date (undated last) then creation; done after them, most recently done first."""
    open_ = sorted((t for t in tasks if t["status"] == "open"),
                   key=lambda t: (t["due_date"] or date.max, str(t["created_at"]), str(t["id"])))
    done = sorted((t for t in tasks if t["status"] == "done"),
                  key=lambda t: (str(t["completed_at"] or ""), str(t["id"])), reverse=True)
    return open_ + done


def task_group(row: dict, s: CaseSignals, p, tasks: list[dict], today: date) -> dict:
    ordered = _ordered_tasks(tasks)
    return {**_ref(row), "clients": row["clients"], "next_hearing_at": row["next_hearing_at"],
            "days_to_hearing": s.days_to_hearing, "score": p.score, "urgent": p.urgent,
            "open_count": sum(1 for t in row["tasks"] if t["status"] == "open"),
            "done_count": sum(1 for t in row["tasks"] if t["status"] == "done"), "tasks": ordered}


def build_dashboard(rows: list[dict], *, today: date, month: str, now: datetime, weights: PriorityWeights,
                    filters: Filters, task_filters: TaskFilters | None = None) -> dict:
    tf = task_filters or TaskFilters()
    priorities, hearings, deadlines, tasks, groups = [], [], [], [], []
    for row in (r for r in rows if matches(r, filters)):
        s = signals(row, today)
        p = score_case(s, weights)
        if filters.urgent_only and not p.urgent:
            continue
        priorities.append((sort_key(s, p), {
            **_ref(row), "score": p.score, "urgent": p.urgent, "next_action": p.next_action,
            "next_action_tab": p.next_action_tab, "next_hearing_at": row["next_hearing_at"],
            "clients": row["clients"], "last_activity": row["last_activity"],
            "reasons": [{"code": r.code, "points": r.points, "count": r.count, "days": r.days} for r in p.reasons]}))
        for h in row["hearings"]:
            at = datetime.fromisoformat(h["scheduled_at"]) if isinstance(h["scheduled_at"], str) else h["scheduled_at"]
            hearings.append({**_ref(row), "hearing_id": h["id"], "scheduled_at": at, "court_room": h["court_room"],
                             "purpose": h["purpose"], "bucket": _bucket(at.astimezone(DHAKA).date(), today)})
        deadlines += _deadline_items(row, today)
        items = [_task_item(row, t, today) for t in row["tasks"]]
        tasks += items
        if tf.case_id is None or str(tf.case_id) == str(row["id"]):
            shown = [t for t in items if _task_visible(t, tf, today)]
            if shown or tf.case_id is not None:
                groups.append((sort_key(s, p), task_group(row, s, p, shown, today)))
    priorities.sort(key=lambda pair: pair[0])
    groups.sort(key=lambda pair: pair[0])
    hearings.sort(key=lambda h: (h["scheduled_at"], h["reference_no"]))
    deadlines.sort(key=lambda d: (d["due_date"], d["reference_no"], str(d["id"])))
    tasks.sort(key=lambda t: (t["status"] != "open", t["due_date"] or date.max, t["reference_no"], str(t["id"])))
    return {"today": today, "month": month, "generated_at": now, "priorities": [p for _, p in priorities],
            "hearings": hearings, "deadlines": [d for d in deadlines if d["status"] != "draft"],
            "draft_deadlines": [d for d in deadlines if d["status"] == "draft"], "tasks": tasks,
            "task_groups": [g for _, g in groups],
            "filters": _filter_options(rows), "total_cases": len(rows)}


async def load_dashboard(session: AsyncSession, *, user_id: UUID, now: datetime, weights: PriorityWeights,
                         filters: Filters, month: str | None = None, task_filters: TaskFilters | None = None) -> dict:
    today = dhaka_today(now)
    label, first, after = month_bounds(month, today)
    rows = await fetch_dashboard_rows(
        session, user_id=user_id, today_start=dhaka_midnight(today),
        range_start=dhaka_midnight(min(first, today)), range_end=dhaka_midnight(max(after, today + timedelta(days=8))))
    return build_dashboard(rows, today=today, month=label, now=now, weights=weights, filters=filters,
                           task_filters=task_filters)
