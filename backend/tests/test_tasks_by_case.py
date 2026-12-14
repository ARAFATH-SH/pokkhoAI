"""Tasks grouped by case, task quality and the one-time cleanup. SAMPLE_DATA_NOT_REAL_LAW."""

import asyncio
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import PriorityWeights
from app.database import create_database_engine, user_transaction
from app.hearing_updates.service import _tasks
from app.priorities.cleanup_tasks import find_non_action_tasks, mark_moved
from app.priorities.service import Filters, TaskFilters, build_dashboard
from app.priorities.task_quality import is_action_task, split_actions, title_and_description, useful_description
from tests.step_c_helpers import ORIGIN, lawyer_with_case, new_client, sql_as
from tests.test_analysis import NEGLECT, add_fact
from tests.test_phase2_exit import create_case
from tests.test_priorities_api import BASE, board, hearing
from tests.test_priority_scoring import _row

ELEMENT = "The petitioner must be aggrieved by the order (SAMPLE_DATA_NOT_REAL_LAW)."


# ---------------------------------------------------------------- task quality (pure)
def test_actions_vs_legal_elements_english_and_bangla():
    for action in ("File the written reply by Monday", "Bring the original deed", "Request the certified copy",
                   "Serve notice on the respondent.", "Confirm the next hearing date (draft only).",
                   "নোটিশ জারি করুন", "মূল দলিল আদালতে আনুন।", "সাক্ষীর তালিকা প্রস্তুত করুন"):
        assert is_action_task(action), action
    for element in (ELEMENT, "Date the notice was served", "Notice was served on the respondent",
                    "Evidence for: neglect of duty", "No confirmed fact for: refusal", "Prove that the officer refused",
                    "Lawyer to identify admissible evidence", "আবেদনকারীকে সংক্ষুব্ধ হতে হবে", ""):
        assert not is_action_task(element), element


def test_split_actions_keeps_order_and_drops_duplicates():
    tasks, notes = split_actions(["File reply", ELEMENT, "File reply", "Bring witness", "  "])
    assert tasks == ["File reply", "Bring witness"] and notes == [ELEMENT]


def test_reassessment_items_route_elements_to_analysis_notes():
    tree = {"root": {"children": [{"requirements": ["Request the certified copy of the order", ELEMENT]}]}}
    analysis = {"missing_information": ["Date the notice was served"]}
    tasks, notes = _tasks(tree, analysis, None, True)
    assert tasks == ["Request the certified copy of the order"]
    assert notes == [ELEMENT, "Date the notice was served"]


def test_description_shown_only_when_it_adds_information():
    assert useful_description("File the reply", "File the reply.") is None
    assert useful_description("File the reply to the show-cause notice", "reply to the show cause notice") is None
    assert useful_description("File the reply", None) is None
    assert useful_description("File the reply", "Attach the 3 annexures") == "Attach the 3 annexures"
    long = "Prepare the witness list for the trial. Include the two neighbours and the officer on duty that night."
    title, rest = title_and_description(long, limit=60)
    assert title == "Prepare the witness list for the trial." and rest.startswith("Include the two")


# ---------------------------------------------------------------- grouping and ordering (pure)
def _task(title, due=None, created="2026-12-01T00:00:00+00:00", status="open", description=None):
    return {"id": str(uuid4()), "title": title, "description": description, "due_date": due, "source": "manual",
            "status": status, "completed_at": "2026-12-13T00:00:00+00:00" if status == "done" else None,
            "created_at": created, "reassessment_number": None, "hearing_at": None}


def test_groups_follow_priority_order_and_tasks_sort_by_due_then_creation():
    today = date(2026, 12, 14)
    now = datetime(2026, 12, 14, 3, tzinfo=UTC)
    calm = _row("SAMPLE-1", open_tasks=3, tasks=[
        _task("Collect affidavit", None, "2026-12-02T00:00:00+00:00"),
        _task("Bring deed", "2026-12-28"),
        _task("File reply", "2026-12-18", description="File reply"),
        _task("Serve notice", status="done"),
    ])
    urgent = _row("SAMPLE-2", open_tasks=1, next_hearing_at=datetime(2026, 12, 15, 4, tzinfo=UTC),
                  tasks=[_task("Prepare brief", "2026-12-15")])
    no_tasks = _row("SAMPLE-3")
    rows = [calm, urgent, no_tasks]
    data = build_dashboard(rows, today=today, month="2026-12", now=now, weights=PriorityWeights(), filters=Filters())
    groups = data["task_groups"]
    assert [g["reference_no"] for g in groups] == ["SAMPLE-2", "SAMPLE-1"]  # urgent first; empty case omitted
    assert groups[0]["days_to_hearing"] == 1 and groups[0]["urgent"]
    calm_group = groups[1]
    assert [t["title"] for t in calm_group["tasks"]] == ["File reply", "Bring deed", "Collect affidavit"]
    assert (calm_group["open_count"], calm_group["done_count"]) == (3, 1)
    assert calm_group["tasks"][0]["description"] is None  # same text as the title: not repeated

    shown = build_dashboard(rows, today=today, month="2026-12", now=now, weights=PriorityWeights(),
                            filters=Filters(), task_filters=TaskFilters(show_done=True))
    assert [t["status"] for t in shown["task_groups"][1]["tasks"]] == ["open", "open", "open", "done"]  # done last
    done = build_dashboard(rows, today=today, month="2026-12", now=now, weights=PriorityWeights(),
                           filters=Filters(), task_filters=TaskFilters(status="done"))
    assert [[t["title"] for t in g["tasks"]] for g in done["task_groups"]] == [["Serve notice"]]
    week = build_dashboard(rows, today=today, month="2026-12", now=now, weights=PriorityWeights(),
                           filters=Filters(), task_filters=TaskFilters(due="week"))
    assert {t["title"] for g in week["task_groups"] for t in g["tasks"]} == {"Prepare brief", "File reply"}
    one = build_dashboard(rows, today=today, month="2026-12", now=now, weights=PriorityWeights(),
                          filters=Filters(), task_filters=TaskFilters(case_id=no_tasks["id"]))
    assert [g["reference_no"] for g in one["task_groups"]] == ["SAMPLE-3"]  # chosen case shown even when empty


def test_overdue_filter():
    rows = [_row("SAMPLE-9", open_tasks=2, tasks=[_task("File reply", "2026-12-10"), _task("Bring deed", "2026-12-30")])]
    data = build_dashboard(rows, today=date(2026, 12, 14), month="2026-12", now=datetime(2026, 12, 14, tzinfo=UTC),
                           weights=PriorityWeights(), filters=Filters(), task_filters=TaskFilters(due="overdue"))
    assert [t["title"] for t in data["task_groups"][0]["tasks"]] == ["File reply"]


# ---------------------------------------------------------------- API + database
def test_task_groups_api_own_cases_only_and_prefilled_add(api_client):
    _, first = lawyer_with_case(api_client, "group-a")
    second = create_case(api_client, "SAMPLE-group-urgent")
    hearing(api_client, second, 1)
    for case_id, title in ((first, "Collect affidavit"), (second, "Prepare brief")):
        response = api_client.post(f"{BASE}/cases/{case_id}/tasks", headers=ORIGIN, json={
            "title": title, "description": title})
        assert response.status_code == 201 and response.json()["description"] is None  # duplicate dropped
    groups = board(api_client)["task_groups"]
    assert [g["case_id"] for g in groups] == [second, first]
    assert groups[0]["title"] and groups[0]["reference_no"] == "SAMPLE-group-urgent"
    assert board(api_client, task_case_id=first)["task_groups"][0]["tasks"][0]["title"] == "Collect affidavit"

    other = new_client(api_client, 0)
    with other:
        _, theirs = lawyer_with_case(other, "group-b")
        other.post(f"{BASE}/cases/{theirs}/tasks", headers=ORIGIN, json={"title": "Bring deed"})
        assert [g["case_id"] for g in board(other)["task_groups"]] == [theirs]
        assert board(other, task_case_id=first)["task_groups"] == []  # someone else's case: nothing
    assert theirs not in {g["case_id"] for g in board(api_client)["task_groups"]}


def test_reassessment_never_creates_non_action_tasks_and_cleanup(api_client, local_app_user_database_url):
    user_id, case_id = lawyer_with_case(api_client, "group-quality")
    add_fact(api_client, case_id, NEGLECT)
    held = api_client.post(f"{BASE}/cases/{case_id}/hearings", headers=ORIGIN, json={
        "scheduled_at": "2025-01-10T10:00:00Z", "date_confirmed": True}).json()
    result = api_client.post(f"{BASE}/cases/{case_id}/hearings/{held['id']}/updates", headers=ORIGIN,
                             json={"order_text": "SAMPLE_DATA_NOT_REAL_LAW order: reply to be filed."}).json()
    assert result["tasks"] and all(is_action_task(t) for t in result["tasks"])
    assert result["analysis_notes"] and not any(is_action_task(n) for n in result["analysis_notes"])
    stored = sql_as(local_app_user_database_url, user_id,
                    "SELECT title FROM public.lawyer_tasks WHERE case_id = :c", c=UUID(case_id))
    assert stored and all(is_action_task(r[0]) for r in stored)

    # A legacy row from before this fix, then the cleanup: dry run first, then apply (never delete).
    legacy = sql_as(local_app_user_database_url, user_id, """
        INSERT INTO public.lawyer_tasks (case_id, organization_id, title, source, reassessment_id, created_by)
        SELECT case_id, organization_id, :t, 'reassessment', id, :u FROM public.case_reassessments
        WHERE case_id = :c LIMIT 1 RETURNING id""", c=UUID(case_id), u=user_id, t=ELEMENT)[0][0]

    async def run(apply: bool):
        engine = create_database_engine(local_app_user_database_url)
        try:
            async with user_transaction(async_sessionmaker(engine), user_id) as session:
                found = [r for r in await find_non_action_tasks(session) if r["case_id"] == UUID(case_id)]
                return found, (await mark_moved(session, found) if apply else 0)
        finally:
            await engine.dispose()

    found, _ = asyncio.run(run(apply=False))
    assert [r["id"] for r in found] == [legacy]
    assert sql_as(local_app_user_database_url, user_id, "SELECT status FROM public.lawyer_tasks WHERE id = :i",
                  i=legacy)[0][0] == "open"  # dry run changed nothing
    _, moved = asyncio.run(run(apply=True))
    assert moved == 1
    assert sql_as(local_app_user_database_url, user_id, "SELECT status FROM public.lawyer_tasks WHERE id = :i",
                  i=legacy)[0][0] == "moved_to_analysis"
    assert all(t["id"] != str(legacy) for g in board(api_client)["task_groups"] for t in g["tasks"])
